# PostgreSQL integration validation

These tests require a disposable PostgreSQL instance with the project's existing
migrations applied and the `vector` extension installed. They never create or
apply migrations, and refuse to run unless the URL targets the local
`twiggy_genie_integration_test` database as `twiggy_integration_test`.

Set `TWIGGY_POSTGRES_TEST_URL` only for the test process, then run from the
repository root:

```powershell
$env:TWIGGY_POSTGRES_TEST_URL = 'postgresql+psycopg://twiggy_integration_test:<url-encoded-secret>@127.0.0.1:<port>/twiggy_genie_integration_test'
python -m pytest -q -s backend/integration_tests/test_postgresql_stage1.py
Remove-Item Env:TWIGGY_POSTGRES_TEST_URL
```

Use a freshly provisioned local database with synthetic fixtures. Never point
this variable at a development, staging, or production database. The suite
checks PostgreSQL/pgvector schema, pool behavior, synthetic CRUD/search/order
flows, concurrent confirmation use, and a small controlled benchmark. It does
not make external calls or create real orders.

The migration history contains a 43-character Alembic revision identifier.
Alembic's default revision column is 32 characters, so this project uses a
128-character internal `alembic_version.version_num` column. Fresh metadata
uses this width, and `upgrade`/`stamp` widen an existing PostgreSQL Alembic
version column before Alembic writes a revision. This changes Alembic's
bookkeeping table only; it does not alter application table schemas or revision
identifiers.

## Live Streamable HTTP MCP validation

Run the live MCP suite separately from `backend/tests/test_mcp.py`:

```powershell
python -m pytest -q -s backend/integration_tests/test_mcp_streamable_http.py
```

This test starts the real FastAPI/Uvicorn application on a loopback TCP port,
seeds two synthetic users and synthetic catalog records into a temporary SQLite
file, and uses the official MCP Python client SDK over Streamable HTTP. It
checks the initialize handshake, negotiated protocol and capabilities, session
reuse/termination, all eight tool schemas and workflows, identity isolation,
order confirmation and approval rules, concurrent single-use confirmation,
and server restart. The temporary database and server logs are removed with the
pytest temporary directory. Existing `backend/tests/test_mcp.py` uses the SDK
with an in-process ASGI transport and remains a separate test result.

Example external client configuration (placeholder token supplied through the
launch environment; never put an actual token in this file):

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer ${env:TWIGGY_GENIE_TOKEN}"
      }
    }
  }
}
```

For a remote deployment, use HTTPS and a short-lived user token. The app
validates the bearer token on each HTTP request; do not enable HTTP client
retries for `place_order` or `cancel_order`.
