"""
Structured logging with TruLens integration for Snowflake evaluation.
"""
import sys
import json
import logging
import traceback
from datetime import datetime
from typing import Optional, Dict, Any, Union
from contextvars import ContextVar
import uuid

# Context variables for correlation
correlation_id_var: ContextVar[Optional[str]] = ContextVar('correlation_id', default=None)
session_id_var: ContextVar[Optional[str]] = ContextVar('session_id', default=None)
tool_name_var: ContextVar[Optional[str]] = ContextVar('tool_name', default=None)


class StructuredFormatter(logging.Formatter):
    """JSON formatter for structured logging."""

    def format(self, record: logging.LogRecord) -> str:
        """Format log record as JSON."""
        log_obj = {
            'timestamp': datetime.utcnow().isoformat(),
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
            'correlation_id': correlation_id_var.get(),
            'session_id': session_id_var.get(),
            'tool_name': tool_name_var.get(),
        }

        # Add extra fields
        if hasattr(record, 'extra_fields'):
            log_obj.update(record.extra_fields)

        # Add exception info if present
        if record.exc_info:
            log_obj['exception'] = {
                'type': record.exc_info[0].__name__,
                'message': str(record.exc_info[1]),
                'traceback': traceback.format_exception(*record.exc_info)
            }

        return json.dumps(log_obj)


class MCPLogger(logging.Logger):
    """Enhanced logger with structured logging support."""

    def _log_with_context(self, level: int, msg: str, extra_fields: Optional[Dict[str, Any]] = None, *args, **kwargs):
        """Log with additional context fields."""
        extra = kwargs.get('extra', {})
        extra['extra_fields'] = extra_fields or {}
        kwargs['extra'] = extra
        super()._log(level, msg, args, **kwargs)

    def debug_query(self, query: str, params: Optional[Any] = None, execution_time_ms: Optional[int] = None):
        """Log SQL query execution."""
        self._log_with_context(
            logging.DEBUG,
            "SQL query executed",
            {
                'query': query[:1000],  # Truncate long queries
                'params': str(params)[:500] if params else None,
                'execution_time_ms': execution_time_ms
            }
        )

    def info_tool(self, tool_name: str, status: str, duration_ms: Optional[int] = None, **kwargs):
        """Log tool execution info."""
        self._log_with_context(
            logging.INFO,
            f"Tool {tool_name} {status}",
            {
                'tool_name': tool_name,
                'status': status,
                'duration_ms': duration_ms,
                **kwargs
            }
        )

    def warning_retry(self, attempt: int, max_attempts: int, error: str, retry_after: float):
        """Log retry attempt."""
        self._log_with_context(
            logging.WARNING,
            f"Retry attempt {attempt}/{max_attempts}",
            {
                'attempt': attempt,
                'max_attempts': max_attempts,
                'error': error,
                'retry_after_seconds': retry_after
            }
        )

    def error_with_context(self, message: str, error: Exception, **kwargs):
        """Log error with full context."""
        self._log_with_context(
            logging.ERROR,
            message,
            {
                'error_type': type(error).__name__,
                'error_message': str(error),
                **kwargs
            },
            exc_info=True
        )


