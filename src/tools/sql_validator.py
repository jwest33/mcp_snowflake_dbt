"""
Snowflake SQL validation and optimization module.

Provides SQL validation, dialect checking, and optimization suggestions
for Snowflake-specific SQL queries.
"""

import re
import logging
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)


class ValidationLevel(Enum):
    """SQL validation strictness levels."""
    SYNTAX = "syntax"          # Basic syntax validation
    COMPATIBILITY = "compatibility"  # Snowflake dialect compatibility
    PERFORMANCE = "performance"  # Performance optimization checks
    BEST_PRACTICES = "best_practices"  # All checks including style


class ValidationSeverity(Enum):
    """Severity levels for validation issues."""
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"
    SUGGESTION = "suggestion"


@dataclass
class ValidationIssue:
    """Represents a SQL validation issue."""
    severity: ValidationSeverity
    line: Optional[int]
    column: Optional[int]
    message: str
    suggestion: Optional[str]
    rule: str


class SnowflakeSQLValidator:
    """Validates and optimizes SQL for Snowflake dialect."""

    def __init__(self, level: ValidationLevel = ValidationLevel.BEST_PRACTICES):
        self.level = level
        self.snowflake_functions = self._load_snowflake_functions()
        self.reserved_words = self._load_reserved_words()

    def _load_snowflake_functions(self) -> set:
        """Load set of valid Snowflake functions (2025)."""
        return {
            # Standard SQL functions
            'AVG', 'COUNT', 'MAX', 'MIN', 'SUM', 'STDDEV', 'VARIANCE',
            'COALESCE', 'NULLIF', 'NVL', 'NVL2', 'DECODE', 'IFF',

            # String functions
            'CONCAT', 'LENGTH', 'LOWER', 'UPPER', 'TRIM', 'LTRIM', 'RTRIM',
            'SUBSTRING', 'SUBSTR', 'REPLACE', 'REGEXP_REPLACE', 'SPLIT',
            'LISTAGG', 'STRING_AGG', 'INITCAP', 'REVERSE',

            # Date/Time functions
            'CURRENT_DATE', 'CURRENT_TIME', 'CURRENT_TIMESTAMP', 'SYSDATE',
            'DATE_TRUNC', 'DATE_PART', 'EXTRACT', 'DATEADD', 'DATEDIFF',
            'TO_DATE', 'TO_TIME', 'TO_TIMESTAMP', 'CONVERT_TIMEZONE',

            # Window functions
            'ROW_NUMBER', 'RANK', 'DENSE_RANK', 'PERCENT_RANK', 'NTILE',
            'LAG', 'LEAD', 'FIRST_VALUE', 'LAST_VALUE', 'NTH_VALUE',
            'CUME_DIST', 'RATIO_TO_REPORT',

            # Semi-structured functions
            'PARSE_JSON', 'PARSE_XML', 'CHECK_JSON', 'CHECK_XML',
            'FLATTEN', 'GET', 'GET_PATH', 'OBJECT_CONSTRUCT', 'OBJECT_INSERT',
            'ARRAY_AGG', 'ARRAY_APPEND', 'ARRAY_COMPACT', 'ARRAY_CONSTRUCT',
            'ARRAY_CONTAINS', 'ARRAY_SIZE', 'ARRAY_SLICE',

            # Hash functions
            'HASH', 'MD5', 'SHA1', 'SHA2', 'MD5_BINARY', 'SHA1_BINARY',

            # System functions
            'SYSTEM$CLUSTERING_INFORMATION', 'SYSTEM$CLUSTERING_DEPTH',
            'SYSTEM$TYPEOF', 'SYSTEM$EXPLAIN_PLAN_JSON',

            # AI/ML functions (2025)
            'AI_FILTER', 'AI_AGG', 'AI_CLASSIFY', 'AI_SIMILARITY',
            'AI_EXTRACT', 'AI_GENERATE', 'AI_SUMMARIZE',
            'VECTOR_DISTANCE', 'VECTOR_SIMILARITY', 'TO_VECTOR',

            # Geography functions
            'ST_GEOGRAPHYFROMTEXT', 'ST_DISTANCE', 'ST_CONTAINS',
            'ST_WITHIN', 'ST_INTERSECTS', 'ST_BUFFER',

            # Encryption functions
            'ENCRYPT', 'DECRYPT', 'ENCRYPT_RAW', 'DECRYPT_RAW',

            # Context functions (2025)
            'SYS_CONTEXT', 'CURRENT_ACCOUNT', 'CURRENT_DATABASE',
            'CURRENT_SCHEMA', 'CURRENT_WAREHOUSE', 'CURRENT_ROLE'
        }

    def _load_reserved_words(self) -> set:
        """Load Snowflake reserved words."""
        return {
            'SELECT', 'FROM', 'WHERE', 'GROUP', 'BY', 'ORDER', 'HAVING',
            'JOIN', 'LEFT', 'RIGHT', 'FULL', 'INNER', 'OUTER', 'CROSS',
            'ON', 'USING', 'UNION', 'INTERSECT', 'EXCEPT', 'MINUS',
            'INSERT', 'UPDATE', 'DELETE', 'MERGE', 'TRUNCATE',
            'CREATE', 'ALTER', 'DROP', 'RENAME', 'COMMENT',
            'GRANT', 'REVOKE', 'WITH', 'AS', 'CASE', 'WHEN', 'THEN',
            'ELSE', 'END', 'AND', 'OR', 'NOT', 'IN', 'EXISTS',
            'BETWEEN', 'LIKE', 'ILIKE', 'RLIKE', 'REGEXP',
            'IS', 'NULL', 'TRUE', 'FALSE', 'DISTINCT', 'ALL',
            'RECURSIVE', 'MATERIALIZED', 'LATERAL', 'PIVOT', 'UNPIVOT',
            'SAMPLE', 'TABLESAMPLE', 'CLUSTER', 'DISTRIBUTE',
            'QUALIFY', 'WINDOW', 'OVER', 'PARTITION', 'ROWS', 'RANGE',
            'CURRENT', 'UNBOUNDED', 'PRECEDING', 'FOLLOWING'
        }

    def validate_sql(self, sql: str) -> List[ValidationIssue]:
        """Validate SQL against Snowflake dialect and best practices."""
        issues = []

        # Remove comments for analysis
        sql_cleaned = self._remove_comments(sql)

        # Level 1: Syntax validation
        if self.level.value >= ValidationLevel.SYNTAX.value:
            issues.extend(self._validate_syntax(sql_cleaned))

        # Level 2: Snowflake compatibility
        if self.level.value >= ValidationLevel.COMPATIBILITY.value:
            issues.extend(self._validate_compatibility(sql_cleaned))

        # Level 3: Performance checks
        if self.level.value >= ValidationLevel.PERFORMANCE.value:
            issues.extend(self._validate_performance(sql_cleaned))

        # Level 4: Best practices
        if self.level.value >= ValidationLevel.BEST_PRACTICES.value:
            issues.extend(self._validate_best_practices(sql_cleaned))

        return issues

    def _remove_comments(self, sql: str) -> str:
        """Remove SQL comments while preserving string literals."""
        # Remove single-line comments
        sql = re.sub(r'--[^\n]*', '', sql)
        # Remove multi-line comments
        sql = re.sub(r'/\*.*?\*/', '', sql, flags=re.DOTALL)
        return sql

    def _validate_syntax(self, sql: str) -> List[ValidationIssue]:
        """Basic syntax validation."""
        issues = []

        # Check for unmatched parentheses
        open_parens = sql.count('(')
        close_parens = sql.count(')')
        if open_parens != close_parens:
            issues.append(ValidationIssue(
                severity=ValidationSeverity.ERROR,
                line=None,
                column=None,
                message=f"Unmatched parentheses: {open_parens} opening, {close_parens} closing",
                suggestion="Ensure all parentheses are properly matched",
                rule="syntax.parentheses"
            ))

        # Check for unmatched quotes
        single_quotes = sql.count("'")
        if single_quotes % 2 != 0:
            issues.append(ValidationIssue(
                severity=ValidationSeverity.ERROR,
                line=None,
                column=None,
                message="Unmatched single quotes",
                suggestion="Ensure all string literals are properly quoted",
                rule="syntax.quotes"
            ))

        # Check for semicolon usage
        if ';' in sql and not sql.strip().endswith(';'):
            issues.append(ValidationIssue(
                severity=ValidationSeverity.WARNING,
                line=None,
                column=None,
                message="Semicolon found in middle of query",
                suggestion="Use semicolons only at the end of statements",
                rule="syntax.semicolon"
            ))

        return issues

    def _validate_compatibility(self, sql: str) -> List[ValidationIssue]:
        """Validate Snowflake dialect compatibility."""
        issues = []

        # Check for non-Snowflake syntax
        if re.search(r'\bLIMIT\s+\d+\s+OFFSET\s+\d+', sql, re.IGNORECASE):
            issues.append(ValidationIssue(
                severity=ValidationSeverity.WARNING,
                line=None,
                column=None,
                message="LIMIT...OFFSET syntax detected",
                suggestion="Use LIMIT...OFFSET or OFFSET...FETCH for better compatibility",
                rule="compatibility.offset"
            ))

        # Check for AUTOINCREMENT vs IDENTITY
        if re.search(r'\bAUTOINCREMENT\b', sql, re.IGNORECASE):
            issues.append(ValidationIssue(
                severity=ValidationSeverity.ERROR,
                line=None,
                column=None,
                message="AUTOINCREMENT is not valid in Snowflake",
                suggestion="Use IDENTITY or AUTOINCREMENT (as single word)",
                rule="compatibility.autoincrement"
            ))

        # Check for backticks (MySQL style)
        if '`' in sql:
            issues.append(ValidationIssue(
                severity=ValidationSeverity.ERROR,
                line=None,
                column=None,
                message="Backticks are not valid in Snowflake",
                suggestion="Use double quotes for identifiers that need escaping",
                rule="compatibility.backticks"
            ))

        # Check for :: casting vs CAST
        if '::' in sql:
            issues.append(ValidationIssue(
                severity=ValidationSeverity.INFO,
                line=None,
                column=None,
                message="PostgreSQL-style casting detected",
                suggestion="Both :: and CAST() are valid in Snowflake",
                rule="compatibility.casting"
            ))

        # Validate function usage
        functions_used = re.findall(r'\b(\w+)\s*\(', sql.upper())
        for func in functions_used:
            if func not in self.snowflake_functions and func not in self.reserved_words:
                # Check if it might be a UDF or aggregate
                if not func.startswith('UDF_') and not func.endswith('_AGG'):
                    issues.append(ValidationIssue(
                        severity=ValidationSeverity.WARNING,
                        line=None,
                        column=None,
                        message=f"Unknown function: {func}",
                        suggestion="Verify this is a valid Snowflake function or UDF",
                        rule="compatibility.function"
                    ))

        return issues

    def _validate_performance(self, sql: str) -> List[ValidationIssue]:
        """Validate performance-related patterns."""
        issues = []

        # Check for SELECT *
        if re.search(r'SELECT\s+\*', sql, re.IGNORECASE):
            issues.append(ValidationIssue(
                severity=ValidationSeverity.WARNING,
                line=None,
                column=None,
                message="SELECT * detected",
                suggestion="Specify explicit columns for better performance and clarity",
                rule="performance.select_star"
            ))

        # Check for missing WHERE clause in DELETE/UPDATE
        if re.search(r'\b(DELETE|UPDATE)\s+', sql, re.IGNORECASE):
            if not re.search(r'\bWHERE\b', sql, re.IGNORECASE):
                issues.append(ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    line=None,
                    column=None,
                    message="DELETE/UPDATE without WHERE clause",
                    suggestion="Add WHERE clause to avoid updating all rows",
                    rule="performance.missing_where"
                ))

        # Check for DISTINCT usage
        distinct_count = len(re.findall(r'\bDISTINCT\b', sql, re.IGNORECASE))
        if distinct_count > 2:
            issues.append(ValidationIssue(
                severity=ValidationSeverity.WARNING,
                line=None,
                column=None,
                message=f"Multiple DISTINCT operations ({distinct_count}) detected",
                suggestion="Consider using window functions or GROUP BY for better performance",
                rule="performance.multiple_distinct"
            ))

        # Check for NOT IN with subquery
        if re.search(r'NOT\s+IN\s*\(\s*SELECT', sql, re.IGNORECASE):
            issues.append(ValidationIssue(
                severity=ValidationSeverity.WARNING,
                line=None,
                column=None,
                message="NOT IN with subquery detected",
                suggestion="Consider using NOT EXISTS or LEFT JOIN for better null handling",
                rule="performance.not_in_subquery"
            ))

        # Check for large IN lists
        in_lists = re.findall(r'IN\s*\([^)]+\)', sql, re.IGNORECASE)
        for in_list in in_lists:
            item_count = in_list.count(',') + 1
            if item_count > 100:
                issues.append(ValidationIssue(
                    severity=ValidationSeverity.WARNING,
                    line=None,
                    column=None,
                    message=f"Large IN list with {item_count} items",
                    suggestion="Consider using a temporary table or VALUES clause",
                    rule="performance.large_in_list"
                ))

        # Check for missing CLUSTER BY in CREATE TABLE
        if re.search(r'CREATE\s+TABLE', sql, re.IGNORECASE):
            if not re.search(r'CLUSTER\s+BY', sql, re.IGNORECASE):
                issues.append(ValidationIssue(
                    severity=ValidationSeverity.INFO,
                    line=None,
                    column=None,
                    message="Table created without CLUSTER BY",
                    suggestion="Consider adding CLUSTER BY for frequently filtered columns",
                    rule="performance.clustering"
                ))

        return issues

    def _validate_best_practices(self, sql: str) -> List[ValidationIssue]:
        """Validate against Snowflake best practices."""
        issues = []

        # Check for proper case usage
        if sql.isupper():
            issues.append(ValidationIssue(
                severity=ValidationSeverity.SUGGESTION,
                line=None,
                column=None,
                message="SQL is entirely uppercase",
                suggestion="Consider using consistent case for better readability",
                rule="style.all_caps"
            ))

        # Check for table aliases
        join_count = len(re.findall(r'\bJOIN\b', sql, re.IGNORECASE))
        alias_count = len(re.findall(r'\b\w+\s+AS\s+\w+\b', sql, re.IGNORECASE))
        if join_count > 0 and alias_count < join_count:
            issues.append(ValidationIssue(
                severity=ValidationSeverity.INFO,
                line=None,
                column=None,
                message="Joins without consistent aliasing detected",
                suggestion="Use consistent table aliases for clarity",
                rule="style.aliases"
            ))

        # Check for VARIANT column access without null checking
        if re.search(r'\w+:\w+', sql):  # Detects JSON dot notation
            if not re.search(r'IS_NULL_VALUE|TRY_', sql, re.IGNORECASE):
                issues.append(ValidationIssue(
                    severity=ValidationSeverity.WARNING,
                    line=None,
                    column=None,
                    message="VARIANT access without null safety",
                    suggestion="Consider using TRY_PARSE_JSON or IS_NULL_VALUE",
                    rule="best_practice.variant_safety"
                ))

        # Check for time zone handling
        if re.search(r'CURRENT_TIMESTAMP|SYSDATE', sql, re.IGNORECASE):
            if not re.search(r'CONVERT_TIMEZONE', sql, re.IGNORECASE):
                issues.append(ValidationIssue(
                    severity=ValidationSeverity.INFO,
                    line=None,
                    column=None,
                    message="Timestamp used without explicit timezone conversion",
                    suggestion="Consider using CONVERT_TIMEZONE for consistency",
                    rule="best_practice.timezone"
                ))

        # Check for proper NULL handling
        if '= NULL' in sql or '!= NULL' in sql or '<> NULL' in sql:
            issues.append(ValidationIssue(
                severity=ValidationSeverity.ERROR,
                line=None,
                column=None,
                message="Incorrect NULL comparison",
                suggestion="Use IS NULL or IS NOT NULL for NULL comparisons",
                rule="best_practice.null_comparison"
            ))

        # Check for QUALIFY usage (Snowflake-specific best practice)
        if re.search(r'ROW_NUMBER\(\)|RANK\(\)', sql, re.IGNORECASE):
            if not re.search(r'\bQUALIFY\b', sql, re.IGNORECASE):
                issues.append(ValidationIssue(
                    severity=ValidationSeverity.INFO,
                    line=None,
                    column=None,
                    message="Window function without QUALIFY clause",
                    suggestion="Consider using QUALIFY for cleaner window function filtering",
                    rule="best_practice.qualify"
                ))

        return issues

    def optimize_sql(self, sql: str) -> Tuple[str, List[str]]:
        """Suggest optimizations for SQL query."""
        optimizations = []
        optimized_sql = sql

        # Suggest CTE usage for repeated subqueries
        subquery_pattern = r'\(SELECT[^)]+\)'
        subqueries = re.findall(subquery_pattern, sql, re.IGNORECASE)
        if len(subqueries) > 2:
            optimizations.append(
                "Consider using CTEs for repeated subqueries to improve readability and potentially performance"
            )

        # Suggest clustering keys based on WHERE clause
        where_match = re.search(r'WHERE\s+(\w+)', sql, re.IGNORECASE)
        if where_match:
            optimizations.append(
                f"Consider clustering on '{where_match.group(1)}' if this is a frequently filtered column"
            )

        # Suggest search optimization for VARIANT columns
        if ':' in sql or 'PARSE_JSON' in sql.upper():
            optimizations.append(
                "Consider enabling SEARCH OPTIMIZATION for tables with semi-structured data"
            )

        # Suggest result caching for complex queries
        cte_count = sql.upper().count('WITH')
        join_count = sql.upper().count('JOIN')
        if cte_count > 3 or join_count > 5:
            optimizations.append(
                "Complex query detected - ensure result caching is enabled for better performance"
            )

        # Suggest using COPY for bulk inserts
        if re.search(r'INSERT\s+INTO.*VALUES.*\),\s*\(', sql, re.IGNORECASE):
            optimizations.append(
                "Multiple INSERT VALUES detected - consider using COPY command for bulk loading"
            )

        return optimized_sql, optimizations

    def format_sql(self, sql: str) -> str:
        """Basic SQL formatting for readability."""
        # Add newlines before major clauses
        formatted = sql
        clauses = ['SELECT', 'FROM', 'WHERE', 'GROUP BY', 'HAVING', 'ORDER BY', 'LIMIT']

        for clause in clauses:
            pattern = f'\\b{clause}\\b'
            formatted = re.sub(pattern, f'\n{clause}', formatted, flags=re.IGNORECASE)

        # Add newlines for CTEs
        formatted = re.sub(r'\bWITH\b', '\nWITH', formatted, flags=re.IGNORECASE)
        formatted = re.sub(r',\s*(\w+)\s+AS\s*\(', r',\n\1 AS (', formatted)

        # Indent subqueries
        formatted = re.sub(r'\(SELECT', '(\n    SELECT', formatted, flags=re.IGNORECASE)

        # Clean up extra whitespace
        formatted = re.sub(r'\n\s*\n', '\n', formatted)
        formatted = formatted.strip()

        return formatted


