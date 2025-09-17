-- ============================================================================
-- MCP Database Initialization Script
-- ============================================================================
-- This script creates the MCP database and all required metadata tables
-- Run this once before deploying the MCP dbt-Snowflake service
-- ============================================================================

-- Create MCP database
CREATE DATABASE IF NOT EXISTS MCP_DBT_SNOWFLAKE
    COMMENT = 'MCP dbt-Snowflake metadata and operational database';

-- Use the MCP database
USE DATABASE MCP_DBT_SNOWFLAKE;

-- Create metadata schema
CREATE SCHEMA IF NOT EXISTS MCP_DBT_SNOWFLAKE.METADATA
    COMMENT = 'Schema for MCP metadata storage, caching, and audit trails';

-- Grant usage on database and schema to the service role
-- Replace <your-role> with the actual role used by the service
GRANT USAGE ON DATABASE MCP_DBT_SNOWFLAKE TO ROLE <your-role>;
GRANT ALL ON SCHEMA MCP_DBT_SNOWFLAKE.METADATA TO ROLE <your-role>;
GRANT CREATE TABLE ON SCHEMA MCP_DBT_SNOWFLAKE.METADATA TO ROLE <your-role>;

-- ============================================================================
-- TOOL_EXECUTIONS Table
-- Tracks all tool invocations with input/output and timing
-- ============================================================================
CREATE TABLE IF NOT EXISTS MCP_DBT_SNOWFLAKE.METADATA.TOOL_EXECUTIONS (
    execution_id VARCHAR(36) DEFAULT UUID_STRING() PRIMARY KEY,
    tool_name VARCHAR(100) NOT NULL,
    user_name VARCHAR(100) DEFAULT CURRENT_USER(),
    role_name VARCHAR(100) DEFAULT CURRENT_ROLE(),
    warehouse_name VARCHAR(100) DEFAULT CURRENT_WAREHOUSE(),
    started_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    completed_at TIMESTAMP_NTZ,
    duration_ms NUMBER,
    status VARCHAR(20) CHECK (status IN ('RUNNING', 'SUCCESS', 'FAILED', 'TIMEOUT', 'CANCELLED')),
    input_params VARIANT,
    output_data VARIANT,
    error_message VARCHAR(4000),
    error_details VARIANT,
    correlation_id VARCHAR(36),
    session_id VARCHAR(36),
    client_ip VARCHAR(45),
    created_date DATE DEFAULT CURRENT_DATE()
) CLUSTER BY (created_date, tool_name)
COMMENT = 'Audit trail of all MCP tool executions';

-- Index for common queries
CREATE INDEX IF NOT EXISTS idx_tool_exec_started
    ON MCP_DBT_SNOWFLAKE.METADATA.TOOL_EXECUTIONS (started_at DESC, tool_name);
CREATE INDEX IF NOT EXISTS idx_tool_exec_correlation
    ON MCP_DBT_SNOWFLAKE.METADATA.TOOL_EXECUTIONS (correlation_id);

