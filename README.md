# Twiggy Genie

Order food from any AI assistant, over MCP.

## Development evaluation

Run the current evaluation harness with `.\.venv\Scripts\python.exe -m evals.runner`.
It executes the LangGraph and authenticated MCP integration suites and writes
`evals/report.json`. The available intent set is synthetic development data,
not official assignment data. Scenario-level end-to-end results remain
`not_run` until each scenario is driven and asserted individually; see
[`evals/README.md`](evals/README.md) for coverage and metric limitations.

This repository is the initial project foundation. It separates the web
frontend, commerce API, MCP integration, and Genie agent so that each can be
implemented without coupling the agent protocol to core order and catalog
logic.

## Project layout

```text
twiggy-genie/
├── backend/
│   ├── app/                 # Commerce API and shared services
│   │   └── mcp_server/      # Official MCP adapter mounted at /mcp
│   ├── agent/               # Future Genie orchestration and prompts
│   ├── alembic/             # Database migrations
│   ├── data/                # Labeled synthetic development fixtures
│   └── tests/
├── mcp-server/              # MCP client/deployment notes
├── frontend/                # Next.js App Router application
├── docs/
└── .env.example
```

The assignment's official restaurant/dish/intents JSON/CSV files were not
present in the workspace. The fixtures under
`backend/data/synthetic_development/` are deterministic synthetic development
data, clearly labeled as synthetic and not official assignment data.

## Requirements

- Python 3.11+
- Node.js 20+
- PostgreSQL 14+

## Backend setup

From the repository root, create a virtual environment and install dependencies:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set `DATABASE_URL` for your local PostgreSQL database. The
example value expects a database named `twiggy_genie`, a user named `twiggy`,
and that user's password. For example, create them in `psql` as a PostgreSQL
administrator:

```sql
CREATE USER twiggy WITH PASSWORD 'use-a-local-password';
CREATE DATABASE twiggy_genie OWNER twiggy;
```

Change the example password to match the password configured for that local
database user. Set `JWT_SECRET_KEY` to a long, unique random value; never commit
`.env`. The settings accept the standard SQLAlchemy PostgreSQL URL form, for
example:

```text
postgresql+psycopg://twiggy:your-password@localhost:5432/twiggy_genie
```

Run the API from the repository root:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn backend.app.main:app --reload
```

The API starts at <http://127.0.0.1:8000>. Check
<http://127.0.0.1:8000/health> for the basic liveness response and
<http://127.0.0.1:8000/docs> for the generated OpenAPI page. The health route
does not check database connectivity. Apply the initial schema migration:

```powershell
python -m alembic -c backend/alembic.ini upgrade head
```

Restaurant discovery and menu endpoints are documented in
[docs/API.md](docs/API.md).

Authentication uses Argon2id password hashes and signed JWT bearer tokens.
Configure `JWT_SECRET_KEY` before starting the API. Sign up and log in at
`POST /api/auth/signup` and `POST /api/auth/login`; use the returned
`access_token` as a bearer token for `/api/users/me` and its address endpoints.
The evaluation-only `POST /api/eval/token` endpoint creates a new account for
each valid request and returns only `{"token": "..."}`.

## Remote MCP server

The official MCP Python SDK is mounted in the FastAPI application as a remote
Streamable HTTP server at `http://127.0.0.1:8000/mcp`. It exposes exactly these
tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`,
`preview_order`, `place_order`, `track_order`, and `cancel_order`. The tools
call the same catalog, cart, and order services as the REST API.

Every MCP HTTP request must include the same JWT bearer token used by the REST
API. Obtain an evaluation token after the API is running:

```powershell
$tokenResponse = Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/api/eval/token `
  -ContentType application/json `
  -Body '{"diet":"veg","allergens":[],"city":"Bengaluru","budget":500}'
$token = $tokenResponse.token
```

In MCP Inspector or another remote MCP client, connect using Streamable HTTP
at `http://127.0.0.1:8000/mcp` and configure this request header:

```text
Authorization: Bearer <token>
```

To inspect the live server, start the API in one terminal, then launch the
official Inspector in another:

```powershell
npx @modelcontextprotocol/inspector
```

