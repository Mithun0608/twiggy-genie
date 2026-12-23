# Observability

The API writes one structured event per HTTP request and emits safe lifecycle,
provider, search, database, MCP, and order events. In `production` or `prod`,
events are JSON lines. Other environments use readable text. Both formats carry
an UTC timestamp, level, service, environment, component, event, and request ID
when a request is active. HTTP completion events include a route template,
method, status, and duration in milliseconds.

## Request correlation

`X-Request-ID` values are accepted only when they contain 1–64 ASCII letters,
digits, dots, underscores, or hyphens and begin with a letter or digit. Missing,
duplicate, or malformed values are replaced with a random ID. The accepted ID
is returned as `X-Request-ID`, placed in error response bodies where applicable,
and attached to request logs. Do not use this value for identity, authorization,
or trusted tracing metadata.

## Metrics

`GET /api/metrics` returns process-local aggregate counters and latency summaries
for HTTP requests, database failures, LLM operations/retries/fallbacks, MCP
tools, and order operations. It requires an authenticated user. Labels use
route templates and fixed method, provider, tool, outcome, and category sets;
unbounded route labels are capped and then grouped under `other`. No request
bodies, queries, credentials, tokens, order IDs, or provider responses are
included.

Metrics live in process memory. They reset on restart and are not combined
across workers or replicas. For multi-worker monitoring, scrape each worker or
export these counters to a shared telemetry backend with suitable aggregation;
do not treat this endpoint as durable monitoring storage. Restrict access to
trusted operators and avoid exposing it publicly through a proxy.

## Deployment notes

Configure `APP_ENV=production` for JSON logs and send stdout/stderr to the
deployment's log collector. Keep proxy access logs configured to omit sensitive
query strings and headers. Provider and database events report only bounded
outcomes and categories; detailed exceptions and user inputs are intentionally
excluded from application logs.

The dependency health endpoint reports only configured provider names/status
and safe SQLAlchemy pool counts. Readiness checks database connectivity;
liveness remains independent of dependency health.
