# Deployment guide

This guide uses the production Docker Compose configuration. It does not deploy
to a cloud provider. The Compose stack contains PostgreSQL, the FastAPI API,
and the Next.js frontend. PostgreSQL has no published host port and is reachable
only on the internal database network. The API and frontend bind to loopback on
the host so a host reverse proxy can publish HTTPS. All application containers
run as non-root users with dropped Linux capabilities and `no-new-privileges`.

## Prerequisites

- Docker Engine and the Docker Compose v2 plugin.
- A host with persistent disk space for PostgreSQL, food images, and the
  embedding model cache.
- A reverse proxy with a valid TLS certificate for public access.
- A PostgreSQL password and JWT secret stored in a deployment secret store or
  an access-restricted `.env.compose` file.

## Configure secrets and services

Copy `.env.compose.example` to `.env.compose`. The example is ignored by Git
and Docker build contexts. Replace the database password and JWT placeholder
with unique values. Set `POSTGRES_PASSWORD` to the PostgreSQL role password and
`POSTGRES_PASSWORD_URLENCODED` to its percent-encoded URL form; Compose uses the
first for the database container and the second in `DATABASE_URL`. Keep the
values matched and generate them through a secret manager or another protected
process that does not print the password. Generate a JWT secret with a
cryptographically secure generator, for example `openssl rand -hex 48`.

Set `MCP_ALLOWED_HOSTS` to the exact host names that the MCP proxy will send.
Set `MCP_ALLOWED_ORIGINS` to exact browser origins that need MCP CORS, or leave
it empty when no browser MCP client is used. `CORS_ALLOWED_ORIGINS` may remain
empty when browser API calls use the same-origin Next.js rewrite. If a browser
MCP client is cross-origin, also add that exact origin to
`CORS_ALLOWED_ORIGINS`. Wildcard CORS and MCP origins are rejected in
production. Configure LLM provider keys only for providers the deployment
uses; do not put them in image build arguments.

Compose configures `ENVIRONMENT=production`. Production settings reject a
short or obvious placeholder JWT secret, non-PostgreSQL/local database URLs,
wildcard CORS, and implicit development CORS/MCP host/origin defaults. Provider
keys remain external environment values and can be omitted when the selected
features do not require an LLM.

## Build and start

From the repository root:

```sh
docker compose --env-file .env.compose build
docker compose --env-file .env.compose up -d db
docker compose --env-file .env.compose ps
```

Back up an existing database before changing its schema. Review pending SQL if
needed, inspect the current revision, then apply the explicit migration command
below. Compose does not run migrations as part of `up`.

```sh
docker compose --env-file .env.compose --profile tools run --rm migrate python -m alembic -c backend/alembic.ini current
docker compose --env-file .env.compose --profile tools run --rm migrate python -m alembic -c backend/alembic.ini upgrade --sql head
docker compose --env-file .env.compose --profile tools run --rm migrate
docker compose --env-file .env.compose up -d api frontend
```

The first migration command reports the current database revision. The second
prints migration SQL without applying it. The final migration command is the
only command above that changes the database schema. Review it and run it only
as an intentional release step. No schema migration is bundled with this
deployment-readiness change.

Production API startup performs `SELECT 1` and compares the database's Alembic
revision with the revision shipped in the image. It fails with a sanitized,
clear startup error if the database is unavailable, has no migration revision,
or is behind/ahead. It never upgrades a schema automatically.

## Health, logs, and metrics

The API container health check calls `/health/ready`, which checks database
availability. The frontend health check requests `/`. From the host, verify:

```sh
curl -fsS http://127.0.0.1:8000/health/live
curl -fsS http://127.0.0.1:8000/health/ready
curl -fsS http://127.0.0.1:3000/
docker compose --env-file .env.compose ps
```

View application logs with:

```sh
docker compose --env-file .env.compose logs --tail=200 api frontend db
```

`GET /api/metrics` is available only to authenticated users and reports
process-local aggregate counters. Do not expose it anonymously through a
monitoring proxy. Metrics reset at process restart and are not shared among
workers or replicas.