In Inspector, choose **Streamable HTTP**, enter `http://127.0.0.1:8000/mcp`,
and add `Authorization` with value `Bearer <token>` under the request headers.
Connect and open the Tools view; it should list the eight tools above. Invoke
`search_restaurants` or `view_cart` to check the connection. The integration
test below uses the official MCP Python client against the same HTTP endpoint
and exercises the complete order confirmation flow.

The MCP adapter validates the JWT and active user on every request. It returns
structured authentication or tool errors and does not issue tokens itself.
`POST /api/eval/token` is the development/evaluation token flow; for normal
accounts, use the access token from signup or login.

### MCP Inspector and Cursor examples

The official Inspector CLI can verify initialization, tool discovery, and
schema portability against the running server. The CLI uses the same
Streamable HTTP transport as the browser Inspector:

```powershell
$tokenResponse = Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/eval/token `
  -ContentType application/json `
  -Body '{"diet":"veg","allergens":[],"city":"Bengaluru","budget":500}'
$token = $tokenResponse.token
npx --yes @modelcontextprotocol/inspector --cli `
  --transport http `
  --server-url http://127.0.0.1:8000/mcp `
  --method initialize `
  --header "Authorization: Bearer $token"
npx --yes @modelcontextprotocol/inspector --cli `
  --transport http `
  --server-url http://127.0.0.1:8000/mcp `
  --method tools/list --strict --format json `
  --header "Authorization: Bearer $token"
```

The project includes `.cursor/mcp.json` for Cursor. Create an evaluation token
as above, then set `TWIGGY_GENIE_TOKEN` in the environment that launches Cursor.
For the current PowerShell session:

```powershell
$env:TWIGGY_GENIE_TOKEN = $token
cursor .
```

Cursor reads the project server entry and sends
`Authorization: Bearer ${env:TWIGGY_GENIE_TOKEN}`. Open Cursor's MCP settings
and enable `twiggy-genie` after the server is running. The config contains no
token; evaluation tokens are short-lived and should not be committed.

Example MCP calls (UUID values must come from actual server results):

```json
{"tool":"search_restaurants","arguments":{"city":"Bengaluru","dietary_classification":"vegetarian","is_open":true,"limit":10}}
{"tool":"get_menu","arguments":{"restaurant_id":"<restaurant UUID>"}}
{"tool":"add_to_cart","arguments":{"dish_id":"<dish UUID>","quantity":1}}
{"tool":"view_cart","arguments":{}}
{"tool":"preview_order","arguments":{"delivery_address_id":"<saved address UUID>","destination_latitude":12.9716,"destination_longitude":77.5946}}
{"tool":"place_order","arguments":{"confirmation_id":"<confirmation UUID returned by preview_order>"}}
{"tool":"track_order","arguments":{"order_id":"<order UUID returned by place_order>"}}
{"tool":"cancel_order","arguments":{"order_id":"<order UUID returned by place_order>"}}
```

`place_order` rejects an unknown, expired, changed, or foreign confirmation.
Inspectors and clients surface these as tool errors with a structured `code`
and `message` in error data.

### Compatibility test evidence

The live local server was tested with MCP Inspector CLI 2.13.0 over
Streamable HTTP. Initialization returned protocol version `2025-11-25`; strict
tool discovery returned exactly the eight tools and no schema portability
errors. Inspector then completed `search_restaurants`, `get_menu`,
`add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, and
`cancel_order`; the test order ended as `cancelled`. Inspector caught an
incompatible generated time format on restaurant output during the first run;
the catalog response schema was corrected and Inspector accepted the same live
tool response on rerun.

The official MCP Python client also completed all eight operations. It
confirmed that an invalid bearer token receives HTTP 401, invalid tool input
returns an error, an unissued confirmation cannot place an order, and a second
user cannot see the first user's cart or place the first user's confirmation.
The full backend suite passed with 61 tests.

The project Cursor config is present at `.cursor/mcp.json`. Cursor is installed,
but application control was unavailable in this session, so the config was not
activated in Cursor and an AI-hosted conversation was not run. Treat Cursor
compatibility as configured but not yet verified in the app.

The development host allowlist includes localhost and `127.0.0.1`. For a
deployed hostname, set `MCP_ALLOWED_HOSTS` to a comma-separated list that
includes the hostname and, when needed, its port wildcard (for example
`mcp.example.com,mcp.example.com:*`). Set `MCP_ALLOWED_ORIGINS` to the exact
browser client origins that may connect. Keep the API behind HTTPS when used
outside local development and do not expose bearer tokens in client logs.

Run MCP-specific tests and the whole backend suite with:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests/test_mcp.py -q
.\.venv\Scripts\python.exe -m pytest backend/tests -q --tb=short
```

