# Configuration Management

## Single Source of Truth

The MCP dbt-Snowflake server uses `.env` as the single source of truth for all configuration. This ensures consistency across:
- Snowflake object creation
- Database initialization
- Application runtime

## Configuration Flow

```
.env (Configuration Source)
    ├── generate_account_setup_sql.py → Creates Snowflake objects
    ├── setup_mcp_database.py → Creates metadata database
    └── main.py → Runs the application
```

## Quick Setup

1. **Configure `.env`**:
   ```bash
   cp .env.example .env
   # Edit with your values
   ```

2. **Generate SQL from `.env`**:
   ```bash
   python scripts/generate_direct_sql.py
   ```

3. **Run in Snowflake**:
   ```sql
   USE ROLE ACCOUNTADMIN;
   !source scripts/init_snowflake_account_[timestamp].sql
   ```

4. **Initialize Database**:
   ```bash
   python scripts/setup_mcp_database.py
   ```

5. **Run Application**:
   ```bash
   python main.py
   ```

## Key Configuration Variables

| Variable | Purpose | Example |
|----------|---------|---------|
| `SNOWFLAKE_ACCOUNT` | Account identifier | `xy12345.us-east-1` |
| `SNOWFLAKE_USER` | Service user (created) | `MCP_DBT_USER` |
| `SNOWFLAKE_ROLE` | Service role (created) | `MCP_DBT_ROLE` |
| `SNOWFLAKE_WAREHOUSE` | Compute warehouse (created) | `MCP_DBT_WH` |
| `SNOWFLAKE_DATABASE` | Data to analyze (existing) | `SALES_DATA` |
| `SNOWFLAKE_SCHEMA` | Schema to analyze (existing) | `TRANSACTIONS` |
| `MCP_DATABASE` | Metadata database (created) | `MCP_DBT_SNOWFLAKE` |
| `MCP_METADATA_SCHEMA` | Metadata schema (created) | `METADATA` |

## Files

- `.env` - Your configuration (not in git)
- `.env.example` - Template (in git)
- `scripts/generate_direct_sql.py` - Generates SQL from `.env`
- `scripts/setup_mcp_database.py` - Creates database from `.env`
- `docs/SETUP_WORKFLOW.md` - Detailed workflow documentation

## Benefits

**No manual SQL editing** - All values from `.env`
**Consistency guaranteed** - Single configuration source
**Version controlled** - `.env.example` in git
**Easy updates** - Change `.env`, regenerate
**Validation** - Scripts check configuration