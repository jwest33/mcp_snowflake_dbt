"""
Advanced SQL template system for Snowflake-specific dbt model generation.

This module provides sophisticated SQL generation capabilities supporting:
- Complex CTEs with recursive patterns
- Window functions and analytical queries
- JSON/VARIANT processing with FLATTEN
- Snowflake-specific features (2025 updates)
- Dynamic SQL generation with Jinja2
"""

from typing import Dict, List, Any, Optional, Union
from jinja2 import Environment, DictLoader, select_autoescape
import json
from dataclasses import dataclass, asdict
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class SQLComplexityLevel(Enum):
    """SQL generation complexity levels."""
    BASIC = "basic"          # Simple SELECT with basic transformations
    INTERMEDIATE = "intermediate"  # CTEs, basic joins, aggregations
    ADVANCED = "advanced"     # Window functions, recursive CTEs
    EXPERT = "expert"        # Complex analytical patterns, AI functions


class SnowflakeDialect(Enum):
    """Snowflake-specific SQL features (2025)."""
    # Data types
    VARIANT = "VARIANT"
    OBJECT = "OBJECT"
    ARRAY = "ARRAY"
    GEOGRAPHY = "GEOGRAPHY"
    GEOMETRY = "GEOMETRY"
    VECTOR = "VECTOR"  # New in 2025

    # Functions
    FLATTEN = "FLATTEN"
    PARSE_JSON = "PARSE_JSON"
    ARRAY_AGG = "ARRAY_AGG"
    LISTAGG = "LISTAGG"
    OBJECT_AGG = "OBJECT_AGG"

    # Window functions
    ROW_NUMBER = "ROW_NUMBER"
    RANK = "RANK"
    DENSE_RANK = "DENSE_RANK"
    LAG = "LAG"
    LEAD = "LEAD"
    FIRST_VALUE = "FIRST_VALUE"
    LAST_VALUE = "LAST_VALUE"

    # AI functions (2025)
    AI_FILTER = "AI_FILTER"
    AI_AGG = "AI_AGG"
    AI_CLASSIFY = "AI_CLASSIFY"
    AI_SIMILARITY = "AI_SIMILARITY"

    # Performance features
    CLUSTER_BY = "CLUSTER BY"
    SEARCH_OPTIMIZATION = "SEARCH OPTIMIZATION"

    # Time travel
    AT_TIMESTAMP = "AT(TIMESTAMP)"
    BEFORE_TIMESTAMP = "BEFORE(TIMESTAMP)"


@dataclass
class ColumnTransformation:
    """Define column-level transformations."""
    source_column: str
    target_column: str
    data_type: str
    transformation: Optional[str] = None
    null_handling: Optional[str] = None
    default_value: Optional[Any] = None
    validation: Optional[str] = None


@dataclass
class CTEDefinition:
    """Define a CTE with its properties."""
    name: str
    query: str
    is_recursive: bool = False
    depends_on: List[str] = None
    description: Optional[str] = None


