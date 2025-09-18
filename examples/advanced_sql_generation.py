"""
Example demonstrating advanced SQL generation capabilities for Snowflake.

This example shows how to generate complex dbt models with:
- CTEs (recursive and non-recursive)
- Window functions
- JSON/VARIANT processing
- AI functions (2025)
- Performance optimizations
"""

import asyncio
import json
from pathlib import Path
from src.tools.sql_templates import (
    SnowflakeSQLTemplates,
    SQLComplexityLevel,
    ColumnTransformation,
    CTEDefinition,
    SQLPatternLibrary
)
from src.tools.sql_validator import (
    SnowflakeSQLValidator,
    ValidationLevel,
    SQLDialectConverter
)


async def demonstrate_staging_with_transformations():
    """Generate advanced staging model with transformations."""
    print("\n=== Advanced Staging Model ===\n")

    generator = SnowflakeSQLTemplates(complexity=SQLComplexityLevel.ADVANCED)

    # Define column transformations
    columns = [
        ColumnTransformation(
            source_column="order_id",
            target_column="order_id",
            data_type="NUMBER",
            validation="order_id > 0"
        ),
        ColumnTransformation(
            source_column="customer_email",
            target_column="customer_email_clean",
            data_type="VARCHAR",
            transformation="LOWER(TRIM(customer_email))",
            null_handling="COALESCE(customer_email, 'unknown@example.com')"
        ),
        ColumnTransformation(
            source_column="order_date",
            target_column="order_date_utc",
            data_type="TIMESTAMP_NTZ",
            transformation="CONVERT_TIMEZONE('UTC', order_date)"
        ),
        ColumnTransformation(
            source_column="order_amount",
            target_column="order_amount",
            data_type="NUMBER(18,2)",
            validation="order_amount >= 0"
        ),
        ColumnTransformation(
            source_column="order_metadata",
            target_column="order_metadata",
            data_type="VARIANT"
        )
    ]

    # Generate staging SQL
    sql = generator.generate_staging_model(
        source_name="ecommerce",
        table_name="raw_orders",
        columns=columns,
        materialization="view",
        metadata_columns=True,
        data_quality_checks=[
            {
                "name": "valid_email",
                "condition": "REGEXP_LIKE(customer_email_clean, '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Z|a-z]{2,}$')"
            },
            {
                "name": "future_date_check",
                "condition": "order_date_utc <= CURRENT_TIMESTAMP()"
            }
        ],
        cluster_keys=["order_date_utc", "customer_email_clean"],
        search_optimization=True
    )

    print(sql)
    return sql


async def demonstrate_json_processing():
    """Generate model for JSON/VARIANT processing."""
    print("\n=== JSON/VARIANT Processing Model ===\n")

    generator = SnowflakeSQLTemplates(complexity=SQLComplexityLevel.EXPERT)

    sql = generator.generate_json_model(
        source_name="events",
        table_name="raw_events",
        json_column="event_data",
        json_extractions=[
            {"expression": "value:user_id::STRING", "alias": "user_id"},
            {"expression": "value:event_type::STRING", "alias": "event_type"},
            {"expression": "value:timestamp::TIMESTAMP", "alias": "event_timestamp"},
            {"expression": "value:properties:browser::STRING", "alias": "browser"},
            {"expression": "value:properties:country::STRING", "alias": "country"},
            {"expression": "value:metrics:duration::NUMBER", "alias": "duration_ms"},
            {"expression": "ARRAY_SIZE(value:items)", "alias": "item_count"}
        ],
        id_columns=["event_id", "session_id"],
        path="$.events",
        recursive=True,
        outer=True
    )

    print(sql)
    return sql


async def demonstrate_window_analytics():
    """Generate model with complex window functions."""
    print("\n=== Window Analytics Model ===\n")

    generator = SnowflakeSQLTemplates(complexity=SQLComplexityLevel.ADVANCED)

    window_calculations = [
        {
            "description": "Customer lifetime value running total",
            "function": "SUM",
            "column": "order_amount",
            "partition_by": ["customer_id"],
            "order_by": "order_date",
            "frame_clause": "ROWS UNBOUNDED PRECEDING",
            "alias": "customer_ltv"
        },
        {
            "description": "Order rank within customer",
            "function": "ROW_NUMBER",
            "column": "",
            "partition_by": ["customer_id"],
            "order_by": "order_date",
            "alias": "order_sequence"
        },
        {
            "description": "Days since last order",
            "function": "LAG",
            "column": "order_date",
            "partition_by": ["customer_id"],
            "order_by": "order_date",
            "alias": "prev_order_date"
        },
        {
            "description": "Percentile ranking by amount",
            "function": "PERCENT_RANK",
            "column": "",
            "partition_by": ["DATE_TRUNC('month', order_date)"],
            "order_by": "order_amount",
            "alias": "amount_percentile"
        },
        {
            "description": "Moving average of order amounts",
            "function": "AVG",
            "column": "order_amount",
            "partition_by": ["customer_id"],
            "order_by": "order_date",
            "frame_clause": "ROWS BETWEEN 2 PRECEDING AND CURRENT ROW",
            "alias": "moving_avg_amount"
        }
    ]

    sql = generator.generate_window_model(
        source_model="stg_orders",
        window_calculations=window_calculations,
        materialization="table",
        qualify_clause="order_sequence <= 10"  # Keep only first 10 orders per customer
    )

    print(sql)
    return sql