## Genie ordering agent

Genie is a LangGraph workflow exposed at `POST /api/genie/chat`. Set
`OPENAI_API_KEY` and optionally `GENIE_MODEL` in `.env`; the model extracts
intent and constraints into a typed schema. The graph retrieves the signed-in
user's profile and addresses, then calls the same authenticated MCP endpoint
and the existing REST cart endpoints for quantity changes and removals. The
workflow never invents menu items or prices. Catalog descriptions and reviews
are not sent to the intent model and are treated as untrusted data.

The chat endpoint requires the same `Authorization: Bearer <token>` header as
the REST API. Create a stable conversation id and reuse it for every turn:

```powershell
$conversationId = [guid]::NewGuid().ToString()
$requestBody = @{
  conversation_id = $conversationId
  message = 'Order something spicy under ₹300 in 30 minutes, no peanuts, vegetarian. My delivery coordinates are 12.9716, 77.5946.'
} | ConvertTo-Json
Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/api/genie/chat `
  -Headers @{ Authorization = "Bearer $token" } `
  -ContentType application/json `
  -Body $requestBody
```

Genie asks a single clarification when it needs an address or destination
coordinates. It then searches restaurants and real menus, applies profile and
request constraints, adds selected dishes, reads the cart, and returns a full
preview with a backend confirmation id. It does not place the order until the
user replies with an explicit approval. Any cart change clears the old
confirmation and requires a new preview. On approval, Genie calls
`place_order` with that id and then calls `track_order`. Responses include a
readable trace of MCP calls and authenticated cart API edits.

LangGraph conversation checkpoints currently use in-memory storage. They last
for the life of the API process; if the process restarts, begin a new
conversation and request a new preview. Run Genie conversation tests with:

```powershell
\.venv\Scripts\python.exe -m pytest backend/tests/test_genie.py -q
```

Import the synthetic catalog after the schema has been migrated:

```powershell
python -m backend.app.services.dataset_importer --restaurants backend/data/synthetic_development/restaurants.csv --dishes backend/data/synthetic_development/dishes.csv --source-type synthetic --dataset-name twiggy-synthetic-development-v1
```

The importer also accepts canonical JSON files and requires explicit source
provenance. See [docs/DATA_IMPORT.md](docs/DATA_IMPORT.md) for the formats,
commands, retrieval endpoints, and source-label rules. See
[docs/DATABASE.md](docs/DATABASE.md) for the schema. The synthetic fixture
contains 120 restaurants across six cities, 3,000 dishes, and 40 evaluation
intents.

## Frontend setup

In a second terminal, from the repository root:

```powershell
cd frontend
npm install
npm run dev
```

The app is available at <http://localhost:3000>. Signup, login, Genie chat,
profile, order history, and order tracking are available from the responsive
dashboard.

Set `BACKEND_API_URL` for a non-local API before building or starting Next.js;
the Next rewrite forwards `/api/*` requests to that FastAPI origin. The browser
stores only the signed bearer token and calls the authenticated profile, cart,
Genie, and order routes through this same origin. Genie natural-language chat
also requires a valid `OPENAI_API_KEY` in the backend environment. Without it,
the backend returns an explanatory chat error; the UI does not invent an agent
reply. Saved addresses do not include delivery coordinates, so the cart asks
for latitude and longitude before creating a route estimate and order preview.

## Basic checks

Backend tests:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pytest backend/tests
```

Frontend production build:

```powershell
cd frontend
npm run build
```

## Current scope

This project includes authentication, catalog retrieval, cart and order
workflows, the remote MCP adapter, the LangGraph Genie ordering agent, data
importer, and synthetic development fixtures. See
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for component responsibilities.
