# Database schema

The initial PostgreSQL schema is represented by SQLAlchemy models under
`backend/app/models/` and the Alembic revision
`backend/alembic/versions/0001_create_commerce_catalog.py`.

## Tables and relationships

```text
users 1──1 user_profiles
users 1──* carts 1──* cart_items *──1 dishes *──1 restaurants
users 1──* orders 1──* order_items *──0..1 dishes
                   ├──* confirmations
                   └──* order_events
users 0..1──* audit_logs
```

| Table | Key fields |
|---|---|
| `users` | `id`, unique `email`, `password_hash`, `is_active`, timestamps |
| `user_profiles` | `user_id` (unique FK), name, phone, diet/allergen preferences, default food budget, city, saved-address JSON |
| `restaurants` | source provenance, name, city/address, cuisine, rating, opening/closing times, open status, description, latitude/longitude, delivery window/fee/minimum/radius/availability |
| `dishes` | restaurant FK, source provenance, name/portion, price, cuisine, dietary classification, Jain flag, egg classification, spice, allergen JSON and completeness flag, preparation time, description, availability |
| `carts` | user FK, status, timestamps; at most one active cart per user |
| `cart_items` | cart/dish FKs, positive quantity, price snapshot; one row per dish per cart |
| `orders` | user/cart FKs, status, currency, subtotal/fee/total, delivery-address snapshot, note, timestamps |
| `order_items` | order/dish FKs, dish-name/price snapshots, positive quantity, line total |
| `confirmations` | order FK, pending/confirmed/rejected/expired status, channel, request/response times, metadata |
| `order_events` | order FK, event type, details JSON, optional actor FK, timestamp |
| `audit_logs` | optional actor FK, action, entity type/id, details JSON, timestamp |

Restaurant coordinates, ratings, delivery ranges and monetary values have
database constraints. Dish constraints restrict diet, egg, and spice labels;
vegetarian dishes must be egg-free, and Jain-marked dishes must be vegetarian.
The importer also checks that egg-containing dishes list `egg` as an allergen
and that egg-free dishes do not.

Search indexes cover restaurant city/cuisine/open status/rating, dish
restaurant/availability/cuisine/diet/Jain/price, and common user/order/event
lookups. Source rows are uniquely identified by
`(source_type, source_dataset, source_id)` so official and synthetic records
remain separate and imports can be safely repeated.

## Migrations

```powershell
python -m alembic -c backend/alembic.ini upgrade head
python -m alembic -c backend/alembic.ini current
```

The migration does not seed data. Import a dataset separately using the
commands in [DATA_IMPORT.md](./DATA_IMPORT.md).
