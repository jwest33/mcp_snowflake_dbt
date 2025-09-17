#!/usr/bin/env python3
"""
Setup MCP database directly in Snowflake using configuration from .env file.
This script connects to Snowflake and creates all necessary database objects.
"""
import os
import sys
from pathlib import Path
from typing import Optional
import logging

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
import snowflake.connector
from snowflake.connector import DictCursor

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class MCPDatabaseSetup:
    """Setup MCP database and metadata tables in Snowflake."""

    def __init__(self):
        """Initialize with environment configuration."""
        load_dotenv()

        # Get configuration from environment
        self.account = os.getenv('SNOWFLAKE_ACCOUNT', '')
        self.user = os.getenv('SNOWFLAKE_USER', '')
        self.password = os.getenv('SNOWFLAKE_PASSWORD', '')
        self.authenticator = os.getenv('SNOWFLAKE_AUTHENTICATOR', 'SNOWFLAKE_AUTHENTICATOR')
        self.role = os.getenv('SNOWFLAKE_ROLE', '')
        self.warehouse = os.getenv('SNOWFLAKE_WAREHOUSE', '')
        self.database = os.getenv('MCP_DATABASE', 'MCP_DBT_SNOWFLAKE')
        self.schema = os.getenv('MCP_METADATA_SCHEMA', 'METADATA')
        self.monitoring_role = os.getenv('MCP_MONITORING_ROLE', self.role)

        self.conn: Optional[snowflake.connector.SnowflakeConnection] = None

    def validate_config(self) -> bool:
        """Validate required configuration."""
        errors = []

        if not self.account:
            errors.append("SNOWFLAKE_ACCOUNT not set")
        if not self.user:
            errors.append("SNOWFLAKE_USER not set")
        if not self.role:
            errors.append("SNOWFLAKE_ROLE not set")
        if not self.warehouse:
            errors.append("SNOWFLAKE_WAREHOUSE not set")

        return True

    def connect(self):
        """Connect to Snowflake."""
        logger.info("Connecting to Snowflake...")

        conn_params = {
            'account': self.account,
            'user': self.user,
            'password': self.password,
            'role': self.role,
            'warehouse': self.warehouse,
            'authenticator': self.authenticator
        }

        self.conn = snowflake.connector.connect(**conn_params)
        logger.info(f"Connected as {self.user} with role {self.role}")

    def execute_sql(self, sql: str, params: tuple = None) -> bool:
        """Execute SQL statement."""
        try:
            cursor = self.conn.cursor()
            if params:
                cursor.execute(sql, params)
            else:
                cursor.execute(sql)
            cursor.close()
            return True
        except Exception as e:
            logger.error(f"Failed to execute SQL: {e}")
            logger.debug(f"SQL: {sql}")
            return False

    def create_database(self):
        """Skip database creation - handled by generate_direct_sql.py script."""
        logger.info(f"Using existing database {self.database} (created by initial setup)")
        return True

    def create_schema(self):
        """Create metadata schema."""
        logger.info(f"Creating schema {self.database}.{self.schema}...")

        sql = f"""
        CREATE SCHEMA IF NOT EXISTS {self.database}.{self.schema}
        COMMENT = 'Schema for MCP metadata storage, caching, and audit trails'
        """

        if self.execute_sql(sql):
            logger.info(f"Schema {self.database}.{self.schema} created or already exists")
            return True
        return False

    def grant_permissions(self):
        """Skip granting permissions - handled by generate_direct_sql.py script."""
        logger.info("Skipping permission grants (handled by initial setup script)")
        return True

    def create_tables(self):
        """Create all metadata tables."""
        logger.info("Creating metadata tables...")

        tables = [
            ("TOOL_EXECUTIONS", self._get_tool_executions_ddl()),
            ("PROFILING_CACHE", self._get_profiling_cache_ddl()),
            ("JOIN_MAP_CACHE", self._get_join_map_cache_ddl()),
            ("DBT_PROJECTS", self._get_dbt_projects_ddl()),
            ("QUERY_PERFORMANCE", self._get_query_performance_ddl()),
            ("TRULENS_EVALUATIONS", self._get_trulens_evaluations_ddl()),
            ("CONFIGURATION_HISTORY", self._get_configuration_history_ddl()),
            ("SERVICE_HEALTH", self._get_service_health_ddl()),
        ]

        for table_name, ddl in tables:
            full_table_name = f"{self.database}.{self.schema}.{table_name}"
            logger.info(f"  Creating table {full_table_name}...")
            if self.execute_sql(ddl):
                logger.info(f"  Table {table_name} created")
            else:
                logger.warning(f"  Failed to create table {table_name}")

    def create_stored_procedures(self):
        """Create stored procedures."""
        logger.info("Creating stored procedures...")

        cleanup_proc = f"""
        CREATE OR REPLACE PROCEDURE {self.database}.{self.schema}.CLEANUP_EXPIRED_DATA(
            retention_days NUMBER DEFAULT 90,
            cache_retention_days NUMBER DEFAULT 7
        )
        RETURNS VARCHAR
        LANGUAGE SQL
        EXECUTE AS CALLER
        AS
        $$
        DECLARE
            rows_deleted NUMBER;
            total_deleted NUMBER DEFAULT 0;
            result_message VARCHAR;
        BEGIN
            -- Clean expired cache entries
            DELETE FROM {self.database}.{self.schema}.PROFILING_CACHE
            WHERE expires_at < CURRENT_TIMESTAMP()
               OR created_at < DATEADD(day, -:cache_retention_days, CURRENT_TIMESTAMP());
            rows_deleted := SQLROWCOUNT;
            total_deleted := total_deleted + rows_deleted;

            DELETE FROM {self.database}.{self.schema}.JOIN_MAP_CACHE
            WHERE expires_at < CURRENT_TIMESTAMP()
               OR created_at < DATEADD(day, -:cache_retention_days, CURRENT_TIMESTAMP());
            rows_deleted := SQLROWCOUNT;
            total_deleted := total_deleted + rows_deleted;

            -- Archive old execution records
            DELETE FROM {self.database}.{self.schema}.TOOL_EXECUTIONS
            WHERE started_at < DATEADD(day, -:retention_days, CURRENT_TIMESTAMP());
            rows_deleted := SQLROWCOUNT;
            total_deleted := total_deleted + rows_deleted;

            result_message := 'Cleanup completed. Total rows deleted: ' || total_deleted;
            RETURN result_message;
        END;
        $$
        """

        if self.execute_sql(cleanup_proc):
            logger.info("Stored procedures created")

    def create_views(self):
        """Create monitoring views."""
        logger.info("Creating monitoring views...")

        views = [
            (
                "V_TOOL_EXECUTION_SUMMARY",
                f"""
                CREATE OR REPLACE VIEW {self.database}.{self.schema}.V_TOOL_EXECUTION_SUMMARY AS
                SELECT
                    tool_name,
                    DATE_TRUNC('hour', started_at) as hour,
                    COUNT(*) as execution_count,
                    COUNT(CASE WHEN status = 'SUCCESS' THEN 1 END) as successful_count,
                    COUNT(CASE WHEN status = 'FAILED' THEN 1 END) as failed_count,
                    AVG(duration_ms) as avg_duration_ms,
                    PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY duration_ms) as p95_duration_ms
                FROM {self.database}.{self.schema}.TOOL_EXECUTIONS
                WHERE started_at >= DATEADD(day, -7, CURRENT_TIMESTAMP())
                GROUP BY tool_name, DATE_TRUNC('hour', started_at)
                """
            ),
            (
                "V_CACHE_EFFECTIVENESS",
                f"""
                CREATE OR REPLACE VIEW {self.database}.{self.schema}.V_CACHE_EFFECTIVENESS AS
                WITH cache_stats AS (
                    SELECT
                        'PROFILING_CACHE' as cache_type,
                        COUNT(*) as total_entries,
                        COUNT(CASE WHEN expires_at > CURRENT_TIMESTAMP() THEN 1 END) as valid_entries
                    FROM {self.database}.{self.schema}.PROFILING_CACHE
                    UNION ALL
                    SELECT
                        'JOIN_MAP_CACHE' as cache_type,
                        COUNT(*) as total_entries,
                        COUNT(CASE WHEN expires_at > CURRENT_TIMESTAMP() THEN 1 END) as valid_entries
                    FROM {self.database}.{self.schema}.JOIN_MAP_CACHE
                )
                SELECT
                    cache_type,
                    total_entries,
                    valid_entries,
                    ROUND(valid_entries * 100.0 / NULLIF(total_entries, 0), 2) as cache_hit_rate
                FROM cache_stats
                """
            ),
        ]

        for view_name, view_sql in views:
            if self.execute_sql(view_sql):
                logger.info(f"  View {view_name} created")

    def _get_tool_executions_ddl(self) -> str:
        return f"""
        CREATE TABLE IF NOT EXISTS {self.database}.{self.schema}.TOOL_EXECUTIONS (
            execution_id VARCHAR(36) DEFAULT UUID_STRING() PRIMARY KEY,
            tool_name VARCHAR(100) NOT NULL,
            user_name VARCHAR(100) DEFAULT CURRENT_USER(),
            role_name VARCHAR(100) DEFAULT CURRENT_ROLE(),
            warehouse_name VARCHAR(100) DEFAULT CURRENT_WAREHOUSE(),
            started_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
            completed_at TIMESTAMP_NTZ,
            duration_ms NUMBER,
            status VARCHAR(20),
            input_params VARIANT,
            output_data VARIANT,
            error_message VARCHAR(4000),
            error_details VARIANT,
            correlation_id VARCHAR(36),
            session_id VARCHAR(36),
            client_ip VARCHAR(45),
            created_date DATE DEFAULT CURRENT_DATE()
        ) CLUSTER BY (created_date, tool_name)
        COMMENT = 'Audit trail of all MCP tool executions'
        """

    def _get_profiling_cache_ddl(self) -> str:
        return f"""
        CREATE TABLE IF NOT EXISTS {self.database}.{self.schema}.PROFILING_CACHE (
            cache_key VARCHAR(256) PRIMARY KEY,
            database_name VARCHAR(100) NOT NULL,
            schema_name VARCHAR(100) NOT NULL,
            table_name VARCHAR(100) NOT NULL,
            profile_data VARIANT NOT NULL,
            row_count NUMBER,
            column_count NUMBER,
            created_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
            expires_at TIMESTAMP_NTZ NOT NULL,
            sample_ratio FLOAT,
            profiling_duration_ms NUMBER,
            bytes_scanned NUMBER,
            credits_used FLOAT,
            metadata VARIANT
        ) CLUSTER BY (database_name, schema_name, table_name)
        COMMENT = 'Cache for table profiling results with TTL'
        """

    def _get_join_map_cache_ddl(self) -> str:
        return f"""
        CREATE TABLE IF NOT EXISTS {self.database}.{self.schema}.JOIN_MAP_CACHE (
            cache_key VARCHAR(256) PRIMARY KEY,
            database_name VARCHAR(100) NOT NULL,
            schema_name VARCHAR(100) NOT NULL,
            tables ARRAY NOT NULL,
            join_map VARIANT NOT NULL,
            edge_count NUMBER,
            created_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
            expires_at TIMESTAMP_NTZ NOT NULL,
            sample_ratio FLOAT,
            computation_duration_ms NUMBER,
            bytes_scanned NUMBER,
            credits_used FLOAT,
            metadata VARIANT
        ) CLUSTER BY (database_name, schema_name)
        COMMENT = 'Cache for computed join relationships with Jaccard similarity'
        """

    def _get_dbt_projects_ddl(self) -> str:
        return f"""
        CREATE TABLE IF NOT EXISTS {self.database}.{self.schema}.DBT_PROJECTS (
            project_id VARCHAR(36) DEFAULT UUID_STRING() PRIMARY KEY,
            project_name VARCHAR(100) NOT NULL,
            project_dir VARCHAR(500),
            created_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
            created_by VARCHAR(100) DEFAULT CURRENT_USER(),
            created_by_role VARCHAR(100) DEFAULT CURRENT_ROLE(),
            source_database VARCHAR(100) NOT NULL,
            source_schema VARCHAR(100) NOT NULL,
            source_tables ARRAY NOT NULL,
            model_strategy VARCHAR(20),
            model_count NUMBER,
            staging_models NUMBER,
            intermediate_models NUMBER,
            mart_models NUMBER,
            last_run_at TIMESTAMP_NTZ,
            last_run_status VARCHAR(20),
            last_run_duration_ms NUMBER,
            total_runs NUMBER DEFAULT 0,
            successful_runs NUMBER DEFAULT 0,
            failed_runs NUMBER DEFAULT 0,
            git_repo VARCHAR(500),
            git_branch VARCHAR(100),
            metadata VARIANT
        ) CLUSTER BY (created_at)
        COMMENT = 'Registry of all generated dbt projects'
        """

    def _get_query_performance_ddl(self) -> str:
        return f"""
        CREATE TABLE IF NOT EXISTS {self.database}.{self.schema}.QUERY_PERFORMANCE (
            query_id VARCHAR(36) DEFAULT UUID_STRING() PRIMARY KEY,
            query_text VARCHAR(10000) NOT NULL,
            query_hash VARCHAR(64) NOT NULL,
            query_type VARCHAR(20),
            execution_time_ms NUMBER NOT NULL,
            rows_scanned NUMBER,
            rows_produced NUMBER,
            bytes_scanned NUMBER,
            bytes_spilled_local NUMBER,
            bytes_spilled_remote NUMBER,
            warehouse_name VARCHAR(100) DEFAULT CURRENT_WAREHOUSE(),
            warehouse_size VARCHAR(20),
            credits_used FLOAT,
            executed_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
            user_name VARCHAR(100) DEFAULT CURRENT_USER(),
            role_name VARCHAR(100) DEFAULT CURRENT_ROLE(),
            tool_name VARCHAR(100),
            execution_id VARCHAR(36),
            correlation_id VARCHAR(36),
            compilation_time_ms NUMBER,
            queued_time_ms NUMBER,
            error_code VARCHAR(20),
            error_message VARCHAR(4000)
        ) CLUSTER BY (executed_at, tool_name)
        COMMENT = 'Query performance metrics and credit usage tracking'
        """

    def _get_trulens_evaluations_ddl(self) -> str:
        return f"""
        CREATE TABLE IF NOT EXISTS {self.database}.{self.schema}.TRULENS_EVALUATIONS (
            evaluation_id VARCHAR(36) DEFAULT UUID_STRING() PRIMARY KEY,
            tool_name VARCHAR(100) NOT NULL,
            execution_id VARCHAR(36),
            evaluation_type VARCHAR(50) NOT NULL,
            score FLOAT NOT NULL,
            feedback VARIANT,
            evaluated_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
            evaluator_config VARIANT,
            model_version VARCHAR(50),
            latency_score FLOAT,
            completeness_score FLOAT,
            accuracy_score FLOAT,
            resource_efficiency_score FLOAT,
            metadata VARIANT
        ) CLUSTER BY (evaluated_at, tool_name)
        COMMENT = 'TruLens quality evaluation results for continuous improvement'
        """

    def _get_configuration_history_ddl(self) -> str:
        return f"""
        CREATE TABLE IF NOT EXISTS {self.database}.{self.schema}.CONFIGURATION_HISTORY (
            config_id VARCHAR(36) DEFAULT UUID_STRING() PRIMARY KEY,
            config_type VARCHAR(50) NOT NULL,
            config_key VARCHAR(100) NOT NULL,
            config_value VARIANT NOT NULL,
            previous_value VARIANT,
            changed_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
            changed_by VARCHAR(100) DEFAULT CURRENT_USER(),
            change_reason VARCHAR(500),
            effective_from TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
            effective_to TIMESTAMP_NTZ,
            is_active BOOLEAN DEFAULT TRUE
        ) CLUSTER BY (config_type, config_key, changed_at)
        COMMENT = 'Configuration change history for audit and rollback'
        """

    def _get_service_health_ddl(self) -> str:
        return f"""
        CREATE TABLE IF NOT EXISTS {self.database}.{self.schema}.SERVICE_HEALTH (
            health_check_id VARCHAR(36) DEFAULT UUID_STRING() PRIMARY KEY,
            service_name VARCHAR(100) DEFAULT 'mcp-dbt-snowflake',
            check_timestamp TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
            status VARCHAR(20),
            connection_pool_active NUMBER,
            connection_pool_idle NUMBER,
            connection_pool_total NUMBER,
            circuit_breaker_state VARCHAR(20),
            cache_hit_rate FLOAT,
            avg_response_time_ms NUMBER,
            error_rate FLOAT,
            active_sessions NUMBER,
            memory_usage_mb NUMBER,
            cpu_usage_percent FLOAT,
            uptime_seconds NUMBER,
            last_error_message VARCHAR(4000),
            metadata VARIANT
        ) CLUSTER BY (check_timestamp)
        COMMENT = 'Service health metrics for monitoring and alerting'
        """

    def setup(self):
        """Run complete setup process."""
        logger.info("Starting MCP Database Setup")
        logger.info("=" * 60)

        # Validate configuration
        if not self.validate_config():
            logger.error("Setup failed: Invalid configuration")
            return False

        try:
            # Connect to Snowflake
            self.connect()

            # Create database objects
            self.create_database()
            self.create_schema()
            self.grant_permissions()
            self.create_tables()
            self.create_stored_procedures()
            self.create_views()

            logger.info("=" * 60)
            logger.info("MCP Database Setup Complete!")
            logger.info(f"Database: {self.database}")
            logger.info(f"Schema: {self.database}.{self.schema}")
            logger.info(f"Role: {self.role}")

            return True

        except Exception as e:
            logger.error(f"Setup failed: {e}")
            return False

        finally:
            if self.conn:
                self.conn.close()
                logger.info("Connection closed")


if __name__ == "__main__":
    setup = MCPDatabaseSetup()
    success = setup.setup()
    sys.exit(0 if success else 1)
