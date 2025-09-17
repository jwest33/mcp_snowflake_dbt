"""
Data discovery tools for exploring Snowflake databases.
"""
from typing import List, Dict, Any, Optional
import logging
from mcp.types import Tool
from ..db.client import SnowflakeClient
from ..db.metadata import MetadataStorage
from .base import BaseTool

logger = logging.getLogger(__name__)


class DiscoverSources(BaseTool):
    """Tool for discovering available data sources in Snowflake."""

    name = "discover_sources"
    description = "Discover available tables and views in a Snowflake database/schema"

    def get_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "database": {
                    "type": "string",
                    "description": "Database to explore (optional, uses default if not provided)"
                },
                "schema": {
                    "type": "string",
                    "description": "Schema to explore (optional, uses default if not provided)"
                }
            }
        }

    async def execute(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the discovery tool."""
        database = arguments.get('database', self.client.auth.database)
        schema = arguments.get('schema', self.client.auth.schema)

        if not database or not schema:
            return {
                "error": "Database and schema must be specified or set in configuration"
            }

        try:
            # Query information schema for tables and views
            query = f"""
            SELECT
                TABLE_NAME,
                TABLE_TYPE,
                ROW_COUNT,
                BYTES,
                CREATED,
                LAST_ALTERED,
                COMMENT
            FROM {database}.INFORMATION_SCHEMA.TABLES
            WHERE TABLE_SCHEMA = '{schema}'
            ORDER BY TABLE_TYPE, TABLE_NAME
            """

            columns, rows = await self.client.query(query)

            tables = []
            views = []

            for row in rows:
                obj_info = {
                    "name": row[0],
                    "type": row[1],
                    "row_count": row[2],
                    "bytes": row[3],
                    "created": str(row[4]) if row[4] else None,
                    "last_altered": str(row[5]) if row[5] else None,
                    "comment": row[6]
                }

                if row[1] == 'BASE TABLE':
                    tables.append(obj_info)
                else:
                    views.append(obj_info)

            result = {
                "database": database,
                "schema": schema,
                "tables": tables,
                "views": views,
                "summary": {
                    "total_tables": len(tables),
                    "total_views": len(views),
                    "total_rows": sum(t.get('row_count', 0) or 0 for t in tables),
                    "total_bytes": sum(t.get('bytes', 0) or 0 for t in tables)
                }
            }

            # Store in metadata if enabled
            if self.metadata_storage:
                await self.metadata_storage.track_tool_execution(
                    tool_name=self.name,
                    input_params=arguments,
                    output_data=result,
                    status="SUCCESS"
                )

            return result

        except Exception as e:
            logger.error(f"Error discovering sources: {e}")

            if self.metadata_storage:
                await self.metadata_storage.track_tool_execution(
                    tool_name=self.name,
                    input_params=arguments,
                    error_message=str(e),
                    status="FAILED"
                )

            return {"error": str(e)}


class ProfileTable(BaseTool):
    """Tool for profiling a specific table."""

    name = "profile_table"
    description = "Profile a table to understand its structure and data characteristics"

    def get_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "required": ["table_name"],
            "properties": {
                "table_name": {
                    "type": "string",
                    "description": "Name of the table to profile"
                },
                "database": {
                    "type": "string",
                    "description": "Database containing the table (optional)"
                },
                "schema": {
                    "type": "string",
                    "description": "Schema containing the table (optional)"
                },
                "sample_ratio": {
                    "type": "number",
                    "description": "Sampling ratio (0.01 to 1.0, default 0.1)",
                    "minimum": 0.01,
                    "maximum": 1.0
                }
            }
        }

    async def execute(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the table profiling."""
        table_name = arguments['table_name']
        database = arguments.get('database', self.client.auth.database)
        schema = arguments.get('schema', self.client.auth.schema)
        sample_ratio = arguments.get('sample_ratio', 0.1)

        if not database or not schema:
            return {
                "error": "Database and schema must be specified or set in configuration"
            }

        full_table_name = f"{database}.{schema}.{table_name}"

        try:
            # Check cache first
            if self.metadata_storage:
                cached = await self.metadata_storage.get_cached_profile(
                    database, schema, table_name
                )
                if cached:
                    logger.info(f"Using cached profile for {full_table_name}")
                    return cached

            # Get column information
            columns_query = f"""
            SELECT
                COLUMN_NAME,
                DATA_TYPE,
                IS_NULLABLE,
                CHARACTER_MAXIMUM_LENGTH,
                NUMERIC_PRECISION,
                NUMERIC_SCALE,
                COLUMN_DEFAULT,
                COMMENT
            FROM {database}.INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = '{schema}'
              AND TABLE_NAME = '{table_name}'
            ORDER BY ORDINAL_POSITION
            """

            col_info, col_rows = await self.client.query(columns_query)

            columns = []
            for row in col_rows:
                columns.append({
                    "name": row[0],
                    "type": row[1],
                    "nullable": row[2] == 'YES',
                    "max_length": row[3],
                    "precision": row[4],
                    "scale": row[5],
                    "default": row[6],
                    "comment": row[7]
                })

            # Get basic statistics with sampling
            if sample_ratio < 1.0:
                sample_clause = f"SAMPLE ({sample_ratio * 100})"
            else:
                sample_clause = ""

            stats_query = f"""
            SELECT COUNT(*) as row_count
            FROM {full_table_name} {sample_clause}
            """

            _, stats_rows = await self.client.query(stats_query)
            estimated_rows = int(stats_rows[0][0] / sample_ratio) if stats_rows else 0

            # Get sample data
            sample_query = f"""
            SELECT *
            FROM {full_table_name}
            LIMIT 10
            """

            sample_cols, sample_rows = await self.client.query(sample_query)

            result = {
                "database": database,
                "schema": schema,
                "table_name": table_name,
                "columns": columns,
                "statistics": {
                    "estimated_row_count": estimated_rows,
                    "column_count": len(columns),
                    "sample_ratio": sample_ratio
                },
                "sample_data": {
                    "columns": sample_cols,
                    "rows": [list(row) for row in sample_rows[:5]]  # Limit sample
                }
            }

            # Cache the result
            if self.metadata_storage:
                await self.metadata_storage.cache_profile(
                    database, schema, table_name, result, sample_ratio
                )

                await self.metadata_storage.track_tool_execution(
                    tool_name=self.name,
                    input_params=arguments,
                    output_data=result,
                    status="SUCCESS"
                )

            return result

        except Exception as e:
            logger.error(f"Error profiling table {full_table_name}: {e}")

            if self.metadata_storage:
                await self.metadata_storage.track_tool_execution(
                    tool_name=self.name,
                    input_params=arguments,
                    error_message=str(e),
                    status="FAILED"
                )

            return {"error": str(e)}


# Export tool instances
discover_sources = DiscoverSources()
profile_table_tool = ProfileTable()