async def demonstrate_recursive_hierarchy():
    """Generate recursive CTE for hierarchical data."""
    print("\n=== Recursive Hierarchy Model ===\n")

    generator = SnowflakeSQLTemplates()

    sql = generator.generate_hierarchy_model(
        source_name="organization",
        table_name="employees",
        id_column="employee_id",
        parent_column="manager_id",
        label_column="employee_name",
        materialization="view",
        max_depth=10
    )

    print(sql)
    return sql


async def demonstrate_advanced_aggregation():
    """Generate model with GROUPING SETS, CUBE, and ROLLUP."""
    print("\n=== Advanced Aggregation Model ===\n")

    generator = SnowflakeSQLTemplates(complexity=SQLComplexityLevel.EXPERT)

    sql = generator.generate_aggregation_model(
        source_model="fct_sales",
        dimensions=["product_category", "store_region", "sale_year", "sale_quarter"],
        measures=[
            {"function": "SUM", "column": "sale_amount", "alias": "total_sales"},
            {"function": "COUNT", "column": "*", "alias": "transaction_count"},
            {"function": "AVG", "column": "sale_amount", "alias": "avg_sale_amount"},
            {"function": "COUNT", "column": "DISTINCT customer_id", "alias": "unique_customers"},
            {"function": "STDDEV", "column": "sale_amount", "alias": "sales_stddev"}
        ],
        grouping_sets=[
            ["product_category", "store_region"],
            ["product_category", "sale_year"],
            ["store_region", "sale_year"],
            ["sale_year", "sale_quarter"],
            []  # Grand total
        ],
        materialization="table"
    )

    print(sql)
    return sql


async def demonstrate_ai_analytics():
    """Generate model using Snowflake AI functions (2025)."""
    print("\n=== AI-Powered Analytics Model ===\n")

    generator = SnowflakeSQLTemplates(complexity=SQLComplexityLevel.EXPERT)

    sql = generator.generate_ai_model(
        source_model="stg_customer_interactions",
        materialization="table",
        ai_classify={
            "text_column": "interaction_transcript",
            "categories": ["complaint", "inquiry", "feedback", "purchase_intent"]
        },
        ai_similarity={
            "column1": "customer_query",
            "column2": "knowledge_base_answer",
            "method": "cosine"
        },
        ai_filter={
            "column": "review_text",
            "condition": "contains negative sentiment about shipping"
        },
        vector_embedding={
            "column": "product_description"
        }
    )

    print(sql)
    return sql


