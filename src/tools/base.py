"""
Base classes and decorators for MCP tools.
"""
from __future__ import annotations
import time
import functools
from typing import Optional, Dict, Any, Callable, TypeVar, cast
from contextlib import contextmanager

from ..auth import SnowflakeAuth
from ..db.client import SnowflakeClient
from ..db.metadata import MetadataStore
from ..config import get_config
from ..utils.logging import get_logger, LogContext, TruLensLogger, set_correlation_id
from ..exceptions import ValidationError, MCPError

logger = get_logger(__name__)

T = TypeVar('T')


class ToolContext:
    """Context for tool execution."""

    def __init__(self, tool_name: str):
        self.tool_name = tool_name
        self.config = get_config()
        self.client: Optional[SnowflakeClient] = None
        self.metadata_store: Optional[MetadataStore] = None
        self.trulens_logger = TruLensLogger()
        self.correlation_id = set_correlation_id()
        self.execution_id: Optional[str] = None
        self.start_time = time.time()

    def get_client(self, auth: Optional[SnowflakeAuth] = None) -> SnowflakeClient:
        """Get or create Snowflake client."""
        if self.client is None:
            if auth is None:
                auth = SnowflakeAuth.from_environment()

            self.client = SnowflakeClient(
                auth=auth,
                pool_size=(
                    self.config.connection_pool.min_size,
                    self.config.connection_pool.max_size
                ),
                retry_policy=self.config.retry,
                circuit_breaker=self.config.circuit_breaker if self.config.circuit_breaker.enabled else None
            )

            # Initialize metadata store if enabled
            if self.config.features.enable_metadata_persistence:
                self.metadata_store = MetadataStore(
                    self.client,
                    database_name=self.config.metadata.database_name,
                    schema_name=self.config.metadata.schema_name
                )
                try:
                    self.metadata_store.initialize()
                except Exception as e:
                    logger.warning(f"Failed to initialize metadata store: {e}")
                    self.metadata_store = None

        return self.client

    def log_execution_start(self, params: Dict[str, Any]):
        """Log start of tool execution."""
        if self.metadata_store:
            try:
                self.execution_id = self.metadata_store.log_tool_execution(
                    tool_name=self.tool_name,
                    input_params=params,
                    correlation_id=self.correlation_id
                )
            except Exception as e:
                logger.warning(f"Failed to log execution start: {e}")

    def log_execution_end(self, success: bool, result: Optional[Any] = None,
                          error: Optional[Exception] = None):
        """Log end of tool execution."""
        duration_ms = int((time.time() - self.start_time) * 1000)

        # Log to TruLens
        if result is not None:
            self.trulens_logger.log_evaluation(
                tool_name=self.tool_name,
                execution_id=self.execution_id or '',
                input_data={},  # Already logged at start
                output_data=result if isinstance(result, dict) else {'result': str(result)},
                latency_ms=duration_ms,
                success=success
            )

        # Log to metadata store
        if self.metadata_store and self.execution_id:
            try:
                status = 'SUCCESS' if success else 'FAILED'
                error_msg = str(error) if error else None
                error_details = {
                    'type': type(error).__name__,
                    'message': str(error)
                } if error else None

                self.metadata_store.update_tool_execution(
                    execution_id=self.execution_id,
                    status=status,
                    output_data=result if isinstance(result, dict) else None,
                    error_message=error_msg,
                    error_details=error_details
                )
            except Exception as e:
                logger.warning(f"Failed to log execution end: {e}")

    def cleanup(self):
        """Cleanup resources."""
        if self.client:
            try:
                self.client.close()
            except Exception as e:
                logger.warning(f"Failed to close client: {e}")


