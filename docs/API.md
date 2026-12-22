# Twiggy Genie API

These read-only endpoints query restaurant and dish records already stored in
the catalog database. They do not generate or substitute catalog entries.

## Endpoints

### Authenticated delivery location

`POST /api/location/detect` saves browser-provided latitude, longitude, accuracy,
and capture timestamp for the authenticated user. `POST /api/location/reverse-geocode`
returns an approximate address and stores it when the configured geocoder responds;
coordinates remain saved if address lookup fails. `POST /api/location/lookup`
resolves a user-entered address when browser permission is denied. `GET /api/location/current`
returns only that user's location, and `PUT /api/location/update` changes the
selected coordinates/address. Reverse-geocoder credentials remain backend-only.

Coordinates are validated to latitude -90..90 and longitude -180..180. A saved
location is used by authenticated MCP restaurant search and as the order-preview
destination when the request does not include explicit coordinates.

### `POST /api/genie/chat`

Requires the user's bearer token. Send the same `conversation_id` on each
turn to continue its in-memory LangGraph checkpoint. Genie reads the
authenticated profile, uses the eight tools at `/mcp`, and returns its answer
with a readable tool trace. It returns an order preview and confirmation id,
then waits for an explicit approval message before placing and tracking.

```http
POST /api/genie/chat
Authorization: Bearer <access_token>
Content-Type: application/json

{"conversation_id":"00000000-0000-0000-0000-000000000001","message":"Find a vegetarian spicy meal under 300 near my saved delivery location."}
```

Configure at least one provider in `.env` using the multi-provider settings in
the README. The graph does not retain conversation state across API process
restarts.

Authenticated LLM settings are available at `GET /api/llm/providers`,
`GET /api/llm/status`, `GET /api/llm/config`, and `PUT /api/llm/config`.
`POST /api/llm/providers/{provider}/test` runs a real, short provider request.
Provider API keys are never returned by these endpoints.

### `GET /api/restaurants`

Returns matching restaurants, ordered by name. Each result includes
`can_accept_orders` and an optional `estimated_delivery`.

| Query parameter | Description |
|---|---|
| `city` | Exact city match, case-insensitive |
| `cuisine` | Exact restaurant cuisine match, case-insensitive |
| `restaurant_name` | Case-insensitive partial restaurant name preference |
| `dish_query` | Search terms that must appear in an available menu item name |
| `dietary_classification` | `vegetarian`, `eggetarian` (egg-only), or `non_vegetarian`; requires an available matching dish |
| `maximum_dish_price` | Include restaurants with an available matching dish at or below this price |
| `minimum_rating` | Minimum restaurant rating from 0 to 5 |
| `maximum_delivery_eta_minutes` | Maximum estimated ETA; requires both destination coordinates |
| `is_open` | `true` or `false` |
| `jain_friendly` | Whether a matching available dish must be explicitly marked Jain-friendly |
| `destination_latitude`, `destination_longitude` | Supply together to include estimated delivery information |
| `limit`, `offset` | Pagination; limit is 1–100 |

Example:

```http
GET /api/restaurants?city=Bengaluru&cuisine=North%20Indian&dish_query=paneer&dietary_classification=vegetarian&maximum_dish_price=300&minimum_rating=4.2&is_open=true&jain_friendly=true&destination_latitude=%3Clat%3E&destination_longitude=%3Clon%3E&maximum_delivery_eta_minutes=45
```

Each `estimated_delivery` contains the distance, dish preparation time, travel
time, total ETA, and `is_estimate: true`. For restaurant search, the ETA uses
the fastest available dish that matches the supplied dish filters.

### `GET /api/restaurants/{restaurant_id}`

Returns the stored restaurant fields and a `can_accept_orders` flag. Returns
`404` when the restaurant ID is not in the database.

```http
GET /api/restaurants/00000000-0000-0000-0000-000000000001
```

### `GET /api/restaurants/{restaurant_id}/menu`

Returns the stored restaurant and its available dishes. Unavailable dishes
are excluded. Add both destination coordinates to get a per-dish delivery
estimate:

```http
GET /api/restaurants/00000000-0000-0000-0000-000000000001/menu?destination_latitude=%3Clat%3E&destination_longitude=%3Clon%3E
```

Each menu dish includes `orderable`. Closed restaurants and restaurants that
do not offer delivery return dishes with `orderable: false`; unavailable dishes
are never returned as orderable. Menu ETA fields are `null` when destination
coordinates are omitted.

## ETA and availability

Distance is estimated using the Haversine great-circle distance between the
stored restaurant coordinates and the supplied destination coordinates.
Estimated travel time is rounded up to whole minutes using an assumed speed of
25 km/h. Total ETA is dish preparation time plus estimated travel time. This
is a planning estimate, not live GPS tracking or a traffic-aware route.

`can_accept_orders` is false when a restaurant is closed, delivery is
unavailable, no available dishes exist, or a supplied destination is outside
the restaurant's stored delivery radius. These endpoints do not create orders.

