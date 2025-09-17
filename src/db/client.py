"""
Database client with connection pooling, retry logic, and resilience patterns.
"""
from __future__ import annotations
import time
import random
import threading
from contextlib import contextmanager
from queue import Queue, Empty, Full
from typing import Optional, Tuple, List, Dict, Any, Callable
import snowflake.connector
from snowflake.connector import DictCursor, ProgrammingError, DatabaseError
from snowflake.connector.errors import Error as SnowflakeError

from ..auth import SnowflakeAuth
from ..exceptions import (
    ConnectionError, QueryError, TransientError,
    WarehouseError, RetryableError, ResourceLimitError
)
from ..utils.logging import get_logger

logger = get_logger(__name__)


class RetryPolicy:
    """Configurable retry policy with exponential backoff."""

    def __init__(self, max_retries: int = 3, base_delay: float = 1.0,
                 max_delay: float = 30.0, jitter: bool = True):
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.jitter = jitter

    def calculate_delay(self, attempt: int) -> float:
        """Calculate delay for given attempt number."""
        delay = min(self.base_delay * (2 ** attempt), self.max_delay)
        if self.jitter:
            delay *= (0.5 + random.random())
        return delay

    def should_retry(self, error: Exception) -> bool:
        """Determine if error should be retried."""
        if isinstance(error, RetryableError):
            return True

        if isinstance(error, SnowflakeError):
            error_code = getattr(error, 'errno', None)
            # Retry on specific Snowflake error codes
            retryable_codes = {
                '002003',  # SQL compilation error (might be transient)
                '002007',  # SQL execution canceled
                '008001',  # Shared database object does not exist
                '090105',  # Request timed out
                '090106',  # Network error
                '250001',  # Authentication token expired
                '250003',  # Authentication failed (might be token refresh)
                '390144',  # Warehouse suspended
            }
            return str(error_code) in retryable_codes

        return False


class CircuitBreaker:
    """Circuit breaker to prevent cascading failures."""

    def __init__(self, failure_threshold: int = 5, recovery_timeout: float = 60.0):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.failure_count = 0
        self.last_failure_time = 0
        self.state = "closed"  # closed, open, half-open
        self._lock = threading.Lock()

    def call(self, func: Callable, *args, **kwargs) -> Any:
        """Execute function with circuit breaker protection."""
        with self._lock:
            if self.state == "open":
                if time.time() - self.last_failure_time > self.recovery_timeout:
                    self.state = "half-open"
                    logger.info("Circuit breaker entering half-open state")
                else:
                    raise ConnectionError("Circuit breaker is open")

        try:
            result = func(*args, **kwargs)
            with self._lock:
                if self.state == "half-open":
                    self.state = "closed"
                    self.failure_count = 0
                    logger.info("Circuit breaker closed after successful call")
            return result
        except Exception as e:
            with self._lock:
                self.failure_count += 1
                self.last_failure_time = time.time()

                if self.failure_count >= self.failure_threshold:
                    self.state = "open"
                    logger.warning(f"Circuit breaker opened after {self.failure_count} failures")
            raise


class ConnectionPool:
    """Thread-safe connection pool for Snowflake."""

    def __init__(self, auth: SnowflakeAuth, min_size: int = 1, max_size: int = 3):
        self.auth = auth
        self.min_size = min_size
        self.max_size = max_size
        self._pool = Queue(maxsize=max_size)
        self._all_connections = []
        self._lock = threading.Lock()
        self._created = 0
        self._initialize_pool()

    def _initialize_pool(self):
        """Initialize minimum number of connections."""
        for _ in range(self.min_size):
            try:
                conn = self._create_connection()
                self._pool.put(conn)
            except Exception as e:
                logger.warning(f"Failed to create initial connection: {e}")

    def _create_connection(self) -> snowflake.connector.SnowflakeConnection:
        """Create a new Snowflake connection."""
        with self._lock:
            if self._created >= self.max_size:
                raise ResourceLimitError(f"Connection pool limit reached ({self.max_size})")
            self._created += 1

        try:
            conn = snowflake.connector.connect(**self.auth.get_connection_params())
            self._all_connections.append(conn)
            logger.debug(f"Created new connection (total: {self._created})")
            return conn
        except Exception as e:
            with self._lock:
                self._created -= 1
            raise ConnectionError(f"Failed to create connection: {e}")

    @contextmanager
    def get_connection(self, timeout: float = 30.0):
        """Get a connection from the pool."""
        conn = None
        start_time = time.time()

        try:
            # Try to get existing connection
            while time.time() - start_time < timeout:
                try:
                    conn = self._pool.get(block=True, timeout=1.0)
                    # Test connection
                    conn.cursor().execute("SELECT 1")
                    break
                except Empty:
                    # Try to create new connection if under limit
                    if self._created < self.max_size:
                        try:
                            conn = self._create_connection()
                            break
                        except Exception as e:
                            logger.warning(f"Failed to create new connection: {e}")
                except (DatabaseError, ProgrammingError):
                    # Connection is dead, try to recreate
                    logger.warning("Dead connection detected, creating new one")
                    with self._lock:
                        self._created -= 1
                    conn = None

            if conn is None:
                raise ConnectionError(f"Failed to acquire connection within {timeout} seconds")

            yield conn

        finally:
            if conn:
                try:
                    # Return connection to pool if healthy
                    conn.cursor().execute("SELECT 1")
                    self._pool.put(conn, block=False)
                except (Full, DatabaseError, ProgrammingError):
                    # Pool is full or connection is dead
                    try:
                        conn.close()
                    except Exception:
                        pass
                    with self._lock:
                        self._created -= 1

    def close_all(self):
        """Close all connections in the pool."""
        while not self._pool.empty():
            try:
                conn = self._pool.get_nowait()
                conn.close()
            except Empty:
                break

        for conn in self._all_connections:
            try:
                conn.close()
            except Exception:
                pass

        self._created = 0
        logger.info("All connections closed")