async def demonstrate_complex_cte_model():
    """Generate model with multiple interdependent CTEs."""
    print("\n=== Complex CTE Model ===\n")

    generator = SnowflakeSQLTemplates(complexity=SQLComplexityLevel.EXPERT)

    ctes = [
        CTEDefinition(
            name="daily_sales",
            query="""SELECT
        DATE_TRUNC('day', order_timestamp) AS sale_date,
        product_id,
        SUM(quantity * unit_price) AS daily_revenue,
        COUNT(DISTINCT order_id) AS order_count
    FROM {{ ref('stg_orders') }}
    GROUP BY 1, 2""",
            is_recursive=False
        ),
        CTEDefinition(
            name="product_metrics",
            query="""SELECT
        product_id,
        AVG(daily_revenue) AS avg_daily_revenue,
        STDDEV(daily_revenue) AS revenue_stddev,
        MAX(daily_revenue) AS max_daily_revenue
    FROM daily_sales
    GROUP BY product_id""",
            is_recursive=False,
            depends_on=["daily_sales"]
        ),
        CTEDefinition(
            name="anomaly_detection",
            query="""SELECT
        ds.*,
        pm.avg_daily_revenue,
        pm.revenue_stddev,
        CASE
            WHEN ds.daily_revenue > pm.avg_daily_revenue + (2 * pm.revenue_stddev) THEN 'HIGH'
            WHEN ds.daily_revenue < pm.avg_daily_revenue - (2 * pm.revenue_stddev) THEN 'LOW'
            ELSE 'NORMAL'
        END AS revenue_anomaly
    FROM daily_sales ds
    JOIN product_metrics pm ON ds.product_id = pm.product_id""",
            is_recursive=False,
            depends_on=["daily_sales", "product_metrics"]
        ),
        CTEDefinition(
            name="enriched_anomalies",
            query="""SELECT
        a.*,
        LAG(revenue_anomaly) OVER (PARTITION BY product_id ORDER BY sale_date) AS prev_anomaly,
        LEAD(revenue_anomaly) OVER (PARTITION BY product_id ORDER BY sale_date) AS next_anomaly,
        COUNT(*) OVER (
            PARTITION BY product_id, revenue_anomaly
            ORDER BY sale_date
            ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
        ) AS anomaly_streak
    FROM anomaly_detection a""",
            is_recursive=False,
            depends_on=["anomaly_detection"]
        )
    ]

    final_select = """SELECT
    *,
    CASE
        WHEN revenue_anomaly != 'NORMAL' AND anomaly_streak >= 3 THEN TRUE
        ELSE FALSE
    END AS requires_investigation
FROM enriched_anomalies
WHERE revenue_anomaly != 'NORMAL'
    OR prev_anomaly != 'NORMAL'
    OR next_anomaly != 'NORMAL'
ORDER BY sale_date DESC, product_id"""

    sql = generator.generate_cte_model(
        ctes=ctes,
        final_select=final_select,
        materialization="table",
        tags=["anomaly_detection", "analytics"]
    )

    print(sql)
    return sql


async def validate_generated_sql():
    """Validate and optimize generated SQL."""
    print("\n=== SQL Validation and Optimization ===\n")

    # Generate some SQL
    generator = SnowflakeSQLTemplates()
    sql = generator.generate_staging_model(
        source_name="test",
        table_name="test_table",
        columns=[
            ColumnTransformation(
                source_column="id",
                target_column="id",
                data_type="NUMBER"
            )
        ]
    )

    # Validate it
    validator = SnowflakeSQLValidator(level=ValidationLevel.BEST_PRACTICES)
    issues = validator.validate_sql(sql)

    print("Validation Results:")
    for issue in issues:
        print(f"  [{issue.severity.value}] {issue.message}")
        if issue.suggestion:
            print(f"    Suggestion: {issue.suggestion}")

    # Get optimization suggestions
    _, optimizations = validator.optimize_sql(sql)
    if optimizations:
        print("\nOptimization Suggestions:")
        for opt in optimizations:
            print(f"  - {opt}")

    # Format SQL
    formatted = validator.format_sql(sql)
    print("\nFormatted SQL Preview (first 500 chars):")
    print(formatted[:500] + "..." if len(formatted) > 500 else formatted)


async def demonstrate_dialect_conversion():
    """Show SQL dialect conversion capabilities."""
    print("\n=== SQL Dialect Conversion ===\n")

    # PostgreSQL to Snowflake
    postgres_sql = """
    SELECT
        id SERIAL PRIMARY KEY,
        name VARCHAR(100),
        created_at TIMESTAMP DEFAULT NOW(),
        tags TEXT[]
    FROM users
    WHERE email ILIKE '%@example.com'
        AND id = ANY(ARRAY[1, 2, 3])
    """

    snowflake_sql = SQLDialectConverter.postgres_to_snowflake(postgres_sql)
    print("PostgreSQL to Snowflake:")
    print(snowflake_sql)

    # MySQL to Snowflake
    mysql_sql = """
    SELECT `user_id`, `order_date`, COUNT(*)
    FROM `orders`
    WHERE `status` = 'completed'
    GROUP BY `user_id`, `order_date`
    LIMIT 10, 20
    """

    snowflake_sql = SQLDialectConverter.mysql_to_snowflake(mysql_sql)
    print("\nMySQL to Snowflake:")
    print(snowflake_sql)


async def main():
    """Run all demonstrations."""
    print("=" * 60)
    print("ADVANCED SNOWFLAKE SQL GENERATION EXAMPLES")
    print("=" * 60)

    # Run demonstrations
    await demonstrate_staging_with_transformations()
    await demonstrate_json_processing()
    await demonstrate_window_analytics()
    await demonstrate_recursive_hierarchy()
    await demonstrate_advanced_aggregation()
    await demonstrate_ai_analytics()
    await demonstrate_complex_cte_model()
    await validate_generated_sql()
    await demonstrate_dialect_conversion()

    print("\n" + "=" * 60)
    print("All demonstrations completed successfully!")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
