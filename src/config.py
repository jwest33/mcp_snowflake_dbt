"""
Configuration management with Pydantic validation.
"""
from __future__ import annotations
import os
import json
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple
from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic.types import SecretStr


class RetryConfig(BaseModel):
    """Retry policy configuration."""
    max_retries: int = Field(3, ge=0, le=10)
    base_delay: float = Field(1.0, ge=0.1, le=10.0)
    max_delay: float = Field(30.0, ge=1.0, le=300.0)
    jitter: bool = True


class CircuitBreakerConfig(BaseModel):
    """Circuit breaker configuration."""
    failure_threshold: int = Field(5, ge=1, le=20)
    recovery_timeout: float = Field(60.0, ge=10.0, le=600.0)
    enabled: bool = True


class ConnectionPoolConfig(BaseModel):
    """Connection pool configuration."""
    min_size: int = Field(1, ge=1, le=10)
    max_size: int = Field(3, ge=1, le=20)
    connection_timeout: float = Field(30.0, ge=5.0, le=120.0)
    keep_alive_interval: int = Field(900, ge=60, le=3600)  # seconds

    @model_validator(mode='after')
    def validate_pool_sizes(self):
        if self.min_size > self.max_size:
            raise ValueError('min_size must be <= max_size')
        return self


class SnowflakeConfig(BaseModel):
    """Snowflake connection configuration."""
    account: str = Field(..., min_length=1)
    user: str = Field(..., min_length=1)
    authenticator: str = Field('oauth', pattern='^(oauth|snowflake|snowflake_jwt|EXTERNALBROWSER)$')
    oauth_token: Optional[SecretStr] = None
    private_key_path: Optional[Path] = None
    private_key_passphrase: Optional[SecretStr] = None
    password: Optional[SecretStr] = None  # Fallback for backwards compatibility
    role: Optional[str] = None
    warehouse: Optional[str] = None
    database: Optional[str] = None
    schema: Optional[str] = None
    query_timeout: int = Field(600, ge=10, le=3600)  # seconds
    network_timeout: int = Field(30, ge=5, le=120)  # seconds

    @model_validator(mode='after')
    def validate_auth(self):
        if self.authenticator == 'oauth' and not self.oauth_token:
            raise ValueError('oauth_token required for OAuth authentication')
        if self.authenticator == 'snowflake_jwt' and not self.private_key_path:
            raise ValueError('private_key_path required for JWT authentication')
        if self.authenticator == 'snowflake' and not self.password:
            raise ValueError('password required for password authentication')
        return self

    model_config = {
        'json_encoders': {
            SecretStr: lambda v: v.get_secret_value() if v else None,
            Path: str
        }
    }


class MetadataConfig(BaseModel):
    """Metadata storage configuration."""
    database_name: str = Field('MCP_DBT_SNOWFLAKE', pattern='^[A-Z][A-Z0-9_]*$')
    schema_name: str = Field('METADATA', pattern='^[A-Z][A-Z0-9_]*$')
    enable_caching: bool = True
    cache_ttl_hours: int = Field(24, ge=1, le=168)  # 1 hour to 1 week
    enable_query_logging: bool = True
    enable_trulens: bool = True
    cleanup_interval_hours: int = Field(24, ge=1, le=168)


class LoggingConfig(BaseModel):
    """Logging configuration."""
    level: str = Field('INFO', pattern='^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$')
    format_json: bool = True
    enable_query_logging: bool = False  # Log SQL queries at DEBUG level
    log_to_file: bool = False
    log_file_path: Optional[Path] = None
    max_log_size_mb: int = Field(100, ge=10, le=1000)
    backup_count: int = Field(5, ge=1, le=20)


class SamplingConfig(BaseModel):
    """Sampling configuration for large tables."""
    default_ratio: float = Field(0.2, ge=0.01, le=1.0)
    billion_row_ratio: float = Field(0.01, ge=0.001, le=0.1)
    max_sample_rows: int = Field(10000, ge=100, le=1000000)
    use_system_sampling: bool = True  # Use SYSTEM sampling vs BERNOULLI


class FeatureFlags(BaseModel):
    """Feature flags for experimental features."""
    enable_join_map: bool = True
    enable_key_inference: bool = True
    enable_smart_profiling: bool = True
    enable_parallel_processing: bool = True
    enable_query_optimization: bool = True
    enable_metadata_persistence: bool = True