class SnowflakeClient:
    """Enhanced Snowflake client with pooling and resilience."""

    def __init__(self, auth: SnowflakeAuth, pool_size: Tuple[int, int] = (1, 3),
                 retry_policy: Optional[RetryPolicy] = None,
                 circuit_breaker: Optional[CircuitBreaker] = None):
        self.auth = auth
        self.pool = ConnectionPool(auth, min_size=pool_size[0], max_size=pool_size[1])
        self.retry_policy = retry_policy or RetryPolicy()
        self.circuit_breaker = circuit_breaker or CircuitBreaker()

    def query(self, sql: str, params: Optional[Any] = None,
              timeout: Optional[int] = None) -> Tuple[List[str], List[tuple]]:
        """Execute query with retry and circuit breaker protection."""

        def _execute():
            with self.pool.get_connection() as conn:
                cursor = conn.cursor()
                try:
                    if timeout:
                        cursor.execute(f"ALTER SESSION SET STATEMENT_TIMEOUT_IN_SECONDS = {timeout}")

                    if params is None:
                        cursor.execute(sql)
                    else:
                        cursor.execute(sql, params)

                    cols = [c[0] for c in cursor.description] if cursor.description else []
                    rows = cursor.fetchall() if cursor.description else []
                    return cols, rows
                finally:
                    cursor.close()

        return self._execute_with_retry(_execute, sql)

    def execute(self, sql: str, params: Optional[Any] = None) -> None:
        """Execute statement without returning results."""

        def _execute():
            with self.pool.get_connection() as conn:
                cursor = conn.cursor()
                try:
                    if params is None:
                        cursor.execute(sql)
                    else:
                        cursor.execute(sql, params)
                finally:
                    cursor.close()

        self._execute_with_retry(_execute, sql)

    def execute_many(self, sql: str, params_list: List[Any]) -> None:
        """Execute statement multiple times with different parameters."""

        def _execute():
            with self.pool.get_connection() as conn:
                cursor = conn.cursor()
                try:
                    cursor.executemany(sql, params_list)
                finally:
                    cursor.close()

        self._execute_with_retry(_execute, sql)

    def _execute_with_retry(self, func: Callable, sql: str) -> Any:
        """Execute function with retry logic."""
        last_error = None

        for attempt in range(self.retry_policy.max_retries + 1):
            try:
                return self.circuit_breaker.call(func)
            except Exception as e:
                last_error = e

                if not self.retry_policy.should_retry(e) or attempt == self.retry_policy.max_retries:
                    logger.error(f"Query failed after {attempt + 1} attempts: {e}")
                    if isinstance(e, SnowflakeError):
                        raise QueryError(
                            f"Snowflake query failed: {e}",
                            sql=sql,
                            error_code=getattr(e, 'errno', None)
                        )
                    raise

                delay = self.retry_policy.calculate_delay(attempt)
                logger.warning(f"Query failed (attempt {attempt + 1}), retrying in {delay:.1f}s: {e}")
                time.sleep(delay)

        raise QueryError(f"Query failed after all retries: {last_error}", sql=sql)

    def close(self):
        """Close all connections."""
        self.pool.close_all()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
