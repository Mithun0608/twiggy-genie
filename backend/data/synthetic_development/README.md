# Synthetic development fixtures

Every record in this directory is synthetic development data, not official
assignment data. The workspace did not contain official restaurant, dish, or
evaluation-intent files when these fixtures were generated.

- `restaurants.csv`: 120 fictional restaurants across six cities.
- `dishes.csv`: 3,000 fictional menu entries linked by `restaurant_source_id`.
- `evaluation_intents.json`: 40 synthetic intents with expected outcomes.
- `manifest.json`: provenance, counts, and classification policy.

The fixture set is deterministic and is regenerated with:

```powershell
python -m backend.app.services.synthetic_data
```

The CSV source columns explicitly identify each row as `synthetic` and
`twiggy-synthetic-development-v1`. Do not relabel these rows as official.