-- ============================================================================
-- PROFILING_CACHE Table
-- Caches table profile results to reduce redundant profiling
-- ============================================================================
CREATE TABLE IF NOT EXISTS MCP_DBT_SNOWFLAKE.METADATA.PROFILING_CACHE (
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
COMMENT = 'Cache for table profiling results with TTL';

-- Index for cache lookups
CREATE INDEX IF NOT EXISTS idx_profile_cache_lookup
    ON MCP_DBT_SNOWFLAKE.METADATA.PROFILING_CACHE (database_name, schema_name, table_name, expires_at);

-- ============================================================================
-- JOIN_MAP_CACHE Table
-- Caches computed join relationships between tables
-- ============================================================================
CREATE TABLE IF NOT EXISTS MCP_DBT_SNOWFLAKE.METADATA.JOIN_MAP_CACHE (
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
COMMENT = 'Cache for computed join relationships with Jaccard similarity';

-- Index for cache lookups
CREATE INDEX IF NOT EXISTS idx_join_cache_lookup
    ON MCP_DBT_SNOWFLAKE.METADATA.JOIN_MAP_CACHE (database_name, schema_name, expires_at);

-- ============================================================================
-- DBT_PROJECTS Table
-- Tracks all generated dbt projects and their configurations
-- ============================================================================
CREATE TABLE IF NOT EXISTS MCP_DBT_SNOWFLAKE.METADATA.DBT_PROJECTS (
    project_id VARCHAR(36) DEFAULT UUID_STRING() PRIMARY KEY,
    project_name VARCHAR(100) NOT NULL,
    project_dir VARCHAR(500),
    created_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    created_by VARCHAR(100) DEFAULT CURRENT_USER(),
    created_by_role VARCHAR(100) DEFAULT CURRENT_ROLE(),
    source_database VARCHAR(100) NOT NULL,
    source_schema VARCHAR(100) NOT NULL,
    source_tables ARRAY NOT NULL,
    model_strategy VARCHAR(20) CHECK (model_strategy IN ('star', 'obt', 'hybrid')),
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
) CLUSTER BY (created_at DESC)
COMMENT = 'Registry of all generated dbt projects';

-- ============================================================================
-- QUERY_PERFORMANCE Table
-- Tracks performance metrics for all queries executed by MCP
-- ============================================================================
CREATE TABLE IF NOT EXISTS MCP_DBT_SNOWFLAKE.METADATA.QUERY_PERFORMANCE (
    query_id VARCHAR(36) DEFAULT UUID_STRING() PRIMARY KEY,
    query_text VARCHAR(10000) NOT NULL,
    query_hash VARCHAR(64) NOT NULL,
    query_type VARCHAR(20) CHECK (query_type IN ('SELECT', 'INSERT', 'UPDATE', 'DELETE', 'CREATE', 'ALTER', 'DROP', 'OTHER')),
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
) CLUSTER BY (executed_at DESC, tool_name)
COMMENT = 'Query performance metrics and credit usage tracking';

-- Index for performance analysis
CREATE INDEX IF NOT EXISTS idx_query_perf_tool
    ON MCP_DBT_SNOWFLAKE.METADATA.QUERY_PERFORMANCE (tool_name, executed_at DESC);
CREATE INDEX IF NOT EXISTS idx_query_perf_hash
    ON MCP_DBT_SNOWFLAKE.METADATA.QUERY_PERFORMANCE (query_hash);

-- ============================================================================
-- TRULENS_EVALUATIONS Table
-- Stores quality evaluations from TruLens integration
-- ============================================================================
CREATE TABLE IF NOT EXISTS MCP_DBT_SNOWFLAKE.METADATA.TRULENS_EVALUATIONS (
    evaluation_id VARCHAR(36) DEFAULT UUID_STRING() PRIMARY KEY,
    tool_name VARCHAR(100) NOT NULL,
    execution_id VARCHAR(36),
    evaluation_type VARCHAR(50) NOT NULL,
    score FLOAT NOT NULL CHECK (score >= 0 AND score <= 1),
    feedback VARIANT,
    evaluated_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    evaluator_config VARIANT,
    model_version VARCHAR(50),
    latency_score FLOAT,
    completeness_score FLOAT,
    accuracy_score FLOAT,
    resource_efficiency_score FLOAT,
    metadata VARIANT
) CLUSTER BY (evaluated_at DESC, tool_name)
COMMENT = 'TruLens quality evaluation results for continuous improvement';

-- Index for evaluation queries
CREATE INDEX IF NOT EXISTS idx_trulens_tool
    ON MCP_DBT_SNOWFLAKE.METADATA.TRULENS_EVALUATIONS (tool_name, evaluated_at DESC);

-- ============================================================================
-- CONFIGURATION_HISTORY Table
-- Tracks configuration changes over time
-- ============================================================================
CREATE TABLE IF NOT EXISTS MCP_DBT_SNOWFLAKE.METADATA.CONFIGURATION_HISTORY (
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
) CLUSTER BY (config_type, config_key, changed_at DESC)
COMMENT = 'Configuration change history for audit and rollback';

-- ============================================================================
-- SERVICE_HEALTH Table
-- Tracks service health metrics and availability
-- ============================================================================
CREATE TABLE IF NOT EXISTS MCP_DBT_SNOWFLAKE.METADATA.SERVICE_HEALTH (
    health_check_id VARCHAR(36) DEFAULT UUID_STRING() PRIMARY KEY,
    service_name VARCHAR(100) DEFAULT 'mcp-dbt-snowflake',
    check_timestamp TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    status VARCHAR(20) CHECK (status IN ('HEALTHY', 'DEGRADED', 'UNHEALTHY', 'UNKNOWN')),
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
) CLUSTER BY (check_timestamp DESC)
COMMENT = 'Service health metrics for monitoring and alerting';

-- ============================================================================
-- Create cleanup stored procedure
-- ============================================================================
CREATE OR REPLACE PROCEDURE MCP_DBT_SNOWFLAKE.METADATA.CLEANUP_EXPIRED_DATA(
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
    DELETE FROM MCP_DBT_SNOWFLAKE.METADATA.PROFILING_CACHE
    WHERE expires_at < CURRENT_TIMESTAMP()
       OR created_at < DATEADD(day, -:cache_retention_days, CURRENT_TIMESTAMP());
    rows_deleted := SQLROWCOUNT;
    total_deleted := total_deleted + rows_deleted;

    DELETE FROM MCP_DBT_SNOWFLAKE.METADATA.JOIN_MAP_CACHE
    WHERE expires_at < CURRENT_TIMESTAMP()
       OR created_at < DATEADD(day, -:cache_retention_days, CURRENT_TIMESTAMP());
    rows_deleted := SQLROWCOUNT;
    total_deleted := total_deleted + rows_deleted;

    -- Archive old execution records
    DELETE FROM MCP_DBT_SNOWFLAKE.METADATA.TOOL_EXECUTIONS
    WHERE started_at < DATEADD(day, -:retention_days, CURRENT_TIMESTAMP());
    rows_deleted := SQLROWCOUNT;
    total_deleted := total_deleted + rows_deleted;

    -- Archive old query performance records
    DELETE FROM MCP_DBT_SNOWFLAKE.METADATA.QUERY_PERFORMANCE
    WHERE executed_at < DATEADD(day, -:retention_days, CURRENT_TIMESTAMP());
    rows_deleted := SQLROWCOUNT;
    total_deleted := total_deleted + rows_deleted;

    -- Archive old evaluations
    DELETE FROM MCP_DBT_SNOWFLAKE.METADATA.TRULENS_EVALUATIONS
    WHERE evaluated_at < DATEADD(day, -:retention_days, CURRENT_TIMESTAMP());
    rows_deleted := SQLROWCOUNT;
    total_deleted := total_deleted + rows_deleted;

    -- Archive old health checks (keep only last 30 days)
    DELETE FROM MCP_DBT_SNOWFLAKE.METADATA.SERVICE_HEALTH
    WHERE check_timestamp < DATEADD(day, -30, CURRENT_TIMESTAMP());
    rows_deleted := SQLROWCOUNT;
    total_deleted := total_deleted + rows_deleted;

    result_message := 'Cleanup completed. Total rows deleted: ' || total_deleted;
    RETURN result_message;
END;
$$;

-- ============================================================================
-- Create monitoring views
-- ============================================================================

-- Tool execution summary view
CREATE OR REPLACE VIEW MCP_DBT_SNOWFLAKE.METADATA.V_TOOL_EXECUTION_SUMMARY AS
SELECT
    tool_name,
    DATE_TRUNC('hour', started_at) as hour,
    COUNT(*) as execution_count,
    COUNT(CASE WHEN status = 'SUCCESS' THEN 1 END) as successful_count,
    COUNT(CASE WHEN status = 'FAILED' THEN 1 END) as failed_count,
    AVG(duration_ms) as avg_duration_ms,
    MIN(duration_ms) as min_duration_ms,
    MAX(duration_ms) as max_duration_ms,
    PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY duration_ms) as median_duration_ms,
    PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY duration_ms) as p95_duration_ms
FROM MCP_DBT_SNOWFLAKE.METADATA.TOOL_EXECUTIONS
WHERE started_at >= DATEADD(day, -7, CURRENT_TIMESTAMP())
GROUP BY tool_name, DATE_TRUNC('hour', started_at);

-- Cache effectiveness view
CREATE OR REPLACE VIEW MCP_DBT_SNOWFLAKE.METADATA.V_CACHE_EFFECTIVENESS AS
WITH cache_stats AS (
    SELECT
        'PROFILING_CACHE' as cache_type,
        COUNT(*) as total_entries,
        COUNT(CASE WHEN expires_at > CURRENT_TIMESTAMP() THEN 1 END) as valid_entries,
        AVG(profiling_duration_ms) as avg_computation_time_ms,
        SUM(credits_used) as total_credits_saved
    FROM MCP_DBT_SNOWFLAKE.METADATA.PROFILING_CACHE
    UNION ALL
    SELECT
        'JOIN_MAP_CACHE' as cache_type,
        COUNT(*) as total_entries,
        COUNT(CASE WHEN expires_at > CURRENT_TIMESTAMP() THEN 1 END) as valid_entries,
        AVG(computation_duration_ms) as avg_computation_time_ms,
        SUM(credits_used) as total_credits_saved
    FROM MCP_DBT_SNOWFLAKE.METADATA.JOIN_MAP_CACHE
)
SELECT
    cache_type,
    total_entries,
    valid_entries,
    ROUND(valid_entries * 100.0 / NULLIF(total_entries, 0), 2) as cache_hit_rate,
    avg_computation_time_ms,
    total_credits_saved
FROM cache_stats;

-- ============================================================================
-- Create scheduled task for automatic cleanup (optional)
-- ============================================================================
CREATE OR REPLACE TASK MCP_DBT_SNOWFLAKE.METADATA.CLEANUP_TASK
    WAREHOUSE = <your-warehouse>
    SCHEDULE = 'USING CRON 0 2 * * * UTC'  -- Run daily at 2 AM UTC
    COMMENT = 'Daily cleanup of expired metadata'
AS
    CALL MCP_DBT_SNOWFLAKE.METADATA.CLEANUP_EXPIRED_DATA(90, 7);

-- Start the task (uncomment when ready)
-- ALTER TASK MCP_DBT_SNOWFLAKE.METADATA.CLEANUP_TASK RESUME;

-- ============================================================================
-- Grant permissions for monitoring
-- ============================================================================
GRANT SELECT ON ALL TABLES IN SCHEMA MCP_DBT_SNOWFLAKE.METADATA TO ROLE <your-monitoring-role>;
GRANT SELECT ON ALL VIEWS IN SCHEMA MCP_DBT_SNOWFLAKE.METADATA TO ROLE <your-monitoring-role>;

-- ============================================================================
-- Success message
-- ============================================================================
SELECT 'MCP Database initialization complete!' as status,
       CURRENT_DATABASE() as database,
       CURRENT_SCHEMA() as schema,
       CURRENT_TIMESTAMP() as initialized_at;