class AppConfig(BaseModel):
    """Main application configuration."""
    snowflake: SnowflakeConfig
    retry: RetryConfig = Field(default_factory=RetryConfig)
    circuit_breaker: CircuitBreakerConfig = Field(default_factory=CircuitBreakerConfig)
    connection_pool: ConnectionPoolConfig = Field(default_factory=ConnectionPoolConfig)
    metadata: MetadataConfig = Field(default_factory=MetadataConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    sampling: SamplingConfig = Field(default_factory=SamplingConfig)
    features: FeatureFlags = Field(default_factory=FeatureFlags)

    # Runtime settings
    session_id: Optional[str] = None
    correlation_id_prefix: str = 'mcp'
    max_concurrent_operations: int = Field(5, ge=1, le=20)
    operation_timeout: int = Field(3600, ge=60, le=7200)  # seconds

    @classmethod
    def from_env(cls) -> AppConfig:
        """Create config from environment variables."""
        # Build Snowflake config
        snowflake_config = {
            'account': os.environ.get('SNOWFLAKE_ACCOUNT', ''),
            'user': os.environ.get('SNOWFLAKE_USER', ''),
            'authenticator': os.environ.get('SNOWFLAKE_AUTHENTICATOR', 'oauth'),
            'role': os.environ.get('SNOWFLAKE_ROLE'),
            'warehouse': os.environ.get('SNOWFLAKE_WAREHOUSE'),
            'database': os.environ.get('SNOWFLAKE_DATABASE'),
            'schema': os.environ.get('SNOWFLAKE_SCHEMA'),
        }

        # Add authentication credentials
        if os.environ.get('SNOWFLAKE_OAUTH_TOKEN'):
            snowflake_config['oauth_token'] = os.environ['SNOWFLAKE_OAUTH_TOKEN']
        elif os.environ.get('SNOWFLAKE_PRIVATE_KEY_PATH'):
            snowflake_config['private_key_path'] = os.environ['SNOWFLAKE_PRIVATE_KEY_PATH']
            if os.environ.get('SNOWFLAKE_PRIVATE_KEY_PASSPHRASE'):
                snowflake_config['private_key_passphrase'] = os.environ['SNOWFLAKE_PRIVATE_KEY_PASSPHRASE']
        elif os.environ.get('SNOWFLAKE_PASSWORD'):
            snowflake_config['authenticator'] = 'snowflake'
            snowflake_config['password'] = os.environ['SNOWFLAKE_PASSWORD']

        # Build complete config
        config_dict = {
            'snowflake': snowflake_config
        }

        # Add optional configurations from environment
        if os.environ.get('MCP_DATABASE'):
            config_dict.setdefault('metadata', {})['database_name'] = os.environ['MCP_DATABASE']

        if os.environ.get('MCP_METADATA_SCHEMA'):
            config_dict.setdefault('metadata', {})['schema_name'] = os.environ['MCP_METADATA_SCHEMA']

        if os.environ.get('MCP_LOG_LEVEL'):
            config_dict.setdefault('logging', {})['level'] = os.environ['MCP_LOG_LEVEL']

        if os.environ.get('MCP_ENABLE_CACHING'):
            config_dict.setdefault('metadata', {})['enable_caching'] = os.environ['MCP_ENABLE_CACHING'].lower() == 'true'

        if os.environ.get('MCP_SAMPLING_RATIO'):
            config_dict.setdefault('sampling', {})['default_ratio'] = float(os.environ['MCP_SAMPLING_RATIO'])

        return cls(**config_dict)

    @classmethod
    def from_file(cls, path: Path) -> AppConfig:
        """Load config from JSON or YAML file."""
        if not path.exists():
            raise FileNotFoundError(f"Config file not found: {path}")

        with open(path) as f:
            if path.suffix.lower() in ['.yml', '.yaml']:
                import yaml
                data = yaml.safe_load(f)
            else:
                data = json.load(f)

        return cls(**data)

    def to_file(self, path: Path):
        """Save config to file."""
        data = self.model_dump(exclude_none=True)

        # Convert SecretStr values for saving
        def convert_secrets(obj):
            if isinstance(obj, dict):
                return {k: convert_secrets(v) for k, v in obj.items()}
            elif isinstance(obj, list):
                return [convert_secrets(v) for v in obj]
            elif hasattr(obj, 'get_secret_value'):
                return '***REDACTED***'
            return obj

        data = convert_secrets(data)

        with open(path, 'w') as f:
            if path.suffix.lower() in ['.yml', '.yaml']:
                import yaml
                yaml.safe_dump(data, f, default_flow_style=False)
            else:
                json.dump(data, f, indent=2)

    def validate_runtime(self) -> List[str]:
        """Validate configuration for runtime."""
        issues = []

        # Check Snowflake connectivity requirements
        if not self.snowflake.account:
            issues.append("Snowflake account is required")
        if not self.snowflake.user:
            issues.append("Snowflake user is required")

        # Check authentication
        auth = self.snowflake.authenticator
        if auth == 'oauth' and not self.snowflake.oauth_token:
            issues.append("OAuth token is required for OAuth authentication")
        elif auth == 'snowflake_jwt' and not self.snowflake.private_key_path:
            issues.append("Private key path is required for JWT authentication")
        elif auth == 'snowflake' and not self.snowflake.password:
            issues.append("Password is required for password authentication")

        # Check pool configuration
        if self.connection_pool.min_size > self.connection_pool.max_size:
            issues.append("Connection pool min_size must be <= max_size")

        return issues


# Global config instance
_config: Optional[AppConfig] = None


def get_config() -> AppConfig:
    """Get current configuration."""
    global _config
    if _config is None:
        _config = AppConfig.from_env()
    return _config


def set_config(config: AppConfig):
    """Set configuration."""
    global _config
    _config = config


def reload_config():
    """Reload configuration from environment."""
    global _config
    _config = AppConfig.from_env()
