# Architecture

## Component boundaries

```text
Browser
  │
  ▼
Next.js frontend ──HTTP/JSON──► Commerce API ──SQLAlchemy──► PostgreSQL
                                      ▲
                                      │ internal API/service boundary
                                MCP server
                                      ▲
                                      │ tool calls
                                  Genie agent
```

### Frontend (`frontend/`)

Next.js with TypeScript and Tailwind CSS owns browser rendering and user
interaction. It calls the commerce API over HTTP; it does not connect directly
to PostgreSQL or contain server-side secrets.

### Commerce API (`backend/app/`)

FastAPI owns the stable commerce interface and domain operations. Its layers
are separated into:

- `api/`: HTTP routing and dependency wiring.
- `schemas/`: Pydantic request/response contracts.
- `services/`: business use cases.
- `repositories/`: persistence access.
- `models/`: SQLAlchemy mappings.
- `core/`: environment settings, database/session configuration, and shared
  infrastructure such as token handling.

The API is the source of truth for commerce data and rules. It exposes catalog
read endpoints under `/api/restaurants` and `/api/restaurants/{id}/menu`, plus
legacy catalog endpoints under `/restaurants` and `/dishes`. The `/health` route is for
liveness only and deliberately does not claim that the database is reachable.

### MCP server (`backend/app/mcp_server/`)

The official MCP Python SDK server is mounted by FastAPI at `/mcp` over
Streamable HTTP. Its eight typed tools authenticate the same JWT bearer tokens
as REST requests and call the shared catalog, cart, and order services. The
adapter owns protocol schemas and structured MCP errors; business policies
remain in the commerce service layer. `mcp-server/README.md` documents the
client/deployment boundary.

### Genie agent (`backend/agent/`)

The LangGraph agent owns intent understanding, profile-aware restaurant and
menu selection, cart changes, preview approval, placement, and tracking. It
calls the authenticated MCP server for the eight commerce tools and uses the
existing REST cart item endpoints only for quantity changes and removals. The
FastAPI chat route supplies the authenticated user profile and token; the
graph does not access PostgreSQL directly. Conversation checkpoints are
currently in memory.

## Configuration and security

`backend/app/core/config.py` reads settings from environment variables and a
local `.env` file. `.env.example` documents required local values; `.env` is
ignored by Git. Database URLs and JWT signing keys must be supplied at runtime.
Genie uses a server-side provider manager for Groq, Gemini, OpenRouter, and
Ollama. `LLM_MODE`, `LLM_PROVIDER`, and `LLM_FALLBACK_ORDER` select automatic
fallback or a user-selected provider. Model IDs and credentials come from
server environment variables; credentials are never stored in user rows or
returned to the frontend. Fallback occurs during intent parsing, before a
commerce tool executes, so it cannot replay order operations. `GENIE_API_URL`
and `MCP_SERVER_URL` control the internal service endpoints.

## Persistence and migrations

SQLAlchemy 2.x is used for persistence, with PostgreSQL via psycopg 3.
Alembic configuration is under `backend/alembic/`. Schema changes should be
introduced as migrations; startup does not create tables automatically.
The initial schema includes users/profiles, restaurants/dishes, carts/items,
orders/items, confirmations, order events, and audit logs. See
[docs/DATABASE.md](./DATABASE.md) for keys, relationships, and indexes.

## Data status

The referenced official assignment JSON/CSV files were not present in the
workspace. The dataset in `backend/data/synthetic_development/` is labeled
synthetic and contains 120 fictional restaurants across six cities, 3,000
dishes, and 40 synthetic evaluation intents. The importer requires an explicit
source type and dataset name and stores provenance on every catalog row. See
[docs/DATA_IMPORT.md](./DATA_IMPORT.md).

## Deliberate non-goals

This project does not add Kubernetes, Kafka, Redis, separate deployable
microservices, payment processing, or a full UI.
