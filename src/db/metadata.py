"""
Metadata storage and caching for MCP operations.
"""
from __future__ import annotations
import json
import hashlib
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, asdict

from .client import SnowflakeClient
from ..utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class CacheEntry:
    """Cache entry with TTL."""
    key: str
    data: Dict[str, Any]
    created_at: datetime
    ttl_seconds: int
    metadata: Optional[Dict[str, Any]] = None

    @property
    def is_expired(self) -> bool:
        """Check if entry is expired."""
        return datetime.utcnow() > self.created_at + timedelta(seconds=self.ttl_seconds)


class MetadataStore:
    """Manages metadata storage in Snowflake."""

    def __init__(self, client: SnowflakeClient, database_name: str = "MCP_DBT_SNOWFLAKE",
                 schema_name: str = "METADATA"):
        self.client = client
        self.database_name = database_name
        self.schema_name = schema_name
        self.fully_qualified_schema = f"{database_name}.{schema_name}"
        self.initialized = False

    def initialize(self):
        """Initialize metadata database, schema and tables."""
        if self.initialized:
            return

        try:
            # Create database if not exists
            self.client.execute(f"""
                CREATE DATABASE IF NOT EXISTS {self.database_name}
                COMMENT = 'MCP dbt-Snowflake metadata and operational database'
            """)

            # Create schema if not exists
            self.client.execute(f"""
                CREATE SCHEMA IF NOT EXISTS {self.fully_qualified_schema}
                COMMENT = 'Schema for MCP metadata storage, caching, and audit trails'
            """)

            # Create tool executions table
            self.client.execute(f"""
                CREATE TABLE IF NOT EXISTS {self.fully_qualified_schema}.TOOL_EXECUTIONS (
                    execution_id VARCHAR(36) DEFAULT UUID_STRING(),
                    tool_name VARCHAR(100) NOT NULL,
                    user_name VARCHAR(100),
                    started_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
                    completed_at TIMESTAMP_NTZ,
                    duration_ms NUMBER,
                    status VARCHAR(20),
                    input_params VARIANT,
                    output_data VARIANT,
                    error_message VARCHAR,
                    error_details VARIANT,
                    correlation_id VARCHAR(36),
                    session_id VARCHAR(36),
                    PRIMARY KEY (execution_id)
                )
            """)

            # Create profiling cache table
            self.client.execute(f"""
                CREATE TABLE IF NOT EXISTS {self.fully_qualified_schema}.PROFILING_CACHE (
                    cache_key VARCHAR(256) PRIMARY KEY,
                    database_name VARCHAR(100),
                    schema_name VARCHAR(100),
                    table_name VARCHAR(100),
                    profile_data VARIANT NOT NULL,
                    row_count NUMBER,
                    column_count NUMBER,
                    created_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
                    expires_at TIMESTAMP_NTZ,
                    sample_ratio FLOAT,
                    metadata VARIANT
                )
            """)

            # Create join map cache table
            self.client.execute(f"""
                CREATE TABLE IF NOT EXISTS {self.fully_qualified_schema}.JOIN_MAP_CACHE (
                    cache_key VARCHAR(256) PRIMARY KEY,
                    database_name VARCHAR(100),
                    schema_name VARCHAR(100),
                    tables ARRAY,
                    join_map VARIANT NOT NULL,
                    edge_count NUMBER,
                    created_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
                    expires_at TIMESTAMP_NTZ,
                    sample_ratio FLOAT,
                    metadata VARIANT
                )
            """)

            # Create dbt projects table
            self.client.execute(f"""
                CREATE TABLE IF NOT EXISTS {self.fully_qualified_schema}.DBT_PROJECTS (
                    project_id VARCHAR(36) DEFAULT UUID_STRING(),
                    project_name VARCHAR(100) NOT NULL,
                    project_dir VARCHAR(500),
                    created_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
                    created_by VARCHAR(100),
                    source_database VARCHAR(100),
                    source_schema VARCHAR(100),
                    source_tables ARRAY,
                    model_strategy VARCHAR(20),
                    model_count NUMBER,
                    last_run_at TIMESTAMP_NTZ,
                    last_run_status VARCHAR(20),
                    metadata VARIANT,
                    PRIMARY KEY (project_id)
                )
            """)

            # Create query performance table
            self.client.execute(f"""
                CREATE TABLE IF NOT EXISTS {self.fully_qualified_schema}.QUERY_PERFORMANCE (
                    query_id VARCHAR(36) DEFAULT UUID_STRING(),
                    query_text VARCHAR(10000),
                    query_hash VARCHAR(64),
                    execution_time_ms NUMBER,
                    rows_scanned NUMBER,
                    bytes_scanned NUMBER,
                    warehouse_name VARCHAR(100),
                    warehouse_size VARCHAR(20),
                    credits_used FLOAT,
                    executed_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
                    user_name VARCHAR(100),
                    tool_name VARCHAR(100),
                    correlation_id VARCHAR(36),
                    PRIMARY KEY (query_id)
                )
            """)

            # Create TruLens evaluation results table
            self.client.execute(f"""
                CREATE TABLE IF NOT EXISTS {self.fully_qualified_schema}.TRULENS_EVALUATIONS (
                    evaluation_id VARCHAR(36) DEFAULT UUID_STRING(),
                    tool_name VARCHAR(100),
                    execution_id VARCHAR(36),
                    evaluation_type VARCHAR(50),
                    score FLOAT,
                    feedback VARIANT,
                    evaluated_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
                    evaluator_config VARIANT,
                    metadata VARIANT,
                    PRIMARY KEY (evaluation_id)
                )
            """)

            self.initialized = True
            logger.info(f"Metadata schema {self.fully_qualified_schema} initialized successfully")

        except Exception as e:
            logger.error(f"Failed to initialize metadata schema: {e}")
            raise

    def log_tool_execution(self, tool_name: str, input_params: Dict[str, Any],
                           correlation_id: Optional[str] = None,
                           session_id: Optional[str] = None) -> str:
        """Log start of tool execution."""
        execution_id = self._generate_id()

        self.client.execute(f"""
            INSERT INTO {self.fully_qualified_schema}.TOOL_EXECUTIONS (
                execution_id, tool_name, user_name, input_params,
                correlation_id, session_id, status
            ) VALUES (%s, %s, CURRENT_USER(), %s, %s, %s, %s)
        """, (
            execution_id, tool_name, json.dumps(input_params),
            correlation_id, session_id, 'RUNNING'
        ))

        return execution_id

    def update_tool_execution(self, execution_id: str, status: str,
                             output_data: Optional[Dict[str, Any]] = None,
                             error_message: Optional[str] = None,
                             error_details: Optional[Dict[str, Any]] = None):
        """Update tool execution with results."""
        self.client.execute(f"""
            UPDATE {self.fully_qualified_schema}.TOOL_EXECUTIONS
            SET completed_at = CURRENT_TIMESTAMP(),
                duration_ms = DATEDIFF(millisecond, started_at, CURRENT_TIMESTAMP()),
                status = %s,
                output_data = %s,
                error_message = %s,
                error_details = %s
            WHERE execution_id = %s
        """, (
            status,
            json.dumps(output_data) if output_data else None,
            error_message,
            json.dumps(error_details) if error_details else None,
            execution_id
        ))

    def cache_profile(self, database: str, schema: str, table: str,
                     profile_data: Dict[str, Any], sample_ratio: float = 1.0,
                     ttl_hours: int = 24):
        """Cache table profile data."""
        cache_key = self._generate_cache_key(database, schema, table, sample_ratio)
        expires_at = datetime.utcnow() + timedelta(hours=ttl_hours)

        self.client.execute(f"""
            INSERT INTO {self.fully_qualified_schema}.PROFILING_CACHE (
                cache_key, database_name, schema_name, table_name,
                profile_data, row_count, column_count,
                expires_at, sample_ratio
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (cache_key) DO UPDATE SET
                profile_data = %s,
                row_count = %s,
                column_count = %s,
                expires_at = %s,
                created_at = CURRENT_TIMESTAMP()
        """, (
            cache_key, database, schema, table,
            json.dumps(profile_data),
            profile_data.get('row_count', 0),
            len(profile_data.get('columns', [])),
            expires_at, sample_ratio,
            json.dumps(profile_data),
            profile_data.get('row_count', 0),
            len(profile_data.get('columns', [])),
            expires_at
        ))

    def get_cached_profile(self, database: str, schema: str, table: str,
                          sample_ratio: float = 1.0) -> Optional[Dict[str, Any]]:
        """Get cached profile if available and not expired."""
        cache_key = self._generate_cache_key(database, schema, table, sample_ratio)

        cols, rows = self.client.query(f"""
            SELECT profile_data
            FROM {self.fully_qualified_schema}.PROFILING_CACHE
            WHERE cache_key = %s
              AND expires_at > CURRENT_TIMESTAMP()
        """, (cache_key,))

        if rows:
            return json.loads(rows[0][0])
        return None

    def cache_join_map(self, database: str, schema: str, tables: List[str],
                      join_map: List[Dict[str, Any]], sample_ratio: float = 1.0,
                      ttl_hours: int = 48):
        """Cache join map results."""
        cache_key = self._generate_cache_key(database, schema, ",".join(sorted(tables)), sample_ratio)
        expires_at = datetime.utcnow() + timedelta(hours=ttl_hours)

        self.client.execute(f"""
            INSERT INTO {self.fully_qualified_schema}.JOIN_MAP_CACHE (
                cache_key, database_name, schema_name, tables,
                join_map, edge_count, expires_at, sample_ratio
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (cache_key) DO UPDATE SET
                join_map = %s,
                edge_count = %s,
                expires_at = %s,
                created_at = CURRENT_TIMESTAMP()
        """, (
            cache_key, database, schema, tables,
            json.dumps(join_map), len(join_map),
            expires_at, sample_ratio,
            json.dumps(join_map), len(join_map), expires_at
        ))

    def get_cached_join_map(self, database: str, schema: str, tables: List[str],
                           sample_ratio: float = 1.0) -> Optional[List[Dict[str, Any]]]:
        """Get cached join map if available and not expired."""
        cache_key = self._generate_cache_key(database, schema, ",".join(sorted(tables)), sample_ratio)

        cols, rows = self.client.query(f"""
            SELECT join_map
            FROM {self.fully_qualified_schema}.JOIN_MAP_CACHE
            WHERE cache_key = %s
              AND expires_at > CURRENT_TIMESTAMP()
        """, (cache_key,))

        if rows:
            return json.loads(rows[0][0])
        return None

    def log_dbt_project(self, project_name: str, project_dir: str,
                       source_database: str, source_schema: str,
                       source_tables: List[str], model_strategy: str,
                       model_count: int) -> str:
        """Log creation of a dbt project."""
        project_id = self._generate_id()

        self.client.execute(f"""
            INSERT INTO {self.fully_qualified_schema}.DBT_PROJECTS (
                project_id, project_name, project_dir,
                created_by, source_database, source_schema,
                source_tables, model_strategy, model_count
            ) VALUES (%s, %s, %s, CURRENT_USER(), %s, %s, %s, %s, %s)
        """, (
            project_id, project_name, project_dir,
            source_database, source_schema, source_tables,
            model_strategy, model_count
        ))

        return project_id

    def log_query_performance(self, query_text: str, execution_time_ms: int,
                             tool_name: Optional[str] = None,
                             correlation_id: Optional[str] = None):
        """Log query performance metrics."""
        query_hash = hashlib.sha256(query_text.encode()).hexdigest()

        self.client.execute(f"""
            INSERT INTO {self.fully_qualified_schema}.QUERY_PERFORMANCE (
                query_text, query_hash, execution_time_ms,
                warehouse_name, user_name, tool_name, correlation_id
            ) SELECT %s, %s, %s, CURRENT_WAREHOUSE(), CURRENT_USER(), %s, %s
        """, (
            query_text[:10000], query_hash, execution_time_ms,
            tool_name, correlation_id
        ))

    def log_trulens_evaluation(self, tool_name: str, execution_id: str,
                               evaluation_type: str, score: float,
                               feedback: Optional[Dict[str, Any]] = None):
        """Log TruLens evaluation results."""
        self.client.execute(f"""
            INSERT INTO {self.fully_qualified_schema}.TRULENS_EVALUATIONS (
                tool_name, execution_id, evaluation_type,
                score, feedback
            ) VALUES (%s, %s, %s, %s, %s)
        """, (
            tool_name, execution_id, evaluation_type,
            score, json.dumps(feedback) if feedback else None
        ))

    def cleanup_expired_cache(self):
        """Remove expired cache entries."""
        try:
            # Clean profiling cache
            self.client.execute(f"""
                DELETE FROM {self.fully_qualified_schema}.PROFILING_CACHE
                WHERE expires_at < CURRENT_TIMESTAMP()
            """)

            # Clean join map cache
            self.client.execute(f"""
                DELETE FROM {self.fully_qualified_schema}.JOIN_MAP_CACHE
                WHERE expires_at < CURRENT_TIMESTAMP()
            """)

            logger.info("Expired cache entries cleaned up")
        except Exception as e:
            logger.warning(f"Failed to cleanup expired cache: {e}")

    def _generate_cache_key(self, *args) -> str:
        """Generate cache key from arguments."""
        key_str = "|".join(str(arg) for arg in args)
        return hashlib.sha256(key_str.encode()).hexdigest()

    def _generate_id(self) -> str:
        """Generate UUID for records."""
        import uuid
        return str(uuid.uuid4())