class SnowflakeSQLTemplates:
    """Advanced SQL template generator for Snowflake."""

    def __init__(self, complexity: SQLComplexityLevel = SQLComplexityLevel.ADVANCED):
        self.complexity = complexity
        self.env = self._setup_jinja_env()

    def _setup_jinja_env(self) -> Environment:
        """Configure Jinja2 environment with Snowflake SQL templates."""
        templates = {
            # Basic staging template with transformations
            'staging_advanced': '''
{%- set materialization = materialization or 'view' -%}
{{ config(
    materialized='{{ materialization }}',
    tags=['staging', '{{ source_name }}'],
    {%- if cluster_keys %}
    cluster_by={{ cluster_keys }},
    {%- endif %}
    {%- if search_optimization %}
    search_optimization=true,
    {%- endif %}
    transient={{ transient | default(false) }}
) }}

WITH source AS (
    SELECT
        {%- for col in columns %}
        {{ col.source_column }}
        {%- if col.transformation %} AS {{ col.target_column }}{% endif %}
        {%- if not loop.last %},{% endif %}
        {%- endfor %}
        {%- if metadata_columns %},
        -- Metadata columns
        CURRENT_TIMESTAMP() AS _dbt_loaded_at,
        METADATA$FILENAME AS _source_filename,
        METADATA$FILE_ROW_NUMBER AS _source_row_number
        {%- endif %}
    FROM {{ source('{{ source_name }}', '{{ table_name }}') }}
    {%- if sample_clause %}
    {{ sample_clause }}
    {%- endif %}
    {%- if where_clause %}
    WHERE {{ where_clause }}
    {%- endif %}
)

{%- if data_quality_checks %}
, validated AS (
    SELECT *,
        CASE
        {%- for check in data_quality_checks %}
            WHEN NOT ({{ check.condition }}) THEN '{{ check.name }}'
        {%- endfor %}
            ELSE NULL
        END AS _dbt_data_quality_issues
    FROM source
)
{%- endif %}

SELECT
    {%- for col in final_columns %}
    {%- if col.transformation %}
    {{ col.transformation }} AS {{ col.target_column }}
    {%- else %}
    {{ col.source_column }}
    {%- if col.target_column != col.source_column %} AS {{ col.target_column }}{% endif %}
    {%- endif %}
    {%- if not loop.last %},{% endif %}
    {%- endfor %}
FROM {% if data_quality_checks %}validated{% else %}source{% endif %}
{%- if final_where %}
WHERE {{ final_where }}
{%- endif %}
''',

            # CTE-based transformation template
            'cte_transformation': '''
{{ config(
    materialized='{{ materialization }}',
    tags={{ tags | tojson }}
) }}

{%- for cte in ctes %}
{%- if loop.first %}
WITH {% if cte.is_recursive %}RECURSIVE {% endif %}{{ cte.name }} AS (
{%- else %}
, {{ cte.name }} AS (
{%- endif %}
    {{ cte.query | indent(4) }}
)
{%- endfor %}

{{ final_select }}
''',

            # JSON/VARIANT processing template
            'json_processing': '''
{{ config(
    materialized='{{ materialization }}',
    tags=['json_processing']
) }}

WITH source AS (
    SELECT * FROM {{ source('{{ source_name }}', '{{ table_name }}') }}
),

flattened AS (
    SELECT
        {%- for col in id_columns %}
        s.{{ col }},
        {%- endfor %}
        f.value,
        f.index AS array_index,
        f.key AS object_key,
        f.path AS json_path,
        f.this
    FROM source s,
        LATERAL FLATTEN(
            INPUT => {{ json_column }}
            {%- if path %}, PATH => '{{ path }}'{% endif %}
            {%- if outer %}, OUTER => TRUE{% endif %}
            {%- if recursive %}, RECURSIVE => TRUE{% endif %}
            {%- if mode %}, MODE => '{{ mode }}'{% endif %}
        ) f
),

parsed AS (
    SELECT
        {%- for col in id_columns %}
        {{ col }},
        {%- endfor %}
        {%- for extraction in json_extractions %}
        {{ extraction.expression }} AS {{ extraction.alias }},
        {%- endfor %}
        array_index,
        object_key
    FROM flattened
)

SELECT * FROM parsed
''',

            # Window function analytics template
            'window_analytics': '''
{{ config(
    materialized='{{ materialization }}',
    tags=['analytics', 'window_functions']
) }}

WITH source AS (
    SELECT * FROM {{ ref('{{ source_model }}') }}
),

windowed_calculations AS (
    SELECT
        *,
        {%- for window_calc in window_calculations %}
        -- {{ window_calc.description }}
        {{ window_calc.function }}({{ window_calc.column }})
            OVER (
                {%- if window_calc.partition_by %}
                PARTITION BY {{ window_calc.partition_by | join(', ') }}
                {%- endif %}
                {%- if window_calc.order_by %}
                ORDER BY {{ window_calc.order_by }}
                {%- endif %}
                {%- if window_calc.frame_clause %}
                {{ window_calc.frame_clause }}
                {%- endif %}
            ) AS {{ window_calc.alias }}
        {%- if not loop.last %},{% endif %}
        {%- endfor %}
    FROM source
)

SELECT * FROM windowed_calculations
{%- if qualify_clause %}
QUALIFY {{ qualify_clause }}
{%- endif %}
''',

            # Recursive CTE for hierarchical data
            'recursive_hierarchy': '''
{{ config(
    materialized='{{ materialization }}',
    tags=['hierarchy', 'recursive']
) }}

WITH RECURSIVE hierarchy AS (
    -- Anchor: Start with root level
    SELECT
        {{ id_column }},
        {{ parent_column }},
        {{ label_column }} AS label,
        1 AS level,
        {{ label_column }}::VARCHAR AS path,
        {{ id_column }}::VARCHAR AS hierarchy_sort
    FROM {{ source('{{ source_name }}', '{{ table_name }}') }}
    WHERE {{ parent_column }} IS NULL
        OR {{ parent_column }} = {{ id_column }}

    UNION ALL

    -- Recursive: Add child levels
    SELECT
        c.{{ id_column }},
        c.{{ parent_column }},
        c.{{ label_column }} AS label,
        p.level + 1 AS level,
        p.path || ' > ' || c.{{ label_column }} AS path,
        p.hierarchy_sort || '.' || LPAD(c.{{ id_column }}::VARCHAR, 10, '0') AS hierarchy_sort
    FROM {{ source('{{ source_name }}', '{{ table_name }}') }} c
    INNER JOIN hierarchy p
        ON c.{{ parent_column }} = p.{{ id_column }}
    WHERE c.{{ parent_column }} != c.{{ id_column }}
        AND p.level < {{ max_depth | default(10) }}
)

SELECT
    {{ id_column }},
    {{ parent_column }},
    label,
    level,
    path,
    hierarchy_sort,
    REPEAT('  ', level - 1) || label AS indented_label
FROM hierarchy
ORDER BY hierarchy_sort
''',

            # Advanced aggregation with GROUPING SETS
            'advanced_aggregation': '''
{{ config(
    materialized='{{ materialization }}',
    tags=['aggregation', 'analytics']
) }}

WITH source AS (
    SELECT * FROM {{ ref('{{ source_model }}') }}
),

aggregated AS (
    SELECT
        {%- for dimension in dimensions %}
        {{ dimension }},
        {%- endfor %}
        {%- for measure in measures %}
        {{ measure.function }}({{ measure.column }}) AS {{ measure.alias }}
        {%- if not loop.last %},{% endif %}
        {%- endfor %}
        {%- if grouping_sets %},
        GROUPING({{ dimensions | join(', ') }}) AS grouping_id
        {%- endif %}
    FROM source
    GROUP BY
    {%- if grouping_sets %}
        GROUPING SETS (
            {%- for grouping_set in grouping_sets %}
            ({{ grouping_set | join(', ') }})
            {%- if not loop.last %},{% endif %}
            {%- endfor %}
        )
    {%- elif cube %}
        CUBE({{ dimensions | join(', ') }})
    {%- elif rollup %}
        ROLLUP({{ dimensions | join(', ') }})
    {%- else %}
        {{ dimensions | join(', ') }}
    {%- endif %}
)

SELECT * FROM aggregated
ORDER BY
    {%- for dimension in dimensions %}
    {{ dimension }} NULLS LAST
    {%- if not loop.last %},{% endif %}
    {%- endfor %}
''',

            # Time series analysis with gaps filling
            'time_series': '''
{{ config(
    materialized='{{ materialization }}',
    tags=['time_series', 'analytics']
) }}

WITH date_spine AS (
    {{ dbt_utils.date_spine(
        datepart="{{ datepart }}",
        start_date="{{ start_date }}",
        end_date="{{ end_date }}"
    ) }}
),

source AS (
    SELECT * FROM {{ ref('{{ source_model }}') }}
),

joined AS (
    SELECT
        d.date_{{ datepart }},
        {%- for dimension in dimensions %}
        s.{{ dimension }},
        {%- endfor %}
        {%- for measure in measures %}
        {{ measure }}
        {%- if not loop.last %},{% endif %}
        {%- endfor %}
    FROM date_spine d
    LEFT JOIN source s
        ON d.date_{{ datepart }} = DATE_TRUNC('{{ datepart }}', s.{{ date_column }})
),

gap_filled AS (
    SELECT
        *,
        {%- for measure in fill_measures %}
        -- Fill gaps for {{ measure }}
        COALESCE(
            {{ measure }},
            LAG({{ measure }} IGNORE NULLS) OVER (
                {%- if dimensions %}
                PARTITION BY {{ dimensions | join(', ') }}
                {%- endif %}
                ORDER BY date_{{ datepart }}
            )
        ) AS {{ measure }}_filled
        {%- if not loop.last %},{% endif %}
        {%- endfor %}
    FROM joined
)

SELECT * FROM gap_filled
''',

            # Snowflake AI functions template (2025)
            'ai_analytics': '''
{{ config(
    materialized='{{ materialization }}',
    tags=['ai', 'ml', 'analytics']
) }}

WITH source AS (
    SELECT * FROM {{ ref('{{ source_model }}') }}
),

ai_enriched AS (
    SELECT
        *,
        {%- if ai_classify %}
        -- AI Classification
        AI_CLASSIFY(
            {{ ai_classify.text_column }},
            {{ ai_classify.categories | tojson }}
        ) AS ai_category,
        {%- endif %}

        {%- if ai_similarity %}
        -- AI Similarity scoring
        AI_SIMILARITY(
            {{ ai_similarity.column1 }},
            {{ ai_similarity.column2 }},
            '{{ ai_similarity.method | default("cosine") }}'
        ) AS similarity_score,
        {%- endif %}

        {%- if ai_filter %}
        -- AI-powered filtering
        AI_FILTER(
            {{ ai_filter.column }},
            '{{ ai_filter.condition }}'
        ) AS ai_match,
        {%- endif %}

        {%- if vector_embedding %}
        -- Vector embeddings for semantic search
        TO_VECTOR({{ vector_embedding.column }}) AS embedding_vector
        {%- endif %}
    FROM source
)

SELECT * FROM ai_enriched
{%- if ai_filter %}
WHERE ai_match = TRUE
{%- endif %}
'''
        }

        env = Environment(
            loader=DictLoader(templates),
            autoescape=select_autoescape(),
            trim_blocks=True,
            lstrip_blocks=True
        )

        # Add custom filters
        env.filters['to_snowflake_type'] = self._to_snowflake_type
        env.filters['escape_identifier'] = self._escape_identifier

        return env

    def _to_snowflake_type(self, python_type: str) -> str:
        """Convert Python type hints to Snowflake data types."""
        type_mapping = {
            'str': 'VARCHAR',
            'int': 'NUMBER(38,0)',
            'float': 'FLOAT',
            'bool': 'BOOLEAN',
            'datetime': 'TIMESTAMP_NTZ',
            'date': 'DATE',
            'time': 'TIME',
            'bytes': 'BINARY',
            'dict': 'VARIANT',
            'list': 'ARRAY',
            'object': 'OBJECT'
        }
        return type_mapping.get(python_type, 'VARIANT')

    def _escape_identifier(self, identifier: str) -> str:
        """Properly escape Snowflake identifiers."""
        if not identifier:
            return identifier
        # Check if identifier needs quoting
        needs_quoting = (
            not identifier.replace('_', '').isalnum() or
            identifier[0].isdigit() or
            identifier.upper() in SNOWFLAKE_RESERVED_WORDS
        )
        if needs_quoting:
            return f'"{identifier}"'
        return identifier

    def generate_staging_model(
        self,
        source_name: str,
        table_name: str,
        columns: List[ColumnTransformation],
        **kwargs
    ) -> str:
        """Generate advanced staging model SQL."""
        template = self.env.get_template('staging_advanced')
        return template.render(
            source_name=source_name,
            table_name=table_name,
            columns=columns,
            final_columns=columns,
            **kwargs
        )

    def generate_cte_model(
        self,
        ctes: List[CTEDefinition],
        final_select: str,
        **kwargs
    ) -> str:
        """Generate model with multiple CTEs."""
        template = self.env.get_template('cte_transformation')
        return template.render(
            ctes=ctes,
            final_select=final_select,
            **kwargs
        )

    def generate_json_model(
        self,
        source_name: str,
        table_name: str,
        json_column: str,
        json_extractions: List[Dict[str, str]],
        **kwargs
    ) -> str:
        """Generate JSON/VARIANT processing model."""
        template = self.env.get_template('json_processing')
        return template.render(
            source_name=source_name,
            table_name=table_name,
            json_column=json_column,
            json_extractions=json_extractions,
            **kwargs
        )

    def generate_window_model(
        self,
        source_model: str,
        window_calculations: List[Dict[str, Any]],
        **kwargs
    ) -> str:
        """Generate model with window functions."""
        template = self.env.get_template('window_analytics')
        return template.render(
            source_model=source_model,
            window_calculations=window_calculations,
            **kwargs
        )

    def generate_hierarchy_model(
        self,
        source_name: str,
        table_name: str,
        id_column: str,
        parent_column: str,
        label_column: str,
        **kwargs
    ) -> str:
        """Generate recursive hierarchy model."""
        template = self.env.get_template('recursive_hierarchy')
        return template.render(
            source_name=source_name,
            table_name=table_name,
            id_column=id_column,
            parent_column=parent_column,
            label_column=label_column,
            **kwargs
        )

    def generate_aggregation_model(
        self,
        source_model: str,
        dimensions: List[str],
        measures: List[Dict[str, str]],
        **kwargs
    ) -> str:
        """Generate advanced aggregation model."""
        template = self.env.get_template('advanced_aggregation')
        return template.render(
            source_model=source_model,
            dimensions=dimensions,
            measures=measures,
            **kwargs
        )

    def generate_ai_model(
        self,
        source_model: str,
        **ai_features
    ) -> str:
        """Generate model using Snowflake AI functions (2025)."""
        template = self.env.get_template('ai_analytics')
        return template.render(
            source_model=source_model,
            **ai_features
        )