def mcp_tool(validate_params: bool = True, require_auth: bool = True):
    """Decorator for MCP tool functions."""

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> T:
            tool_name = func.__name__
            context = ToolContext(tool_name)

            with LogContext(tool_name=tool_name, correlation_id=context.correlation_id):
                try:
                    # Validate parameters
                    if validate_params:
                        _validate_tool_params(func, kwargs)

                    # Log execution start
                    context.log_execution_start(kwargs)

                    # Setup auth if required
                    if require_auth and 'client' not in kwargs:
                        auth_params = _extract_auth_params(kwargs)
                        auth = _create_auth(**auth_params) if auth_params else None
                        kwargs['client'] = context.get_client(auth)

                    # Execute tool
                    logger.info(f"Executing tool: {tool_name}")
                    result = func(*args, **kwargs)

                    # Log success
                    context.log_execution_end(success=True, result=result)
                    logger.info(f"Tool {tool_name} completed successfully")

                    return result

                except Exception as e:
                    # Log failure
                    context.log_execution_end(success=False, error=e)
                    logger.error(f"Tool {tool_name} failed: {e}")

                    # Re-raise as MCPError if not already
                    if not isinstance(e, MCPError):
                        raise MCPError(f"Tool execution failed: {e}", {'tool': tool_name})
                    raise

                finally:
                    context.cleanup()

        return cast(Callable[..., T], wrapper)

    return decorator


def _validate_tool_params(func: Callable, params: Dict[str, Any]):
    """Validate tool parameters."""
    import inspect
    sig = inspect.signature(func)

    # Check required parameters
    for param_name, param in sig.parameters.items():
        if param.default == inspect.Parameter.empty and param_name not in params:
            if param_name not in ['self', 'cls', 'client']:  # Skip special params
                raise ValidationError(f"Required parameter '{param_name}' not provided")

    # Validate parameter types if type hints are available
    for param_name, value in params.items():
        if param_name in sig.parameters:
            param = sig.parameters[param_name]
            if param.annotation != inspect.Parameter.empty:
                # Basic type validation (can be extended)
                expected_type = param.annotation
                if expected_type == str and not isinstance(value, str):
                    raise ValidationError(f"Parameter '{param_name}' must be a string")
                elif expected_type == int and not isinstance(value, int):
                    raise ValidationError(f"Parameter '{param_name}' must be an integer")
                elif expected_type == float and not isinstance(value, (int, float)):
                    raise ValidationError(f"Parameter '{param_name}' must be a number")


def _extract_auth_params(params: Dict[str, Any]) -> Dict[str, Any]:
    """Extract authentication parameters from tool parameters."""
    auth_keys = [
        'account', 'user', 'password', 'oauth_token',
        'private_key_path', 'private_key_passphrase',
        'role', 'warehouse', 'database', 'schema'
    ]
    return {k: v for k, v in params.items() if k in auth_keys and v is not None}


def _create_auth(**kwargs) -> SnowflakeAuth:
    """Create SnowflakeAuth from parameters."""
    # Determine authentication method
    if 'oauth_token' in kwargs:
        return SnowflakeAuth.from_oauth_token(
            account=kwargs['account'],
            user=kwargs['user'],
            token=kwargs['oauth_token'],
            role=kwargs.get('role'),
            warehouse=kwargs.get('warehouse'),
            database=kwargs.get('database'),
            schema=kwargs.get('schema')
        )
    elif 'private_key_path' in kwargs:
        return SnowflakeAuth.from_private_key(
            account=kwargs['account'],
            user=kwargs['user'],
            private_key_path=kwargs['private_key_path'],
            passphrase=kwargs.get('private_key_passphrase'),
            role=kwargs.get('role'),
            warehouse=kwargs.get('warehouse'),
            database=kwargs.get('database'),
            schema=kwargs.get('schema')
        )
    else:
        # Fallback to password or environment
        return SnowflakeAuth(
            account=kwargs.get('account', ''),
            user=kwargs.get('user', ''),
            authenticator='snowflake' if 'password' in kwargs else 'oauth',
            token=kwargs.get('password'),
            role=kwargs.get('role'),
            warehouse=kwargs.get('warehouse'),
            database=kwargs.get('database'),
            schema=kwargs.get('schema')
        )