class SQLDialectConverter:
    """Convert SQL between different dialects to Snowflake."""

    @staticmethod
    def postgres_to_snowflake(sql: str) -> str:
        """Convert PostgreSQL SQL to Snowflake dialect."""
        converted = sql

        # Convert SERIAL to IDENTITY
        converted = re.sub(r'\bSERIAL\b', 'NUMBER IDENTITY', converted, flags=re.IGNORECASE)

        # Convert NOW() to CURRENT_TIMESTAMP()
        converted = re.sub(r'\bNOW\(\)', 'CURRENT_TIMESTAMP()', converted, flags=re.IGNORECASE)

        # Convert ILIKE to case-insensitive LIKE (Snowflake supports ILIKE)
        # No change needed - Snowflake supports ILIKE

        # Convert array operations
        converted = re.sub(r'ANY\s*\(ARRAY', 'IN (', converted, flags=re.IGNORECASE)

        # Convert string concatenation
        converted = re.sub(r'\|\|', 'CONCAT', converted)

        return converted

    @staticmethod
    def mysql_to_snowflake(sql: str) -> str:
        """Convert MySQL SQL to Snowflake dialect."""
        converted = sql

        # Convert backticks to double quotes
        converted = converted.replace('`', '"')

        # Convert AUTO_INCREMENT to IDENTITY
        converted = re.sub(r'\bAUTO_INCREMENT\b', 'IDENTITY', converted, flags=re.IGNORECASE)

        # Convert LIMIT syntax
        # MySQL: LIMIT offset, count -> Snowflake: LIMIT count OFFSET offset
        limit_pattern = r'LIMIT\s+(\d+)\s*,\s*(\d+)'
        converted = re.sub(limit_pattern, r'LIMIT \2 OFFSET \1', converted, flags=re.IGNORECASE)

        # Convert date functions
        converted = re.sub(r'\bCURDATE\(\)', 'CURRENT_DATE()', converted, flags=re.IGNORECASE)
        converted = re.sub(r'\bCURTIME\(\)', 'CURRENT_TIME()', converted, flags=re.IGNORECASE)

        return converted

    @staticmethod
    def tsql_to_snowflake(sql: str) -> str:
        """Convert T-SQL (SQL Server) to Snowflake dialect."""
        converted = sql

        # Convert square brackets to double quotes
        converted = re.sub(r'\[([^\]]+)\]', r'"\1"', converted)

        # Convert TOP to LIMIT
        top_pattern = r'SELECT\s+TOP\s+(\d+)'
        def top_to_limit(match):
            return f'SELECT ... LIMIT {match.group(1)}'
        converted = re.sub(top_pattern, top_to_limit, converted, flags=re.IGNORECASE)

        # Convert GETDATE() to CURRENT_TIMESTAMP()
        converted = re.sub(r'\bGETDATE\(\)', 'CURRENT_TIMESTAMP()', converted, flags=re.IGNORECASE)

        # Convert IDENTITY to Snowflake IDENTITY
        converted = re.sub(r'IDENTITY\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)',
                          r'IDENTITY(\1, \2)', converted, flags=re.IGNORECASE)

        return converted
