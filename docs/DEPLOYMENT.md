# Deployment configuration

Twiggy Genie can run on separate frontend and backend hosts. The frontend uses
its Next.js rewrite as a same-origin proxy for browser API calls.

## Frontend host

Set `BACKEND_API_URL` to the public FastAPI origin before building the Next.js
app. Do not append `/api`; rewrites add the API path. `frontend/.env.example`
shows the format. Rebuild/redeploy after changing this value because Next.js
captures the rewrite target during build.

## Backend host

Configure `DATABASE_URL`, a unique `JWT_SECRET_KEY`, and at least one LLM
provider key/model from the root `.env.example`. Keep these values in the
platform's server-side secret/environment settings. Set `GENIE_API_URL` and
`MCP_SERVER_URL` to backend-reachable addresses for the API and its MCP mount.
For a single FastAPI service these can point to that service's own URL. Run the
Alembic migration as a deployment/release step:

```powershell
python -m alembic -c backend/alembic.ini upgrade head
```

Use PostgreSQL or another supported persistent database; local SQLite or an
ephemeral filesystem is unsuitable for production state. Configure trusted
proxy/host settings for the chosen host when deploying the MCP endpoint.

## Browser location

The browser geolocation API requires explicit user permission and a secure
context. Use HTTPS on hosted environments; plain HTTP is permitted by browsers
for localhost but is normally blocked for LAN or public hostnames. If a user
denies permission or the browser cannot provide a fix, manual coordinates
remain available.

The Next.js server-to-server rewrite means normal browser API calls do not need
FastAPI CORS access for the frontend origin. Configure CORS only for any other
clients that call FastAPI directly.
