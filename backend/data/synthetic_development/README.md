# Synthetic development fixtures

Every record in this directory is synthetic development data, not official
assignment data. The workspace did not contain official restaurant, dish, or
evaluation-intent files when these fixtures were generated.

- `restaurants.csv`: 120 fictional restaurants across six cities.
- `dishes.csv`: 3,000 fictional menu entries linked by `restaurant_source_id`.
- The catalog covers 20 cuisine categories, with six restaurants per cuisine.
- Menus include vegetarian, eggetarian, and non-vegetarian dishes, including
  biryani, South Indian breakfast, curry, fried rice, street food, and desserts.
- `evaluation_intents.json`: 40 synthetic intents with expected outcomes.
- `manifest.json`: provenance, counts, and classification policy.

Fictional restaurant coordinates are distributed across each city for location
flow development. Their 10–12 km delivery radii are synthetic and must not be
treated as real restaurant coverage.

The fixture set is deterministic and is regenerated with:

```powershell
python -m backend.app.services.synthetic_data
```

The CSV source columns explicitly identify each row as `synthetic` and
`twiggy-synthetic-development-v1`. Do not relabel these rows as official.
