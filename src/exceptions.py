"""
Custom exception classes for MCP dbt-Snowflake server.
"""
from typing import Optional, Any, Dict


class MCPError(Exception):
    """Base exception for MCP server errors."""

    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class AuthenticationError(MCPError):
    """Raised when authentication fails."""
    pass


class ConnectionError(MCPError):
    """Raised when connection to Snowflake fails."""
    pass


class WarehouseError(MCPError):
    """Raised for warehouse-related errors."""
    pass


class QueryError(MCPError):
    """Raised when a query fails."""

    def __init__(self, message: str, sql: Optional[str] = None,
                 error_code: Optional[str] = None, details: Optional[Dict[str, Any]] = None):
        super().__init__(message, details)
        self.sql = sql
        self.error_code = error_code


class ValidationError(MCPError):
    """Raised when input validation fails."""
    pass


class ResourceLimitError(MCPError):
    """Raised when resource limits are exceeded."""
    pass


class RetryableError(MCPError):
    """Base class for errors that can be retried."""

    def __init__(self, message: str, retry_after: Optional[int] = None,
                 details: Optional[Dict[str, Any]] = None):
        super().__init__(message, details)
        self.retry_after = retry_after


class TransientError(RetryableError):
    """Raised for transient errors that should be retried."""
    pass


class RateLimitError(RetryableError):
    """Raised when rate limits are hit."""
    pass
