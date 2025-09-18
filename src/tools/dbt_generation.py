"""
dbt generation and execution tools.
"""
from typing import List, Dict, Any, Optional, Union
import logging
import pathlib
import subprocess
import yaml
import json
from jinja2 import Environment, BaseLoader
from mcp.types import Tool
from ..db.client import SnowflakeClient
from ..db.metadata import MetadataStorage
from .base import BaseTool
from .sql_templates import (
    SnowflakeSQLTemplates,
    SQLComplexityLevel,
    ColumnTransformation,
    CTEDefinition,
    SQLPatternLibrary
)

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
    """Tool for generating dbt models with advanced SQL capabilities.

    Supports complex Snowflake SQL patterns including:
    - CTEs (recursive and non-recursive)
    - Window functions and analytical queries
    - JSON/VARIANT processing
    - AI-powered functions (2025)
    - Advanced aggregations and pivots
    """

    name = "generate_models"
    description = "Generate dbt models with advanced Snowflake SQL based on profiling and modeling plan"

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
                },
                "complexity_level": {
                    "type": "string",
                    "enum": ["basic", "intermediate", "advanced", "expert"],
                    "description": "SQL complexity level (default: advanced)"
                },
                "enable_ai_functions": {
                    "type": "boolean",
                    "description": "Enable Snowflake AI functions (2025 features)"
                },
                "custom_transformations": {
                    "type": "array",
                    "description": "Custom column transformations to apply"
                }
            }
        }

    async def execute(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Generate dbt models with advanced SQL capabilities."""
        project_dir = pathlib.Path(arguments['project_dir'])
        source_name = arguments['source_name']
        database = arguments['database']
        schema = arguments['schema']
        table = arguments['table']
        profile_json = arguments['profile_json']
        plan_json = arguments['plan_json']

        # Advanced options
        complexity_str = arguments.get('complexity_level', 'advanced')
        complexity = SQLComplexityLevel[complexity_str.upper()]
        enable_ai = arguments.get('enable_ai_functions', False)
        custom_transforms = arguments.get('custom_transformations', [])

        # Initialize SQL template generator
        sql_generator = SnowflakeSQLTemplates(complexity=complexity)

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

            # Prepare column transformations based on profile
            columns = self._prepare_column_transformations(
                profile_json.get('columns', []),
                custom_transforms
            )

            # Generate advanced staging model
            stg_name = f"stg_{source_name}__{sanitize_alias(table)}"

            # Detect if we have JSON/VARIANT columns
            has_json = any(col.get('type', '').upper() in ['VARIANT', 'OBJECT', 'ARRAY']
                          for col in profile_json.get('columns', []))

            # Generate appropriate staging SQL
            if has_json and complexity in [SQLComplexityLevel.ADVANCED, SQLComplexityLevel.EXPERT]:
                stg_sql = self._generate_json_staging(sql_generator, source_name, table, columns, profile_json)
            else:
                stg_sql = sql_generator.generate_staging_model(
                    source_name=source_name,
                    table_name=table,
                    columns=columns,
                    materialization='view',
                    metadata_columns=True,
                    data_quality_checks=self._generate_quality_checks(profile_json),
                    cluster_keys=self._identify_cluster_keys(profile_json),
                    search_optimization=(complexity == SQLComplexityLevel.EXPERT)
                )

            stg_file = project_dir / 'models' / 'staging' / f'{stg_name}.sql'
            stg_file.write_text(stg_sql)
            created_models.append(stg_name)

            # Generate models based on strategy
            strategy = plan_json.get('strategy', 'obt')

            if strategy == 'star':
                # Generate dimension tables with advanced features
                for dim in plan_json.get('dims', []):
                    dim_name = dim.get('name', f"dim_{source_name}")

                    if complexity in [SQLComplexityLevel.ADVANCED, SQLComplexityLevel.EXPERT]:
                        # Use SCD Type 2 pattern for dimensions if applicable
                        dim_sql = self._generate_scd_dimension(
                            sql_generator, stg_name, dim, profile_json
                        )
                    else:
                        # Simple dimension with deduplication
                        dedup_keys = [dim.get('key', 'id')]
                        dim_sql = self._generate_deduplicated_dimension(
                            sql_generator, stg_name, dim, dedup_keys
                        )

                    dim_file = project_dir / 'models' / 'marts' / f'{dim_name}.sql'
                    dim_file.write_text(dim_sql)
                    created_models.append(dim_name)

                for fact in plan_json.get('facts', []):
                    fact_name = fact.get('name', f"fct_{source_name}")

                    if complexity in [SQLComplexityLevel.ADVANCED, SQLComplexityLevel.EXPERT]:
                        # Generate fact table with aggregations and window functions
                        fact_sql = self._generate_advanced_fact_table(
                            sql_generator, stg_name, fact, profile_json, enable_ai
                        )
                    else:
                        # Simple fact table
                        fact_sql = self._generate_basic_fact_table(
                            sql_generator, stg_name, fact
                        )

                    fact_file = project_dir / 'models' / 'marts' / f'{fact_name}.sql'
                    fact_file.write_text(fact_sql)
                    created_models.append(fact_name)

            else:  # OBT strategy
                obt_name = f"obt_{source_name}"

                if complexity in [SQLComplexityLevel.ADVANCED, SQLComplexityLevel.EXPERT]:
                    # Generate OBT with multiple CTEs and transformations
                    obt_sql = self._generate_advanced_obt(
                        sql_generator, stg_name, profile_json, plan_json, enable_ai
                    )
                else:
                    # Simple OBT
                    obt_sql = f"""
{{{{ config(materialized='table') }}}}

WITH staging AS (
    SELECT * FROM {{{{ ref('{stg_name}') }}}}
)

SELECT * FROM staging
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

            # Generate additional analytical models if expert level
            if complexity == SQLComplexityLevel.EXPERT:
                analytical_models = self._generate_analytical_models(
                    sql_generator, project_dir, stg_name, profile_json, enable_ai
                )
                created_models.extend(analytical_models)

            return {
                "generated": created_models,
                "project_dir": str(project_dir.resolve()),
                "strategy": strategy,
                "complexity_level": complexity.value,
                "ai_features_enabled": enable_ai
            }

        except Exception as e:
            logger.error(f"Error generating models: {e}")
            return {"error": str(e)}

    def _prepare_column_transformations(
        self, columns: List[Dict], custom: List[Dict]
    ) -> List[ColumnTransformation]:
        """Prepare column transformations with type handling."""
        transformations = []
        custom_map = {c['column']: c for c in custom} if custom else {}

        for col in columns:
            col_name = col['name']
            col_type = col.get('type', 'VARCHAR')

            # Check for custom transformation
            if col_name in custom_map:
                custom_trans = custom_map[col_name]
                trans = ColumnTransformation(
                    source_column=col_name,
                    target_column=custom_trans.get('alias', col_name),
                    data_type=col_type,
                    transformation=custom_trans.get('expression'),
                    null_handling=custom_trans.get('null_handling'),
                    validation=custom_trans.get('validation')
                )
            else:
                # Default transformation based on data type
                trans = self._get_default_transformation(col_name, col_type)

            transformations.append(trans)

        return transformations

    def _get_default_transformation(self, col_name: str, col_type: str) -> ColumnTransformation:
        """Get default transformation based on column type."""
        col_type_upper = col_type.upper()

        # Handle timestamps
        if 'TIMESTAMP' in col_type_upper:
            return ColumnTransformation(
                source_column=col_name,
                target_column=col_name,
                data_type=col_type,
                transformation=f"CONVERT_TIMEZONE('UTC', {col_name})"
            )

        # Handle strings with trimming
        elif 'VARCHAR' in col_type_upper or 'TEXT' in col_type_upper:
            return ColumnTransformation(
                source_column=col_name,
                target_column=col_name,
                data_type=col_type,
                transformation=f"TRIM({col_name})"
            )

        # Default - no transformation
        return ColumnTransformation(
            source_column=col_name,
            target_column=col_name,
            data_type=col_type
        )

    def _generate_quality_checks(self, profile: Dict) -> List[Dict]:
        """Generate data quality checks based on profile."""
        checks = []

        # Check for nulls in likely required fields
        for col in profile.get('columns', []):
            if col.get('null_count', 0) == 0:
                checks.append({
                    'name': f"{col['name']}_not_null",
                    'condition': f"{col['name']} IS NOT NULL"
                })

        # Check for duplicates in likely unique fields
        if 'candidate_keys' in profile:
            for key in profile['candidate_keys'][:3]:  # Limit to top 3
                if key.get('uniqueness', 0) > 0.99:
                    checks.append({
                        'name': f"{key['column']}_unique",
                        'condition': f"COUNT(*) OVER (PARTITION BY {key['column']}) = 1"
                    })

        return checks

    def _identify_cluster_keys(self, profile: Dict) -> List[str]:
        """Identify optimal cluster keys from profile."""
        cluster_keys = []

        # Use high cardinality columns that are frequently filtered
        for col in profile.get('columns', []):
            if col.get('distinct_count', 0) > 1000:
                # Prioritize date/timestamp columns
                if 'DATE' in col.get('type', '').upper() or 'TIMESTAMP' in col.get('type', '').upper():
                    cluster_keys.insert(0, col['name'])
                elif len(cluster_keys) < 3:
                    cluster_keys.append(col['name'])

        return cluster_keys[:4]  # Snowflake recommends max 3-4 cluster keys

    def _generate_json_staging(self, generator, source_name, table, columns, profile):
        """Generate staging model for JSON/VARIANT data."""
        json_cols = [col for col in profile.get('columns', [])
                     if col.get('type', '').upper() in ['VARIANT', 'OBJECT', 'ARRAY']]

        if not json_cols:
            return generator.generate_staging_model(
                source_name=source_name,
                table_name=table,
                columns=columns
            )

        # Generate JSON processing model
        json_extractions = []
        for json_col in json_cols:
            # Add common extractions
            json_extractions.extend([
                {'expression': f"value:id::STRING", 'alias': f"{json_col['name']}_id"},
                {'expression': f"value:type::STRING", 'alias': f"{json_col['name']}_type"},
                {'expression': f"value:timestamp::TIMESTAMP", 'alias': f"{json_col['name']}_timestamp"}
            ])

        id_columns = [col['name'] for col in profile.get('columns', [])
                     if 'ID' in col['name'].upper() and col.get('type', '').upper() not in ['VARIANT', 'OBJECT', 'ARRAY']]

        return generator.generate_json_model(
            source_name=source_name,
            table_name=table,
            json_column=json_cols[0]['name'],
            json_extractions=json_extractions,
            id_columns=id_columns or ['ROW_NUMBER() OVER (ORDER BY 1)'],
            recursive=True,
            outer=True
        )

    def _generate_scd_dimension(self, generator, staging_ref, dim_config, profile):
        """Generate SCD Type 2 dimension."""
        business_key = dim_config.get('key', 'id')
        attributes = dim_config.get('attributes', [])

        scd_template = f"""
{{{{ config(
    materialized='incremental',
    unique_key='{business_key}',
    on_schema_change='fail'
) }}}}

{SQLPatternLibrary.scd_type2_pattern()}
"""

        return scd_template.format(
            source_table=f"{{{{ ref('{staging_ref}') }}}}",
            target_table=f"{{{{ this }}}}",
            business_key=business_key,
            hash_column='_row_hash'
        )

    def _generate_deduplicated_dimension(self, generator, staging_ref, dim_config, dedup_keys):
        """Generate dimension with deduplication."""
        ctes = [
            CTEDefinition(
                name="staging",
                query=f"SELECT * FROM {{{{ ref('{staging_ref}') }}}}"
            ),
            CTEDefinition(
                name="deduplicated",
                query=f"""SELECT *,
        {SQLPatternLibrary.deduplication_pattern()}
FROM staging""".format(
                    dedup_keys=', '.join(dedup_keys),
                    order_column='_dbt_loaded_at'
                )
            )
        ]

        final_select = f"""SELECT
    {dim_config.get('key', 'id')},
    {', '.join(dim_config.get('attributes', []))}
FROM deduplicated"""

        return generator.generate_cte_model(
            ctes=ctes,
            final_select=final_select,
            materialization='table'
        )

    def _generate_advanced_fact_table(self, generator, staging_ref, fact_config, profile, enable_ai):
        """Generate fact table with advanced analytics."""
        measures = fact_config.get('measures', [])
        dimensions = fact_config.get('dimensions', [])

        # Add window calculations
        window_calcs = []
        for measure in measures:
            if 'amount' in measure.lower() or 'value' in measure.lower():
                window_calcs.append({
                    'description': f"Running total of {measure}",
                    'function': 'SUM',
                    'column': measure,
                    'partition_by': dimensions[:2] if dimensions else None,
                    'order_by': '_dbt_loaded_at',
                    'frame_clause': 'ROWS UNBOUNDED PRECEDING',
                    'alias': f"{measure}_running_total"
                })

        # Generate with AI features if enabled
        if enable_ai:
            return generator.generate_ai_model(
                source_model=staging_ref,
                materialization='table',
                ai_classify={'text_column': 'description', 'categories': ['high', 'medium', 'low']}
                if any('description' in col['name'].lower() for col in profile.get('columns', [])) else None
            )

        return generator.generate_window_model(
            source_model=staging_ref,
            window_calculations=window_calcs,
            materialization='table'
        )

    def _generate_basic_fact_table(self, generator, staging_ref, fact_config):
        """Generate basic fact table."""
        return f"""
{{{{ config(materialized='table') }}}}

WITH staging AS (
    SELECT * FROM {{{{ ref('{staging_ref}') }}}}
)

SELECT * FROM staging
"""

    def _generate_advanced_obt(self, generator, staging_ref, profile, plan, enable_ai):
        """Generate advanced One Big Table with multiple transformations."""
        # Create multiple CTEs for different transformations
        ctes = [
            CTEDefinition(
                name="base",
                query=f"SELECT * FROM {{{{ ref('{staging_ref}') }}}}"
            )
        ]

        # Add data quality CTE
        ctes.append(CTEDefinition(
            name="quality_checked",
            query=SQLPatternLibrary.data_quality_check_pattern().format(
                table="base",
                unique_column=profile.get('columns', [{'name': 'id'}])[0]['name'],
                required_column=profile.get('columns', [{'name': 'id'}])[0]['name'],
                business_rule="1=1"  # Placeholder
            )
        ))

        # Add enrichment CTE if AI enabled
        if enable_ai:
            ctes.append(CTEDefinition(
                name="ai_enriched",
                query="""SELECT *,
        AI_CLASSIFY(description, ['category_a', 'category_b', 'category_c']) AS ai_category
    FROM quality_checked"""
            ))

        final_select = f"SELECT * FROM {'ai_enriched' if enable_ai else 'quality_checked'}"

        return generator.generate_cte_model(
            ctes=ctes,
            final_select=final_select,
            materialization='table',
            tags=['obt', 'analytics']
        )

    def _generate_analytical_models(self, generator, project_dir, staging_ref, profile, enable_ai):
        """Generate additional analytical models for expert level."""
        models = []

        # Generate time series model if date columns exist
        date_cols = [col for col in profile.get('columns', [])
                    if 'DATE' in col.get('type', '').upper() or 'TIMESTAMP' in col.get('type', '').upper()]

        if date_cols:
            ts_name = f"analytics_time_series_{staging_ref.replace('stg_', '')}"
            ts_sql = f"""
{{{{ config(materialized='table') }}}}

WITH daily_aggregates AS (
    SELECT
        DATE_TRUNC('day', {date_cols[0]['name']}) AS date_day,
        COUNT(*) AS daily_count,
        AVG(CASE WHEN amount IS NOT NULL THEN amount END) AS avg_amount
    FROM {{{{ ref('{staging_ref}') }}}}
    GROUP BY 1
),
with_analytics AS (
    SELECT
        *,
        LAG(daily_count, 1) OVER (ORDER BY date_day) AS prev_day_count,
        LAG(daily_count, 7) OVER (ORDER BY date_day) AS prev_week_count,
        AVG(daily_count) OVER (
            ORDER BY date_day
            ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
        ) AS rolling_7_day_avg
    FROM daily_aggregates
)
SELECT * FROM with_analytics
"""
            ts_file = project_dir / 'models' / 'marts' / 'analytics' / f'{ts_name}.sql'
            ts_file.parent.mkdir(exist_ok=True, parents=True)
            ts_file.write_text(ts_sql)
            models.append(ts_name)

        return models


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
