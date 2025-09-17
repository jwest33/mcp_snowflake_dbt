"""
dbt generation and execution tools.
"""
from typing import List, Dict, Any, Optional
import logging
import pathlib
import subprocess
import yaml
from jinja2 import Environment, BaseLoader
from mcp.types import Tool
from ..db.client import SnowflakeClient
from ..db.metadata import MetadataStorage
from .base import BaseTool

logger = logging.getLogger(__name__)


def sanitize_alias(text: str) -> str:
    """Sanitize text for use as dbt alias."""
    import re
    return re.sub(r'[^a-zA-Z0-9_]', '_', text).lower()


class GenerateDbtProject(BaseTool):
    """Tool for generating a dbt project skeleton."""

    name = "generate_dbt_project"
    description = "Generate a new dbt project skeleton with proper configuration"

    def get_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "required": ["project_dir"],
            "properties": {
                "project_dir": {
                    "type": "string",
                    "description": "Directory path for the dbt project"
                },
                "project_name": {
                    "type": "string",
                    "description": "Name of the dbt project (default: analytics)"
                },
                "profile_name": {
                    "type": "string",
                    "description": "Name of the dbt profile (default: analytics_profile)"
                }
            }
        }

    async def execute(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Generate a dbt project skeleton."""
        project_dir = pathlib.Path(arguments['project_dir'])
        project_name = arguments.get('project_name', 'analytics')
        profile_name = arguments.get('profile_name', 'analytics_profile')

        try:
            # Create project structure
            project_dir.mkdir(parents=True, exist_ok=True)

            # Create dbt_project.yml
            dbt_config = {
                'name': project_name,
                'version': '1.0.0',
                'profile': profile_name,
                'model-paths': ['models'],
                'analysis-paths': ['analyses'],
                'test-paths': ['tests'],
                'seed-paths': ['data'],
                'macro-paths': ['macros'],
                'snapshot-paths': ['snapshots'],
                'target-path': 'target',
                'clean-targets': ['target', 'dbt_packages'],
                'models': {
                    project_name: {
                        'staging': {
                            '+materialized': 'view'
                        },
                        'intermediate': {
                            '+materialized': 'table'
                        },
                        'marts': {
                            '+materialized': 'table'
                        }
                    }
                },
                'vars': {}
            }

            with open(project_dir / 'dbt_project.yml', 'w') as f:
                yaml.dump(dbt_config, f, default_flow_style=False)

            # Create directory structure
            (project_dir / 'models').mkdir(exist_ok=True)
            (project_dir / 'models' / 'staging').mkdir(exist_ok=True)
            (project_dir / 'models' / 'intermediate').mkdir(exist_ok=True)
            (project_dir / 'models' / 'marts').mkdir(exist_ok=True)
            (project_dir / 'tests').mkdir(exist_ok=True)
            (project_dir / 'macros').mkdir(exist_ok=True)
            (project_dir / 'snapshots').mkdir(exist_ok=True)
            (project_dir / 'analyses').mkdir(exist_ok=True)
            (project_dir / 'data').mkdir(exist_ok=True)

            # Create profiles.yml
            profiles_config = {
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
                            'threads': 4,
                            'client_session_keep_alive': False
                        }
                    },
                    'target': 'dev'
                }
            }

            with open(project_dir / 'profiles.yml', 'w') as f:
                yaml.dump(profiles_config, f, default_flow_style=False)

            return {
                "created": True,
                "project_dir": str(project_dir.resolve()),
                "project_name": project_name,
                "profile_name": profile_name
            }

        except Exception as e:
            logger.error(f"Error generating dbt project: {e}")
            return {"error": str(e)}


class GenerateModels(BaseTool):
    """Tool for generating dbt models based on profiling and plan."""

    name = "generate_models"
    description = "Generate dbt models based on table profiling and modeling plan"

    def get_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "required": ["project_dir", "source_name", "database", "schema", "table", "profile_json", "plan_json"],
            "properties": {
                "project_dir": {
                    "type": "string",
                    "description": "Path to the dbt project directory"
                },
                "source_name": {
                    "type": "string",
                    "description": "Name for the source in dbt"
                },
                "database": {
                    "type": "string",
                    "description": "Source database name"
                },
                "schema": {
                    "type": "string",
                    "description": "Source schema name"
                },
                "table": {
                    "type": "string",
                    "description": "Source table name"
                },
                "profile_json": {
                    "type": "object",
                    "description": "Table profile data from profile_table tool"
                },
                "plan_json": {
                    "type": "object",
                    "description": "Model plan from propose_model_plan tool"
                }
            }
        }

    async def execute(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Generate dbt models."""
        project_dir = pathlib.Path(arguments['project_dir'])
        source_name = arguments['source_name']
        database = arguments['database']
        schema = arguments['schema']
        table = arguments['table']
        profile_json = arguments['profile_json']
        plan_json = arguments['plan_json']

        try:
            created_models = []

            # Generate source YAML
            source_yaml = {
                'version': 2,
                'sources': [{
                    'name': source_name,
                    'database': database,
                    'schema': schema,
                    'tables': [{
                        'name': table,
                        'columns': [
                            {'name': col['name'], 'data_type': col.get('type', 'varchar')}
                            for col in profile_json.get('columns', [])
                        ]
                    }]
                }]
            }

            source_file = project_dir / 'models' / 'staging' / f'{source_name}_sources.yml'
            with open(source_file, 'w') as f:
                yaml.dump(source_yaml, f, default_flow_style=False)

            # Generate staging model
            stg_name = f"stg_{source_name}__{sanitize_alias(table)}"
            stg_sql = f"""
{{{{ config(materialized='view') }}}}

WITH source AS (
    SELECT * FROM {{{{ source('{source_name}', '{table}') }}}}
)

SELECT
    {', '.join(col['name'] for col in profile_json.get('columns', []))}
FROM source
"""
            stg_file = project_dir / 'models' / 'staging' / f'{stg_name}.sql'
            stg_file.write_text(stg_sql)
            created_models.append(stg_name)

            # Generate models based on strategy
            strategy = plan_json.get('strategy', 'obt')

            if strategy == 'star':
                # Generate dimension and fact tables
                for dim in plan_json.get('dims', []):
                    dim_name = dim.get('name', f"dim_{source_name}")
                    dim_sql = f"""
{{{{ config(materialized='table') }}}}

WITH staging AS (
    SELECT * FROM {{{{ ref('{stg_name}') }}}}
)

SELECT DISTINCT
    {dim.get('key', 'id')} AS {dim.get('key', 'id')},
    {', '.join(dim.get('attributes', []))}
FROM staging
"""
                    dim_file = project_dir / 'models' / 'marts' / f'{dim_name}.sql'
                    dim_file.write_text(dim_sql)
                    created_models.append(dim_name)

                for fact in plan_json.get('facts', []):
                    fact_name = fact.get('name', f"fct_{source_name}")
                    fact_sql = f"""
{{{{ config(materialized='table') }}}}

WITH staging AS (
    SELECT * FROM {{{{ ref('{stg_name}') }}}}
)

SELECT
    *
FROM staging
"""
                    fact_file = project_dir / 'models' / 'marts' / f'{fact_name}.sql'
                    fact_file.write_text(fact_sql)
                    created_models.append(fact_name)

            else:  # OBT strategy
                obt_name = f"obt_{source_name}"
                obt_sql = f"""
{{{{ config(materialized='table') }}}}

WITH staging AS (
    SELECT * FROM {{{{ ref('{stg_name}') }}}}
)

SELECT
    *
FROM staging
"""
                obt_file = project_dir / 'models' / 'marts' / f'{obt_name}.sql'
                obt_file.write_text(obt_sql)
                created_models.append(obt_name)

            # Generate schema tests
            test_yaml = {
                'version': 2,
                'models': [{
                    'name': created_models[-1],
                    'columns': [{
                        'name': profile_json.get('columns', [{}])[0].get('name', 'id'),
                        'tests': ['not_null', 'unique']
                    }]
                }]
            }

            test_file = project_dir / 'models' / 'marts' / 'schema.yml'
            with open(test_file, 'w') as f:
                yaml.dump(test_yaml, f, default_flow_style=False)

            return {
                "generated": created_models,
                "project_dir": str(project_dir.resolve()),
                "strategy": strategy
            }

        except Exception as e:
            logger.error(f"Error generating models: {e}")
            return {"error": str(e)}


class RunDbt(BaseTool):
    """Tool for running dbt commands."""

    name = "run_dbt"
    description = "Run dbt commands in a project directory"

    def get_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "required": ["project_dir"],
            "properties": {
                "project_dir": {
                    "type": "string",
                    "description": "Path to the dbt project directory"
                },
                "command": {
                    "type": "string",
                    "enum": ["deps", "build", "test", "compile", "docs", "run"],
                    "description": "dbt command to run (default: build)"
                },
                "selector": {
                    "type": "string",
                    "description": "Model selector for build/test/compile commands"
                }
            }
        }

    async def execute(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Run dbt command."""
        project_dir = pathlib.Path(arguments['project_dir'])
        command = arguments.get('command', 'build')
        selector = arguments.get('selector')

        if not project_dir.exists():
            return {"error": f"Project directory does not exist: {project_dir}"}

        try:
            # Build dbt command
            cmd = ['dbt', command]

            # Add selector if applicable
            if selector and command in ('build', 'test', 'compile', 'run'):
                cmd.extend(['-s', selector])

            # Run the command
            result = subprocess.run(
                cmd,
                cwd=project_dir,
                capture_output=True,
                text=True,
                timeout=300  # 5 minute timeout
            )

            output = {
                "command": ' '.join(cmd),
                "return_code": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "success": result.returncode == 0
            }

            # Store execution in metadata
            if self.metadata_storage:
                await self.metadata_storage.track_tool_execution(
                    tool_name=self.name,
                    input_params=arguments,
                    output_data=output,
                    status="SUCCESS" if output['success'] else "FAILED"
                )

            return output

        except subprocess.TimeoutExpired:
            return {"error": "dbt command timed out after 5 minutes"}
        except FileNotFoundError:
            return {"error": "dbt not found. Please install dbt-snowflake: pip install dbt-snowflake"}
        except Exception as e:
            logger.error(f"Error running dbt: {e}")
            return {"error": str(e)}


# Export tool instances
generate_dbt_project = GenerateDbtProject()
generate_models = GenerateModels()
run_dbt_tool = RunDbt()
