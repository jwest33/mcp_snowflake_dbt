"""
Snowflake authentication module with OAuth support.
"""
from __future__ import annotations
import os
import json
import time
from dataclasses import dataclass, field
from typing import Optional, Dict, Any
from pathlib import Path
import snowflake.connector
from snowflake.connector import DictCursor
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import load_pem_private_key


@dataclass
class SnowflakeAuth:
    """Snowflake authentication configuration."""
    account: str
    user: str
    authenticator: str = "oauth"
    token: Optional[str] = None
    private_key_path: Optional[str] = None
    private_key_passphrase: Optional[str] = None
    role: Optional[str] = None
    warehouse: Optional[str] = None
    database: Optional[str] = None
    schema: Optional[str] = None
    session_parameters: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_oauth_token(cls, account: str, user: str, token: str, **kwargs) -> SnowflakeAuth:
        """Create auth from OAuth token."""
        return cls(
            account=account,
            user=user,
            authenticator="oauth",
            token=token,
            **kwargs
        )

    @classmethod
    def from_private_key(cls, account: str, user: str, private_key_path: str,
                         passphrase: Optional[str] = None, **kwargs) -> SnowflakeAuth:
        """Create auth from private key file."""
        return cls(
            account=account,
            user=user,
            authenticator="snowflake_jwt",
            private_key_path=private_key_path,
            private_key_passphrase=passphrase,
            **kwargs
        )

    @classmethod
    def from_environment(cls) -> SnowflakeAuth:
        """Create auth from environment variables."""
        account = os.environ.get("SNOWFLAKE_ACCOUNT", "")
        user = os.environ.get("SNOWFLAKE_USER", "")

        # Try OAuth token first
        token = os.environ.get("SNOWFLAKE_OAUTH_TOKEN")
        if token:
            return cls.from_oauth_token(
                account=account,
                user=user,
                token=token,
                role=os.environ.get("SNOWFLAKE_ROLE"),
                warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE"),
                database=os.environ.get("SNOWFLAKE_DATABASE"),
                schema=os.environ.get("SNOWFLAKE_SCHEMA")
            )

        # Try private key
        private_key_path = os.environ.get("SNOWFLAKE_PRIVATE_KEY_PATH")
        if private_key_path:
            return cls.from_private_key(
                account=account,
                user=user,
                private_key_path=private_key_path,
                passphrase=os.environ.get("SNOWFLAKE_PRIVATE_KEY_PASSPHRASE"),
                role=os.environ.get("SNOWFLAKE_ROLE"),
                warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE"),
                database=os.environ.get("SNOWFLAKE_DATABASE"),
                schema=os.environ.get("SNOWFLAKE_SCHEMA")
            )

        # Fallback to password (for backwards compatibility)
        password = os.environ.get("SNOWFLAKE_PASSWORD", "")
        return cls(
            account=account,
            user=user,
            authenticator="snowflake",
            token=password,  # Store password as token for simplicity
            role=os.environ.get("SNOWFLAKE_ROLE"),
            warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE"),
            database=os.environ.get("SNOWFLAKE_DATABASE"),
            schema=os.environ.get("SNOWFLAKE_SCHEMA")
        )

    def get_connection_params(self) -> Dict[str, Any]:
        """Get connection parameters for snowflake.connector."""
        params = {
            "account": self.account,
            "user": self.user,
            "client_session_keep_alive": True,
            "client_session_keep_alive_heartbeat_frequency": 900,  # 15 minutes
            "network_timeout": 30,
            "query_timeout": 600,  # 10 minutes
        }

        # Add authentication
        if self.authenticator == "oauth":
            params["authenticator"] = "oauth"
            params["token"] = self.token
        elif self.authenticator == "snowflake_jwt":
            params["authenticator"] = "snowflake_jwt"
            params["private_key"] = self._load_private_key()
        else:  # password auth
            params["password"] = self.token

        # Add optional parameters
        if self.role:
            params["role"] = self.role
        if self.warehouse:
            params["warehouse"] = self.warehouse
        if self.database:
            params["database"] = self.database
        if self.schema:
            params["schema"] = self.schema

        # Add session parameters
        if self.session_parameters:
            params["session_parameters"] = self.session_parameters

        return params

    def _load_private_key(self) -> bytes:
        """Load and parse private key for JWT authentication."""
        if not self.private_key_path:
            raise ValueError("Private key path not provided")

        with open(self.private_key_path, "rb") as key_file:
            private_key = load_pem_private_key(
                key_file.read(),
                password=self.private_key_passphrase.encode() if self.private_key_passphrase else None,
                backend=default_backend()
            )

        return private_key.private_bytes(
            encoding=serialization.Encoding.DER,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption()
        )


class TokenCache:
    """Simple token cache for OAuth tokens."""

    def __init__(self, cache_dir: Optional[Path] = None):
        self.cache_dir = cache_dir or Path.home() / ".mcp-dbt-snowflake" / "cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_file = self.cache_dir / "oauth_tokens.json"

    def get_token(self, account: str, user: str) -> Optional[Dict[str, Any]]:
        """Get cached token if valid."""
        if not self.cache_file.exists():
            return None

        try:
            with open(self.cache_file, "r") as f:
                cache = json.load(f)

            key = f"{account}:{user}"
            if key in cache:
                token_data = cache[key]
                # Check expiry (with 5 minute buffer)
                if token_data.get("expires_at", 0) > time.time() + 300:
                    return token_data
        except Exception:
            pass

        return None

    def save_token(self, account: str, user: str, token: str, expires_in: int = 3600):
        """Save token to cache."""
        try:
            cache = {}
            if self.cache_file.exists():
                with open(self.cache_file, "r") as f:
                    cache = json.load(f)

            key = f"{account}:{user}"
            cache[key] = {
                "token": token,
                "expires_at": time.time() + expires_in
            }

            with open(self.cache_file, "w") as f:
                json.dump(cache, f)
        except Exception:
            pass  # Ignore cache errors
