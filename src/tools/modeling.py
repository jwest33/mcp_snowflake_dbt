"""
Data modeling tools for proposing dbt models.
"""
from typing import List, Dict, Any, Optional, Set, Tuple
import logging
from collections import defaultdict
from mcp.types import Tool
from ..db.client import SnowflakeClient
from ..db.metadata import MetadataStorage
from .base import BaseTool

logger = logging.getLogger(__name__)


class ProposeModelPlan(BaseTool):
    """Tool for proposing a dbt modeling plan."""

    name = "propose_model_plan"
    description = "Analyze tables and propose an optimal dbt modeling approach"

    def get_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "required": ["tables"],
            "properties": {
                "tables": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of tables to analyze for modeling"
                },
                "database": {
                    "type": "string",
                    "description": "Database containing the tables"
                },
                "schema": {
                    "type": "string",
                    "description": "Schema containing the tables"
                },
                "strategy": {
                    "type": "string",
                    "enum": ["star", "obt", "hybrid", "auto"],
                    "description": "Modeling strategy to use (default: auto)"
                }
            }
        }

    async def execute(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze tables and propose a modeling strategy."""
        tables = arguments['tables']
        database = arguments.get('database', self.client.auth.database)
        schema = arguments.get('schema', self.client.auth.schema)
        strategy = arguments.get('strategy', 'auto')

        if not database or not schema:
            return {"error": "Database and schema must be specified"}

        try:
            # Analyze table structures
            table_analysis = await self._analyze_tables(database, schema, tables)

            # Determine strategy if auto
            if strategy == 'auto':
                strategy = self._determine_strategy(table_analysis)

            # Generate model plan based on strategy
            model_plan = self._generate_model_plan(
                table_analysis, strategy, database, schema
            )

            result = {
                "database": database,
                "schema": schema,
                "strategy": strategy,
                "tables_analyzed": len(tables),
                "model_plan": model_plan,
                "recommendations": self._generate_recommendations(
                    table_analysis, strategy
                )
            }

            # Store in metadata
            if self.metadata_storage:
                await self.metadata_storage.track_tool_execution(
                    tool_name=self.name,
                    input_params=arguments,
                    output_data=result,
                    status="SUCCESS"
                )

            return result

        except Exception as e:
            logger.error(f"Error proposing model plan: {e}")
            return {"error": str(e)}

    async def _analyze_tables(
        self, database: str, schema: str, tables: List[str]
    ) -> Dict[str, Any]:
        """Analyze table structures to understand relationships."""
        analysis = {}

        for table in tables:
            # Get column information
            query = f"""
            SELECT
                COLUMN_NAME,
                DATA_TYPE,
                IS_NULLABLE
            FROM {database}.INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = '{schema}'
              AND TABLE_NAME = '{table}'
            ORDER BY ORDINAL_POSITION
            """

            _, rows = await self.client.query(query)

            columns = []
            potential_keys = []
            potential_fks = []

            for row in rows:
                col_name = row[0]
                col_type = row[1]
                nullable = row[2] == 'YES'

                columns.append({
                    "name": col_name,
                    "type": col_type,
                    "nullable": nullable
                })

                # Identify potential keys
                if col_name.upper().endswith('_ID') or col_name.upper() == 'ID':
                    if not nullable:
                        potential_keys.append(col_name)
                    else:
                        potential_fks.append(col_name)

            analysis[table] = {
                "columns": columns,
                "potential_keys": potential_keys,
                "potential_fks": potential_fks,
                "column_count": len(columns)
            }

        return analysis

    def _determine_strategy(self, analysis: Dict[str, Any]) -> str:
        """Determine the best modeling strategy based on table analysis."""
        # Count fact-like vs dimension-like tables
        fact_tables = 0
        dim_tables = 0

        for table, info in analysis.items():
            fk_count = len(info['potential_fks'])
            key_count = len(info['potential_keys'])

            # Tables with many FKs are likely facts
            if fk_count >= 3:
                fact_tables += 1
            # Tables with single key and few FKs are likely dimensions
            elif key_count == 1 and fk_count <= 1:
                dim_tables += 1

        # Determine strategy
        if fact_tables >= 1 and dim_tables >= 2:
            return "star"
        elif fact_tables == 0 and dim_tables <= 1:
            return "obt"  # One Big Table for simple schemas
        else:
            return "hybrid"

    def _generate_model_plan(
        self, analysis: Dict[str, Any], strategy: str, database: str, schema: str
    ) -> Dict[str, Any]:
        """Generate a concrete model plan."""
        plan = {
            "staging": [],
            "intermediate": [],
            "marts": []
        }

        if strategy == "star":
            # Create staging for all tables
            for table in analysis.keys():
                plan["staging"].append({
                    "name": f"stg_{table.lower()}",
                    "source_table": table,
                    "type": "staging"
                })

            # Identify fact and dimension tables
            for table, info in analysis.items():
                if len(info['potential_fks']) >= 3:
                    # Fact table
                    plan["marts"].append({
                        "name": f"fct_{table.lower()}",
                        "source": f"stg_{table.lower()}",
                        "type": "fact"
                    })
                else:
                    # Dimension table
                    plan["marts"].append({
                        "name": f"dim_{table.lower()}",
                        "source": f"stg_{table.lower()}",
                        "type": "dimension"
                    })

        elif strategy == "obt":
            # Create staging for all tables
            for table in analysis.keys():
                plan["staging"].append({
                    "name": f"stg_{table.lower()}",
                    "source_table": table,
                    "type": "staging"
                })

            # Create one big table in marts
            plan["marts"].append({
                "name": "obt_analytics",
                "sources": [f"stg_{t.lower()}" for t in analysis.keys()],
                "type": "obt"
            })

        else:  # hybrid
            # Mix of approaches based on table characteristics
            for table, info in analysis.items():
                plan["staging"].append({
                    "name": f"stg_{table.lower()}",
                    "source_table": table,
                    "type": "staging"
                })

                if len(info['columns']) > 20:
                    # Wide table - keep separate
                    plan["marts"].append({
                        "name": f"mart_{table.lower()}",
                        "source": f"stg_{table.lower()}",
                        "type": "mart"
                    })

        return plan

    def _generate_recommendations(
        self, analysis: Dict[str, Any], strategy: str
    ) -> List[str]:
        """Generate recommendations based on analysis."""
        recommendations = []

        # Check for missing keys
        for table, info in analysis.items():
            if not info['potential_keys']:
                recommendations.append(
                    f"Table {table} lacks obvious primary key - consider adding one"
                )

        # Strategy-specific recommendations
        if strategy == "star":
            recommendations.append(
                "Star schema recommended - create fact and dimension tables"
            )
        elif strategy == "obt":
            recommendations.append(
                "One Big Table approach recommended for simpler analytics"
            )

        return recommendations


class InferKeys(BaseTool):
    """Tool for inferring primary and foreign keys."""

    name = "infer_keys"
    description = "Infer primary and foreign keys based on data analysis"

    def get_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "required": ["table_name"],
            "properties": {
                "table_name": {
                    "type": "string",
                    "description": "Table to analyze for keys"
                },
                "database": {
                    "type": "string",
                    "description": "Database containing the table"
                },
                "schema": {
                    "type": "string",
                    "description": "Schema containing the table"
                },
                "sample_size": {
                    "type": "integer",
                    "description": "Number of rows to sample (default: 10000)",
                    "minimum": 100,
                    "maximum": 1000000
                }
            }
        }

    async def execute(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Infer keys based on uniqueness and naming patterns."""
        table_name = arguments['table_name']
        database = arguments.get('database', self.client.auth.database)
        schema = arguments.get('schema', self.client.auth.schema)
        sample_size = arguments.get('sample_size', 10000)

        full_table_name = f"{database}.{schema}.{table_name}"

        try:
            # Get columns
            col_query = f"""
            SELECT COLUMN_NAME, DATA_TYPE
            FROM {database}.INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = '{schema}'
              AND TABLE_NAME = '{table_name}'
            """

            _, col_rows = await self.client.query(col_query)
            columns = [(row[0], row[1]) for row in col_rows]

            # Check uniqueness for potential PKs
            primary_key_candidates = []

            for col_name, col_type in columns:
                if col_name.upper().endswith('_ID') or col_name.upper() == 'ID':
                    # Check uniqueness
                    unique_query = f"""
                    SELECT COUNT(DISTINCT {col_name}) = COUNT(*)
                    FROM (
                        SELECT {col_name}
                        FROM {full_table_name}
                        SAMPLE ({sample_size} ROWS)
                    )
                    """

                    _, unique_rows = await self.client.query(unique_query)
                    is_unique = unique_rows[0][0] if unique_rows else False

                    if is_unique:
                        primary_key_candidates.append(col_name)

            # Identify foreign keys based on naming
            foreign_key_candidates = []
            for col_name, col_type in columns:
                if col_name.upper().endswith('_ID') and col_name.upper() != 'ID':
                    if col_name not in primary_key_candidates:
                        # Likely a foreign key
                        potential_ref_table = col_name[:-3]  # Remove _ID
                        foreign_key_candidates.append({
                            "column": col_name,
                            "potential_reference": potential_ref_table
                        })

            result = {
                "table": table_name,
                "database": database,
                "schema": schema,
                "primary_key_candidates": primary_key_candidates,
                "foreign_key_candidates": foreign_key_candidates,
                "sample_size": sample_size
            }

            return result

        except Exception as e:
            logger.error(f"Error inferring keys: {e}")
            return {"error": str(e)}


class BuildJoinMap(BaseTool):
    """Tool for building a join map between tables."""

    name = "build_join_map"
    description = "Analyze potential joins between tables using column similarity"

    def get_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "required": ["tables"],
            "properties": {
                "tables": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of tables to analyze for joins"
                },
                "database": {
                    "type": "string",
                    "description": "Database containing the tables"
                },
                "schema": {
                    "type": "string",
                    "description": "Schema containing the tables"
                },
                "sample_ratio": {
                    "type": "number",
                    "description": "Sampling ratio for analysis (0.01 to 1.0)",
                    "minimum": 0.01,
                    "maximum": 1.0
                }
            }
        }

    async def execute(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Build a map of potential joins between tables."""
        tables = arguments['tables']
        database = arguments.get('database', self.client.auth.database)
        schema = arguments.get('schema', self.client.auth.schema)
        sample_ratio = arguments.get('sample_ratio', 0.1)

        try:
            # Check cache first
            if self.metadata_storage:
                cached = await self.metadata_storage.get_cached_join_map(
                    database, schema, tables
                )
                if cached:
                    logger.info("Using cached join map")
                    return cached

            # Get columns for all tables
            table_columns = {}
            for table in tables:
                col_query = f"""
                SELECT COLUMN_NAME, DATA_TYPE
                FROM {database}.INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = '{schema}'
                  AND TABLE_NAME = '{table}'
                """

                _, col_rows = await self.client.query(col_query)
                table_columns[table] = [(row[0], row[1]) for row in col_rows]

            # Find potential joins
            join_map = []

            for i, table1 in enumerate(tables):
                for table2 in tables[i+1:]:
                    # Find matching columns
                    cols1 = set(c[0] for c in table_columns[table1])
                    cols2 = set(c[0] for c in table_columns[table2])

                    common_cols = cols1.intersection(cols2)

                    if common_cols:
                        # Calculate Jaccard similarity for column overlap
                        similarity = len(common_cols) / len(cols1.union(cols2))

                        join_map.append({
                            "table1": table1,
                            "table2": table2,
                            "join_columns": list(common_cols),
                            "similarity_score": round(similarity, 3),
                            "join_type": "inner"  # Default assumption
                        })

            # Sort by similarity score
            join_map.sort(key=lambda x: x['similarity_score'], reverse=True)

            result = {
                "database": database,
                "schema": schema,
                "tables": tables,
                "join_map": join_map,
                "edge_count": len(join_map),
                "sample_ratio": sample_ratio
            }

            # Cache the result
            if self.metadata_storage:
                await self.metadata_storage.cache_join_map(
                    database, schema, tables, result, sample_ratio
                )

            return result

        except Exception as e:
            logger.error(f"Error building join map: {e}")
            return {"error": str(e)}


# Export tool instances
propose_model_plan = ProposeModelPlan()
infer_keys_tool = InferKeys()
build_join_map_tool = BuildJoinMap()