# Snowflake reserved words for identifier escaping
SNOWFLAKE_RESERVED_WORDS = {
    'ACCOUNT', 'ALL', 'ALTER', 'AND', 'ANY', 'AS', 'BETWEEN', 'BY', 'CASE',
    'CAST', 'CHECK', 'COLUMN', 'CONNECT', 'CONNECTION', 'CREATE', 'CROSS',
    'CURRENT', 'DATABASE', 'DELETE', 'DISTINCT', 'DROP', 'ELSE', 'EXISTS',
    'FALSE', 'FOR', 'FROM', 'FULL', 'GRANT', 'GROUP', 'HAVING', 'IF', 'IN',
    'INCREMENT', 'INNER', 'INSERT', 'INTERSECT', 'INTO', 'IS', 'JOIN', 'LEFT',
    'LIKE', 'LIMIT', 'MINUS', 'NATURAL', 'NOT', 'NULL', 'OF', 'ON', 'OR',
    'ORDER', 'OUTER', 'PRIMARY', 'RECURSIVE', 'REFERENCES', 'REGEXP', 'REVOKE',
    'RIGHT', 'RLIKE', 'ROW', 'ROWS', 'SAMPLE', 'SELECT', 'SET', 'SOME', 'START',
    'TABLE', 'THEN', 'TO', 'TRUE', 'UNION', 'UNIQUE', 'UPDATE', 'USING', 'VALUES',
    'VIEW', 'WHEN', 'WHERE', 'WITH'
}