class TruLensLogger:
    """Logger that integrates with TruLens for Snowflake evaluation."""

    def __init__(self, metadata_store: Optional[Any] = None):
        self.metadata_store = metadata_store
        self.evaluations = []

    def log_evaluation(self, tool_name: str, execution_id: str,
                       input_data: Dict[str, Any], output_data: Dict[str, Any],
                       latency_ms: int, success: bool):
        """Log execution for TruLens evaluation."""
        evaluation = {
            'tool_name': tool_name,
            'execution_id': execution_id,
            'input': input_data,
            'output': output_data,
            'latency_ms': latency_ms,
            'success': success,
            'timestamp': datetime.utcnow().isoformat()
        }

        self.evaluations.append(evaluation)

        # Calculate basic quality metrics
        quality_score = self._calculate_quality_score(output_data, latency_ms, success)

        # Store in metadata if available
        if self.metadata_store:
            try:
                self.metadata_store.log_trulens_evaluation(
                    tool_name=tool_name,
                    execution_id=execution_id,
                    evaluation_type='quality',
                    score=quality_score,
                    feedback={
                        'latency_ms': latency_ms,
                        'success': success,
                        'output_size': len(json.dumps(output_data))
                    }
                )
            except Exception as e:
                logger.warning(f"Failed to store TruLens evaluation: {e}")

    def _calculate_quality_score(self, output_data: Dict[str, Any],
                                 latency_ms: int, success: bool) -> float:
        """Calculate quality score for execution."""
        if not success:
            return 0.0

        score = 1.0

        # Penalize for high latency
        if latency_ms > 10000:  # > 10 seconds
            score *= 0.8
        elif latency_ms > 5000:  # > 5 seconds
            score *= 0.9

        # Check output completeness
        if output_data:
            if 'error' in output_data:
                score *= 0.5
            elif 'warning' in output_data:
                score *= 0.9

        return round(score, 2)

    def get_evaluation_summary(self) -> Dict[str, Any]:
        """Get summary of evaluations."""
        if not self.evaluations:
            return {}

        total = len(self.evaluations)
        successful = sum(1 for e in self.evaluations if e['success'])
        avg_latency = sum(e['latency_ms'] for e in self.evaluations) / total

        return {
            'total_executions': total,
            'successful_executions': successful,
            'success_rate': successful / total,
            'average_latency_ms': avg_latency,
            'evaluations': self.evaluations[-10:]  # Last 10 evaluations
        }


# Configure logging
def setup_logging(level: Union[str, int] = logging.INFO,
                  format_json: bool = True) -> logging.Logger:
    """Setup structured logging."""
    logging.setLoggerClass(MCPLogger)

    # Create logger
    logger = logging.getLogger('mcp_dbt_snowflake')
    logger.setLevel(level)

    # Remove existing handlers
    logger.handlers = []

    # Create handler
    handler = logging.StreamHandler(sys.stderr)

    # Set formatter
    if format_json:
        handler.setFormatter(StructuredFormatter())
    else:
        handler.setFormatter(
            logging.Formatter(
                '[%(asctime)s] %(levelname)s [%(name)s] %(message)s'
            )
        )

    logger.addHandler(handler)

    return logger


# Module-level logger
logger = setup_logging()


def get_logger(name: str) -> MCPLogger:
    """Get logger instance."""
    return logging.getLogger(f'mcp_dbt_snowflake.{name}')


def set_correlation_id(correlation_id: Optional[str] = None) -> str:
    """Set correlation ID for current context."""
    if correlation_id is None:
        correlation_id = str(uuid.uuid4())
    correlation_id_var.set(correlation_id)
    return correlation_id


def set_session_id(session_id: Optional[str] = None) -> str:
    """Set session ID for current context."""
    if session_id is None:
        session_id = str(uuid.uuid4())
    session_id_var.set(session_id)
    return session_id


def set_tool_context(tool_name: str):
    """Set current tool context."""
    tool_name_var.set(tool_name)


class LogContext:
    """Context manager for setting log context."""

    def __init__(self, tool_name: Optional[str] = None,
                 correlation_id: Optional[str] = None,
                 session_id: Optional[str] = None):
        self.tool_name = tool_name
        self.correlation_id = correlation_id
        self.session_id = session_id
        self.tokens = []

    def __enter__(self):
        if self.tool_name:
            self.tokens.append(tool_name_var.set(self.tool_name))
        if self.correlation_id:
            self.tokens.append(correlation_id_var.set(self.correlation_id))
        if self.session_id:
            self.tokens.append(session_id_var.set(self.session_id))
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        for token in self.tokens:
            token.var.reset(token)
