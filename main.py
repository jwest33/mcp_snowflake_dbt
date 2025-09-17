"""
Main entry point for MCP dbt-Snowflake server.
Simplified version using FastMCP similar to the original server.py
"""
import os
import sys
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

# Load environment variables from .env file
print("[STARTUP] Loading environment variables...")
load_dotenv()
print("[STARTUP] Environment variables loaded")

# Add src to path
print("[STARTUP] Adding src to path...")
sys.path.insert(0, str(Path(__file__).parent))
print(f"[STARTUP] Path updated: {sys.path[0]}")

print("[STARTUP] Importing authentication module...")
from src.auth import SnowflakeAuth
print("[STARTUP] Importing database client module...")
from src.db.client import SnowflakeClient
print("[STARTUP] Modules imported successfully")

# Setup basic logging
print("[STARTUP] Setting up logging...")
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)
logger.info("Logger configured")

# Initialize MCP server
logger.info("[STARTUP] Initializing FastMCP server...")
try:
    mcp = FastMCP("mcp-dbt-snowflake")
    logger.info("[STARTUP] FastMCP server initialized")
except Exception as e:
    logger.error(f"[STARTUP] Failed to initialize FastMCP: {e}")
    raise


# ============ Tool Implementations ============

@mcp.tool()
def discover_sources(
    database: Optional[str] = None,
    schema: Optional[str] = None,
    like: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Discover available tables and views in Snowflake."""
    try:
        auth = SnowflakeAuth.from_environment()

        # Override with provided values
        if database:
            auth.database = database
        if schema:
            auth.schema = schema

        with SnowflakeClient(auth) as client:
            if not auth.database or not auth.schema:
                return {"error": "Database and schema must be specified"}

            query = f"""
            SELECT
                TABLE_NAME,
                TABLE_TYPE,
                ROW_COUNT,
                BYTES,
                CREATED,
                LAST_ALTERED
            FROM {auth.database}.INFORMATION_SCHEMA.TABLES
            WHERE TABLE_SCHEMA = '{auth.schema}'
            ORDER BY TABLE_TYPE, TABLE_NAME
            """

            columns, rows = client.query(query)

            tables = []
            for row in rows:
                table_info = {
                    "name": row[0],
                    "type": row[1],
                    "row_count": row[2],
                    "bytes": row[3],
                    "created": str(row[4]) if row[4] else None,
                    "last_altered": str(row[5]) if row[5] else None
                }
                tables.append(table_info)

            return {
                "database": auth.database,
                "schema": auth.schema,
                "tables": tables,
                "count": len(tables)
            }

    except Exception as e:
        logger.error(f"Error discovering sources: {e}")
        return {"error": str(e)}


@mcp.tool()
def profile_table(
    table_name: str,
    database: Optional[str] = None,
    schema: Optional[str] = None,
    sample_rows: int = 100
) -> Dict[str, Any]:
    """Profile a table to understand its structure and data."""
    try:
        auth = SnowflakeAuth.from_environment()

        # Override with provided values
        if database:
            auth.database = database
        if schema:
            auth.schema = schema

        if not auth.database or not auth.schema:
            return {"error": "Database and schema must be specified"}

        with SnowflakeClient(auth) as client:
            # Get columns
            col_query = f"""
            SELECT
                COLUMN_NAME,
                DATA_TYPE,
                IS_NULLABLE
            FROM {auth.database}.INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = '{auth.schema}'
              AND TABLE_NAME = '{table_name}'
            ORDER BY ORDINAL_POSITION
            """

            col_headers, col_rows = client.query(col_query)

            columns = []
            for row in col_rows:
                columns.append({
                    "name": row[0],
                    "type": row[1],
                    "nullable": row[2] == 'YES'
                })

            # Get row count
            count_query = f"""
            SELECT COUNT(*) FROM {auth.database}.{auth.schema}.{table_name}
            """
            _, count_rows = client.query(count_query)
            row_count = count_rows[0][0] if count_rows else 0

            # Get sample data
            sample_query = f"""
            SELECT * FROM {auth.database}.{auth.schema}.{table_name}
            SAMPLE ({sample_rows} ROWS)
            """
            sample_cols, sample_data = client.query(sample_query)

            return {
                "database": auth.database,
                "schema": auth.schema,
                "table_name": table_name,
                "columns": columns,
                "row_count": row_count,
                "sample_data": {
                    "columns": sample_cols,
                    "rows": [list(row) for row in sample_data[:10]]
                }
            }

    except Exception as e:
        logger.error(f"Error profiling table: {e}")
        return {"error": str(e)}


@mcp.tool()
def propose_model_plan(
    tables: List[str],
    database: Optional[str] = None,
    schema: Optional[str] = None,
    strategy: str = "auto"
) -> Dict[str, Any]:
    """Propose a dbt modeling strategy for given tables."""
    try:
        auth = SnowflakeAuth.from_environment()

        if database:
            auth.database = database
        if schema:
            auth.schema = schema

        if not auth.database or not auth.schema:
            return {"error": "Database and schema must be specified"}

        with SnowflakeClient(auth) as client:
            table_analysis = {}

            for table in tables:
                # Get column info
                query = f"""
                SELECT COLUMN_NAME, DATA_TYPE
                FROM {auth.database}.INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = '{auth.schema}'
                  AND TABLE_NAME = '{table}'
                """

                _, rows = client.query(query)

                potential_keys = []
                potential_fks = []

                for row in rows:
                    col_name = row[0]
                    if col_name.upper().endswith('_ID'):
                        if col_name.upper() == 'ID' or col_name.upper().endswith('_ID'):
                            potential_keys.append(col_name)
                        else:
                            potential_fks.append(col_name)

                table_analysis[table] = {
                    "potential_keys": potential_keys,
                    "potential_fks": potential_fks
                }

            # Determine strategy
            if strategy == "auto":
                # Simple heuristic: if we have tables with many FKs, use star schema
                max_fks = max(len(t["potential_fks"]) for t in table_analysis.values())
                strategy = "star" if max_fks >= 3 else "obt"

            # Generate plan
            plan = {
                "strategy": strategy,
                "database": auth.database,
                "schema": auth.schema,
                "tables": tables,
                "analysis": table_analysis
            }

            if strategy == "star":
                plan["staging"] = [f"stg_{t.lower()}" for t in tables]
                plan["facts"] = [{"name": f"fct_main", "source": tables}]
                plan["dimensions"] = [{"name": f"dim_{t.lower()}", "source": t}
                                    for t in tables if len(table_analysis[t]["potential_fks"]) < 3]
            else:
                plan["staging"] = [f"stg_{t.lower()}" for t in tables]
                plan["obt"] = {"name": "obt_analytics", "sources": tables}

            return plan

    except Exception as e:
        logger.error(f"Error proposing model plan: {e}")
        return {"error": str(e)}


@mcp.tool()
def generate_dbt_project(
    project_dir: str,
    project_name: str = "analytics",
    profile_name: str = "analytics_profile"
) -> Dict[str, Any]:
    """Generate a dbt project skeleton."""
    import yaml

    try:
        project_path = Path(project_dir)
        project_path.mkdir(parents=True, exist_ok=True)

        # Create dbt_project.yml
        dbt_config = {
            'name': project_name,
            'version': '1.0.0',
            'profile': profile_name,
            'model-paths': ['models'],
            'models': {
                project_name: {
                    'staging': {'materialized': 'view'},
                    'marts': {'materialized': 'table'}
                }
            }
        }

        with open(project_path / 'dbt_project.yml', 'w') as f:
            yaml.dump(dbt_config, f, default_flow_style=False)

        # Create directories
        (project_path / 'models').mkdir(exist_ok=True)
        (project_path / 'models' / 'staging').mkdir(exist_ok=True)
        (project_path / 'models' / 'marts').mkdir(exist_ok=True)

        # Create profiles.yml
        profiles = {
            profile_name: {
                'outputs': {
                    'dev': {
                        'type': 'snowflake',
                        'account': '{{ env_var("SNOWFLAKE_ACCOUNT") }}',
                        'user': '{{ env_var("SNOWFLAKE_USER") }}',
                        'password': '{{ env_var("SNOWFLAKE_PASSWORD") }}',
                        'role': '{{ env_var("SNOWFLAKE_ROLE") }}',
                        'warehouse': '{{ env_var("SNOWFLAKE_WAREHOUSE") }}',
                        'database': '{{ env_var("SNOWFLAKE_DATABASE") }}',
                        'schema': '{{ env_var("SNOWFLAKE_SCHEMA") }}',
                        'threads': 1
                    }
                },
                'target': 'dev'
            }
        }

        with open(project_path / 'profiles.yml', 'w') as f:
            yaml.dump(profiles, f, default_flow_style=False)

        return {
            "created": True,
            "project_dir": str(project_path.resolve()),
            "project_name": project_name
        }

    except Exception as e:
        logger.error(f"Error generating dbt project: {e}")
        return {"error": str(e)}


@mcp.tool()
def run_dbt(
    project_dir: str,
    command: str = "build",
    selector: Optional[str] = None
) -> Dict[str, Any]:
    """Run dbt commands."""
    import subprocess

    try:
        project_path = Path(project_dir)
        if not project_path.exists():
            return {"error": f"Project directory does not exist: {project_dir}"}

        # Build command
        cmd = ['dbt', command]
        if selector and command in ('build', 'run', 'test'):
            cmd.extend(['-s', selector])

        # Run command
        result = subprocess.run(
            cmd,
            cwd=project_path,
            capture_output=True,
            text=True,
            timeout=300
        )

        return {
            "command": ' '.join(cmd),
            "return_code": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "success": result.returncode == 0
        }

    except subprocess.TimeoutExpired:
        return {"error": "Command timed out after 5 minutes"}
    except FileNotFoundError:
        return {"error": "dbt not found. Install with: pip install dbt-snowflake"}
    except Exception as e:
        return {"error": str(e)}


def create_mcp_config():
    """Create or update MCP server config file."""
    import json

    logger.info("[CONFIG] Creating MCP server config...")

    # Write config to project directory
    config_dir = Path(__file__).parent
    config_file = config_dir / "mcp_config.json"

    # Get absolute path to main.py
    main_script = Path(__file__).resolve()
    python_exe = sys.executable

    # New server config for this MCP server
    new_server_config = {
        "command": python_exe,
        "args": [str(main_script)],
        "env": {
            "SNOWFLAKE_ACCOUNT": os.getenv("SNOWFLAKE_ACCOUNT", ""),
            "SNOWFLAKE_USER": os.getenv("SNOWFLAKE_USER", ""),
            "SNOWFLAKE_PASSWORD": os.getenv("SNOWFLAKE_PASSWORD", ""),
            "SNOWFLAKE_ROLE": os.getenv("SNOWFLAKE_ROLE", ""),
            "SNOWFLAKE_WAREHOUSE": os.getenv("SNOWFLAKE_WAREHOUSE", ""),
            "SNOWFLAKE_DATABASE": os.getenv("SNOWFLAKE_DATABASE", ""),
            "SNOWFLAKE_SCHEMA": os.getenv("SNOWFLAKE_SCHEMA", ""),
            "SNOWFLAKE_AUTHENTICATOR": os.getenv("SNOWFLAKE_AUTHENTICATOR", "snowflake"),
            "SNOWFLAKE_OAUTH_TOKEN": os.getenv("SNOWFLAKE_OAUTH_TOKEN", ""),
            "SNOWFLAKE_PRIVATE_KEY_PATH": os.getenv("SNOWFLAKE_PRIVATE_KEY_PATH", "")
        }
    }

    # Remove empty environment variables
    new_server_config["env"] = {k: v for k, v in new_server_config["env"].items() if v}

    try:
        # Load existing config or create new one
        if config_file.exists():
            with open(config_file, 'r') as f:
                config = json.load(f)
            logger.info(f"[CONFIG] Found existing config at {config_file}")
        else:
            config = {"mcpServers": {}}
            logger.info(f"[CONFIG] Creating new config at {config_file}")

        # Ensure mcpServers key exists
        if "mcpServers" not in config:
            config["mcpServers"] = {}

        # Update or add our server config
        config["mcpServers"]["mcp-dbt-snowflake"] = new_server_config

        # Write updated config
        with open(config_file, 'w') as f:
            json.dump(config, f, indent=2)

        logger.info(f"[CONFIG] Successfully updated MCP config at {config_file}")
        logger.info("[CONFIG] Restart to load the new configuration")

        return True

    except Exception as e:
        logger.error(f"[CONFIG] Failed to create/update MCP config: {e}")
        return False


def main():
    """Run the MCP server."""
    logger.info("[MAIN] Starting MCP dbt-Snowflake server")

    # Create/update MCP config
    create_mcp_config()

    # Check environment
    logger.info("[MAIN] Checking environment variables...")
    required_vars = ['SNOWFLAKE_ACCOUNT', 'SNOWFLAKE_USER']
    missing = [v for v in required_vars if not os.getenv(v)]

    if missing:
        logger.warning(f"[MAIN] Missing environment variables: {missing}")
        logger.info("[MAIN] Please set these in your .env file")
    else:
        logger.info("[MAIN] All required environment variables found")

    # Run server
    logger.info("[MAIN] Starting MCP server with mcp.run()...")
    logger.info("[MAIN] Server is now listening for requests")

    try:
        mcp.run()
    except KeyboardInterrupt:
        logger.info("[MAIN] Server stopped by user")
    except Exception as e:
        logger.error(f"[MAIN] Server error: {e}", exc_info=True)
        raise


if __name__ == "__main__":
    print("[STARTUP] Script started")
    main()
    print("[STARTUP] Script ended")