## Shopping cart API

All cart endpoints require the authenticated user's bearer token. A user has
one active cart, and the cart accepts dishes from only one restaurant at a
time. Item prices come from the catalog database; request bodies do not accept
prices.

```http
POST /api/cart/items
Authorization: Bearer <access_token>
Content-Type: application/json

{"dish_id": "00000000-0000-0000-0000-000000000001", "quantity": 2}
```

`quantity` defaults to 1 and must be 1–99. Adding a dish already in the cart
increases its quantity. `GET /api/cart` returns each item's backend-calculated
subtotal, the restaurant delivery fee, and the resulting total.

```http
GET /api/cart
PUT /api/cart/items/{item_id}
Authorization: Bearer <access_token>
Content-Type: application/json

{"quantity": 3}
```

`DELETE /api/cart/items/{item_id}` removes one owned item. `DELETE /api/cart`
clears the authenticated user's active cart. Requests for another user's item
return `404`.

Adding or updating an item checks catalog availability, restaurant status,
restaurant delivery availability, the user's diet, and allergen preferences.
For Jain profiles, a dish must be explicitly marked Jain-friendly. The catalog
does not distinguish egg-only dishes from meat-containing non-vegetarian
dishes, so eggetarian profiles can add vegetarian dishes only.

The importer records whether allergen data was supplied. If a user has
allergen restrictions, a dish with missing, incomplete, conflicting, or
uncertain allergen information is rejected rather than treated as safe.

## Order preview and confirmation

Order endpoints require the authenticated user's bearer token. A preview is
created from the user's current active cart and a saved address. Because saved
addresses do not include coordinates, the caller supplies the delivery
destination coordinates; the response labels ETA as an estimate, not live GPS
tracking.

```http
POST /api/orders/preview
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "delivery_address_id": "00000000-0000-0000-0000-000000000001",
  "destination_latitude": "<lat>",
  "destination_longitude": "<lon>"
}
```

The response includes the cart items, prices, estimated delivery times, and
total, plus a unique `confirmation_id` and `expires_at`. The confirmation is
valid for five minutes. It stores the authenticated user, cart ID and version,
immutable cart/address/destination snapshot, confirmed total, expiry, and
single-use state.

To place the order, submit that ID. A boolean such as `confirmed` cannot
replace it:

```http
POST /api/orders
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "confirmation_id": "00000000-0000-4000-8000-000000000001",
  "budget_approved": false
}
```

The server atomically claims the confirmation and cart, verifies ownership,
expiry, unused state, cart version and snapshot, current prices and total,
restaurant/dish availability, and diet/allergen restrictions, then creates the
order in the same database transaction. A changed cart requires a new preview.
The confirmation cannot be reused; another user's ID is not disclosed.

If the total exceeds ₹2,000, the preview sets `requires_budget_approval` to
`true`. Order placement then requires `budget_approved: true` in that request.
This approval applies only to the exact previewed total: any cart or price
change invalidates the confirmation and requires a fresh preview and approval.

`GET /api/orders` returns only the authenticated user's orders and supports
`limit` (1–100, default 50) and `offset` (default 0).

## Order lifecycle, tracking, and cancellation

New orders start as `placed`. The simulator advances them only through
`accepted`, `preparing`, `out_for_delivery`, and `delivered`. A cancellation is
permitted only while the order is `placed` or `accepted`; later cancellation
attempts return `409 Conflict`. Order detail, tracking, and cancellation are
scoped to the authenticated user; an order belonging to someone else returns
`404`.

```http
GET /api/orders/{order_id}
GET /api/orders/{order_id}/track
POST /api/orders/{order_id}/cancel
Authorization: Bearer <access_token>
```

Order details contain immutable item snapshots (name, quantity, unit price,
and line total). Tracking returns the current status, whether cancellation is
available, and the ordered transition history with timestamps. The initial
`placed` event, each simulator transition, and each cancellation are recorded
in `order_events` and `audit_logs`.

Run the simulator as a separate worker process alongside the API:

```powershell
.\.venv-1\Scripts\python.exe -m backend.app.services.order_simulator
```

It polls every `ORDER_SIMULATOR_POLL_SECONDS` (default 5 seconds) and waits
`ORDER_SIMULATOR_STAGE_SECONDS` (default 30 seconds) between transitions.
`--once` runs one polling pass. For an isolated test database, `--test-mode`
advances all eligible stages immediately and exits; do not use test mode against
a production database.

The full Day 1 endpoint workflow is covered by an automated test, including an
evaluation token, restaurant search and menu retrieval, cart operations,
confirmation, order placement, tracking, and cancellation. Reproduce it from
PowerShell with:

```powershell
.\.venv-1\Scripts\python.exe -m pytest backend/tests/test_orders.py::test_day1_workflow_from_eval_token_through_tracking_and_cancel -q
```

Run the complete backend suite with:

```powershell
.\.venv-1\Scripts\python.exe -m pytest backend/tests -q --tb=short
```
