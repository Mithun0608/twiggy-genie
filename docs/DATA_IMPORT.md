# Catalog data and importer

## Dataset provenance

The assignment's official restaurant/dish data was not present in the
workspace. The checked-in files under
`backend/data/synthetic_development/` are deterministic synthetic development
fixtures. Each CSV row and the manifest identify them as synthetic; they are
not official assignment records.

The generator is:

```powershell
python -m backend.app.services.synthetic_data
```

## Canonical importer format

The importer accepts UTF-8 CSV files or JSON files. A JSON file may be a direct
array of records or an object containing a `restaurants` or `dishes` array.
Restaurant records use the columns/fields in `restaurants.csv`; dish records
use those in `dishes.csv`. The CLI source type and dataset name are mandatory.
Input files may omit the `source_type` and `source_dataset` columns; when
present, they must match the CLI values. The importer stamps the explicit CLI
provenance on all stored rows. Dish records refer to `restaurant_source_id`,
not a database UUID.

An importer run requires an explicit source label and dataset name, and checks
that these match the record provenance. Records are upserted by
`(source_type, source_dataset, source_id)` in one transaction. Re-running the
same dataset updates matching records and doesn't duplicate them. Missing input
records are not deleted.

## Create the schema and import the development fixture

Run from the repository root with the backend virtual environment activated:

```powershell
python -m alembic -c backend/alembic.ini upgrade head
python -m backend.app.services.dataset_importer --restaurants backend/data/synthetic_development/restaurants.csv --dishes backend/data/synthetic_development/dishes.csv --source-type synthetic --dataset-name twiggy-synthetic-development-v1
```

For official files in the documented canonical format, supply their paths and
an explicit official dataset label, for example:

```powershell
python -m backend.app.services.dataset_importer --restaurants path\to\official_restaurants.csv --dishes path\to\official_dishes.csv --source-type official --dataset-name assignment-provided-v1
```

Do not label synthetic fixtures as official. The importer validates
vegetarian/egg/Jain constraints before writing and rolls back if a dish refers
to a restaurant missing from its dataset or database source namespace.
Allergen completeness is tracked separately: a supplied nonblank `allergens`
field (including an explicit empty JSON array) is marked complete; a missing,
null, or blank field is marked incomplete. Cart operations fail closed for
allergen-sensitive users when dish allergen data is incomplete or uncertain.

The PostgreSQL `DATABASE_URL` must be a valid SQLAlchemy URL. Percent-encode
reserved characters in its password component (for example, `@` as `%40`).

## Retrieval API

- `GET /restaurants`: optional `city`, `cuisine`, `is_open`, `limit`, and
  `offset` filters.
- `GET /restaurants/{restaurant_id}`: get one restaurant.
- `GET /dishes`: optional restaurant, city, cuisine, dietary, Jain, egg,
  spice, availability, maximum-price, preparation-time, limit, and offset
  filters.
- `GET /dishes/{dish_id}`: get one dish.

The liveness endpoint remains `GET /health`; it does not test the database.
