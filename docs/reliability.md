# Reliability configuration

## PostgreSQL

`DATABASE_POOL_SIZE` defaults to 5, `DATABASE_MAX_OVERFLOW` to 10,
`DATABASE_POOL_TIMEOUT_SECONDS` to 10, `DATABASE_POOL_RECYCLE_SECONDS` to 1800,
and `DATABASE_CONNECT_TIMEOUT_SECONDS` to 5. `pool_pre_ping` is always enabled.
Pool capacity is per process: for `W` workers, the upper connection bound is
`W * (pool size + max overflow)`. Set these values against the PostgreSQL
connection budget before increasing worker count. SQLite test engines do not
receive PostgreSQL connect arguments.

Sessions are request-scoped, rolled back on handler exceptions, and closed at
dependency exit. A dropped connection is not replayed inside the transaction;
transient SQL errors return a safe 503. The order simulator retries failed
passes with capped exponential backoff and jitter, then exits visibly after
`ORDER_SIMULATOR_MAX_CONSECUTIVE_FAILURES` errors. Its session context closes
on each pass.

## LLM and MCP calls

Each LLM provider request has a 12 second default timeout and one retry for
timeouts, connection failures, rate limits, and provider 5xx responses. Retry
delay uses capped exponential backoff with jitter. Provider SDK retries are
disabled so retry limits remain controlled by `ProviderManager`. Authentication
and invalid configuration errors are not retried, but auto mode can continue
to the next configured provider. Manual mode stays on the selected provider.

Only structured intent extraction is retried or sent to fallback providers;
it has no commerce side effects. MCP tool calls use a 30 second HTTP timeout
and are not automatically replayed. In particular, an ambiguous order timeout
must be resolved using the existing confirmation/order state, never by
repeating the tool call automatically.

## Health endpoints

- `GET /health` and `GET /health/live`: process liveness only.
- `GET /health/ready`: returns 200 only when a short database `SELECT 1` works;
  otherwise returns 503. LLM availability is not required for readiness.
- `GET /health/dependencies`: safe database availability and configured LLM
  provider status. It reports the last observed provider status and does not
  send a generation request.

The application lifespan closes the MCP session manager and disposes the
SQLAlchemy engine at shutdown. No app-owned shared HTTP client is currently
created; geocoding and the Genie gateway use context-managed clients.
