#!/usr/bin/env python3
"""
Generate Snowflake account initialization SQL with direct values (no variables).
This creates valid SQL that can be executed directly in Snowflake.
"""
import os
import sys
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

# Load environment variables
load_dotenv()


def generate_direct_sql():
    """Generate SQL script with direct values, no variables."""

    # Get configuration from .env or use defaults
    user_name = os.getenv('SNOWFLAKE_USER', 'MCP_DBT_USER')
    role_name = os.getenv('SNOWFLAKE_ROLE', 'MCP_DBT_ROLE')
    warehouse_name = os.getenv('SNOWFLAKE_WAREHOUSE', 'MCP_DBT_WH')
    monitor_role = os.getenv('MCP_MONITORING_ROLE') or 'MCP_DBT_MONITOR_ROLE'
    database_name = os.getenv('MCP_DATABASE', 'MCP_DBT_SNOWFLAKE')
    data_database = os.getenv('SNOWFLAKE_DATABASE', 'SNOWFLAKE_SAMPLE_DATA')
    data_schema = os.getenv('SNOWFLAKE_SCHEMA', 'TPCH_SF100')
    account = os.getenv('SNOWFLAKE_ACCOUNT', '')

    # Handle case where monitor role is same as main role
    if monitor_role != role_name:
        # Different monitor role
        monitor_role_create = f"""CREATE ROLE IF NOT EXISTS {monitor_role}
    COMMENT = 'Read-only role for monitoring MCP metadata';"""
        monitor_role_grants = f"""GRANT ROLE {monitor_role} TO USER {user_name};
GRANT ROLE {monitor_role} TO ROLE SYSADMIN;
GRANT ROLE {monitor_role} TO ROLE {role_name};"""
        monitor_warehouse_grant = f"GRANT MONITOR ON WAREHOUSE {warehouse_name} TO ROLE {monitor_role};"
        monitor_db_grants = f"""GRANT USAGE ON DATABASE {database_name} TO ROLE {monitor_role};
GRANT USAGE ON SCHEMA {database_name}.METADATA TO ROLE {monitor_role};
GRANT SELECT ON ALL TABLES IN SCHEMA {database_name}.METADATA TO ROLE {monitor_role};
GRANT SELECT ON ALL VIEWS IN SCHEMA {database_name}.METADATA TO ROLE {monitor_role};"""
    else:
        # Same role for both
        monitor_role_create = "-- Monitor role is same as main role, not creating separate role"
        monitor_role_grants = "-- Monitor role is same as main role, no additional grants needed"
        monitor_warehouse_grant = "-- Monitor role is same as main role, already has access"
        monitor_db_grants = "-- Monitor role is same as main role, already has full access"

    # Generate the SQL script with direct values
    sql_script = f"""-- ============================================================================
-- Snowflake Account Initialization for MCP dbt-Snowflake Server
-- Generated: {datetime.now().isoformat()}
-- ============================================================================
-- Configuration:
--   User: {user_name}
--   Role: {role_name}
--   Warehouse: {warehouse_name}
--   Monitor Role: {monitor_role}
--   MCP Database: {database_name}
--   Data Database: {data_database}
--   Data Schema: {data_schema}
-- ============================================================================

-- Switch to admin role
USE ROLE ACCOUNTADMIN;

-- ============================================================================
-- Create Roles
-- ============================================================================
CREATE ROLE IF NOT EXISTS {role_name}
    COMMENT = 'Role for MCP dbt-Snowflake service operations';

{monitor_role_create}

-- ============================================================================
-- Create User
-- ============================================================================
CREATE USER IF NOT EXISTS {user_name}
    DEFAULT_ROLE = {role_name}
    DEFAULT_WAREHOUSE = {warehouse_name}
    COMMENT = 'Service user for MCP dbt-Snowflake server';

-- Grant roles to user
GRANT ROLE {role_name} TO USER {user_name};

-- Setup role hierarchy
GRANT ROLE {role_name} TO ROLE SYSADMIN;
{monitor_role_grants}

-- ============================================================================
-- Create Warehouse
-- ============================================================================
CREATE WAREHOUSE IF NOT EXISTS {warehouse_name}
    WAREHOUSE_SIZE = 'X-SMALL'
    MIN_CLUSTER_COUNT = 1
    MAX_CLUSTER_COUNT = 3
    SCALING_POLICY = 'STANDARD'
    AUTO_SUSPEND = 60
    AUTO_RESUME = TRUE
    INITIALLY_SUSPENDED = FALSE
    COMMENT = 'Warehouse for MCP dbt-Snowflake operations';

-- Grant warehouse permissions
GRANT USAGE ON WAREHOUSE {warehouse_name} TO ROLE {role_name};
GRANT OPERATE ON WAREHOUSE {warehouse_name} TO ROLE {role_name};
GRANT MONITOR ON WAREHOUSE {warehouse_name} TO ROLE {role_name};
{monitor_warehouse_grant}

-- ============================================================================
-- Create MCP Database
-- ============================================================================
CREATE DATABASE IF NOT EXISTS {database_name}
    COMMENT = 'MCP dbt-Snowflake metadata and operational database';

-- Grant database privileges
GRANT ALL ON DATABASE {database_name} TO ROLE {role_name};

-- Create metadata schema
CREATE SCHEMA IF NOT EXISTS {database_name}.METADATA
    COMMENT = 'Schema for MCP metadata storage';

GRANT ALL ON SCHEMA {database_name}.METADATA TO ROLE {role_name};
{monitor_db_grants}

-- ============================================================================
-- Grant Data Access
-- ============================================================================
-- Grant access to data database
GRANT USAGE ON DATABASE {data_database} TO ROLE {role_name};

-- Grant schema access (handle if schema doesn't exist)
BEGIN
    EXECUTE IMMEDIATE 'GRANT USAGE ON SCHEMA {data_database}.{data_schema} TO ROLE {role_name}';
    EXECUTE IMMEDIATE 'GRANT SELECT ON ALL TABLES IN SCHEMA {data_database}.{data_schema} TO ROLE {role_name}';
    EXECUTE IMMEDIATE 'GRANT SELECT ON ALL VIEWS IN SCHEMA {data_database}.{data_schema} TO ROLE {role_name}';
    EXECUTE IMMEDIATE 'GRANT SELECT ON FUTURE TABLES IN SCHEMA {data_database}.{data_schema} TO ROLE {role_name}';
    EXECUTE IMMEDIATE 'GRANT SELECT ON FUTURE VIEWS IN SCHEMA {data_database}.{data_schema} TO ROLE {role_name}';
EXCEPTION
    WHEN OTHER THEN
        -- Schema might not exist, grant INFORMATION_SCHEMA at minimum
        NULL;
END;

-- ============================================================================
-- System Permissions
-- ============================================================================
-- Grant ability to see account information
GRANT IMPORTED PRIVILEGES ON DATABASE SNOWFLAKE TO ROLE {role_name};

-- Grant task management
GRANT CREATE TASK ON SCHEMA {database_name}.METADATA TO ROLE {role_name};
GRANT EXECUTE TASK ON ACCOUNT TO ROLE {role_name};
"""

    # Generate output filename
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    output_file = Path(__file__).parent / f'init_snowflake_direct_{timestamp}.sql'

    # Write the SQL file
    with open(output_file, 'w') as f:
        f.write(sql_script)

    print(f"Generated valid SQL script: {output_file}")
    print(f"\nConfiguration:")
    print(f"  Account: {account}")
    print(f"  User: {user_name}")
    print(f"  Role: {role_name}")
    print(f"  Warehouse: {warehouse_name}")
    print(f"  MCP Database: {database_name}")
    print(f"  Data Access: {data_database}.{data_schema}")

    print(f"\nTo execute in Snowflake:")
    print(f"  1. Open Snowflake Web UI or SnowSQL")
    print(f"  2. Connect as ACCOUNTADMIN")
    print(f"  3. Copy and paste the contents of: {output_file.name}")
    print(f"  4. Execute the script")

    return output_file


if __name__ == "__main__":
    generate_direct_sql()