class SQLPatternLibrary:
    """Library of common SQL patterns for Snowflake."""

    @staticmethod
    def deduplication_pattern() -> str:
        """Pattern for deduplicating rows."""
        return """
    ROW_NUMBER() OVER (
        PARTITION BY {dedup_keys}
        ORDER BY {order_column} DESC
    ) AS rn
QUALIFY rn = 1"""

    @staticmethod
    def scd_type2_pattern() -> str:
        """Pattern for Slowly Changing Dimension Type 2."""
        return """
WITH source_data AS (
    SELECT * FROM {source_table}
),
existing_records AS (
    SELECT * FROM {target_table}
    WHERE is_current = TRUE
),
records_to_update AS (
    SELECT t.*
    FROM existing_records t
    INNER JOIN source_data s
        ON t.{business_key} = s.{business_key}
    WHERE t.{hash_column} != s.{hash_column}
),
records_to_insert AS (
    SELECT s.*,
        TRUE AS is_current,
        CURRENT_TIMESTAMP() AS valid_from,
        NULL::TIMESTAMP AS valid_to
    FROM source_data s
    LEFT JOIN existing_records e
        ON s.{business_key} = e.{business_key}
    WHERE e.{business_key} IS NULL
        OR e.{hash_column} != s.{hash_column}
)
SELECT * FROM records_to_insert"""

    @staticmethod
    def pivot_pattern() -> str:
        """Pattern for pivoting data."""
        return """
PIVOT(
    {agg_function}({value_column})
    FOR {pivot_column} IN ({pivot_values})
) AS p"""

    @staticmethod
    def unpivot_pattern() -> str:
        """Pattern for unpivoting data."""
        return """
UNPIVOT(
    {value_column}
    FOR {name_column} IN ({columns_to_unpivot})
) AS u"""

    @staticmethod
    def change_data_capture_pattern() -> str:
        """Pattern for CDC using streams."""
        return """
SELECT
    *,
    METADATA$ACTION AS cdc_action,
    METADATA$ISUPDATE AS is_update,
    METADATA$ROW_ID AS row_id
FROM {stream_name}
WHERE METADATA$ACTION IN ('INSERT', 'DELETE')"""

    @staticmethod
    def data_quality_check_pattern() -> str:
        """Pattern for data quality checks."""
        return """
WITH quality_checks AS (
    SELECT
        COUNT(*) AS total_records,
        COUNT(DISTINCT {unique_column}) AS unique_records,
        SUM(CASE WHEN {required_column} IS NULL THEN 1 ELSE 0 END) AS null_violations,
        SUM(CASE WHEN NOT ({business_rule}) THEN 1 ELSE 0 END) AS rule_violations
    FROM {table}
)
SELECT
    *,
    CASE
        WHEN null_violations > 0 OR rule_violations > 0 THEN 'FAILED'
        ELSE 'PASSED'
    END AS quality_status
FROM quality_checks"""