## Reverse proxy and HTTPS

Terminate TLS at a maintained reverse proxy. Route the frontend hostname to
`http://127.0.0.1:3000`. Route `/mcp` to `http://127.0.0.1:8000/mcp` when remote
MCP access is needed, preserving the `Authorization` header and streaming
responses. Do not publish the database port. The Next.js frontend forwards its
`/api/*` requests to the API over the Compose network.

The proxy must overwrite incoming `X-Forwarded-For`, `X-Forwarded-Proto`, and
related forwarding headers with values it derives from the connection. Uvicorn
only accepts proxy headers from `FORWARDED_ALLOW_IPS`; leave it at loopback
unless the proxy's exact source address is known. Never use `*` on an
internet-reachable listener. If the host-to-container path changes the peer
address, configure the exact proxy address or tightly scoped proxy subnet and
keep the API bound to loopback. If the source cannot be identified safely,
leave forwarding headers untrusted; rate limits then see the proxy as one
client, which can throttle unrelated users but cannot be bypassed with spoofed
headers. See [security deployment notes](security-deployment.md).

An Nginx server block can route the frontend and MCP endpoint like this after
TLS certificates and DNS are configured. Replace the example hostname and keep
`MCP_ALLOWED_HOSTS` consistent with the `Host` header sent upstream:

```nginx
server {
    listen 443 ssl;
    server_name twiggy.example.com;

    # Configure ssl_certificate and ssl_certificate_key for this hostname.

    location /mcp {
        proxy_pass http://127.0.0.1:8000/mcp;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Authorization $http_authorization;
        proxy_buffering off;
        proxy_read_timeout 3600s;
    }

    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

This host-based example does not make the Docker gateway a trusted proxy. If
rate limiting needs the real client address, determine the address that the
API actually sees for this proxy connection, put only that proxy on the trusted
path, and set `FORWARDED_ALLOW_IPS` to its exact address or tight subnet. Keep
the API's host port loopback-only.

## Shutdown and storage

Stop services while retaining named volumes:

```sh
docker compose --env-file .env.compose down
```

Do not use `docker compose down --volumes` for normal shutdown: it removes the
database, image, and model-cache volumes. Store database backups outside the
host and outside these volumes. Follow [backup and recovery](backup-recovery.md)
for backup, validation, and restore procedures.

## Troubleshooting

- **API exits during startup:** check database container health and credentials;
  inspect the API log for the sanitized connectivity or migration-revision
  message. Compare `alembic current` and the image's `alembic heads` before
  applying any migration.
- **Frontend is unhealthy or API calls fail:** check that both services share
  the Compose frontend network and that the image was built with
  `BACKEND_API_URL=http://api:8000`.
- **MCP returns an invalid host/origin error:** set exact proxy host values in
  `MCP_ALLOWED_HOSTS`; set `MCP_ALLOWED_ORIGINS` only for actual browser origins.
- **Unrelated clients hit rate limits together:** the proxy address is being
  used as the client key. Configure a narrowly scoped trusted proxy address and
  ensure the proxy overwrites client-supplied forwarding headers.
- **Embedding or LLM requests fail:** verify configured provider/model values,
  outbound network access, and the mounted embedding cache. No provider
  credentials are included in health responses or logs.

## Production security checklist

- Replace every secret placeholder and restrict `.env.compose` file access.
- Keep `.env.compose`, database dumps, and backups out of Git and image builds.
- Use TLS at the reverse proxy and restrict inbound host ports.
- Keep PostgreSQL un-published and the API bound to host loopback.
- Configure exact proxy trust, CORS origins, and MCP host/origin allowlists.
- Back up and review migrations before an explicit upgrade.
- Restrict access to logs and the authenticated metrics endpoint.
- Keep the single-process rate limiter's multi-worker limitation in mind; use a
  shared limiter before scaling API workers or replicas.
- Test backup restoration in an isolated database before relying on it.
