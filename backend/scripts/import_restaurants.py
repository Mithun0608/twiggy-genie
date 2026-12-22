"""Idempotently import canonical restaurant JSON/CSV records into PostgreSQL."""
import argparse
import json
from pathlib import Path

from backend.app.core.database import get_session_factory
from backend.app.models import Dish, Restaurant
from backend.app.services.dataset_importer import _validate_records
from backend.app.schemas.catalog import RestaurantImportRecord
from sqlalchemy import select


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restaurants", required=True, type=Path)
    parser.add_argument("--source-type", choices=("official", "synthetic"), required=True)
    parser.add_argument("--dataset-name", required=True)
    args = parser.parse_args()
    records = _validate_records(args.restaurants, "restaurants", RestaurantImportRecord, source_type=args.source_type, dataset_name=args.dataset_name)
    inserted = updated = 0
    with get_session_factory()() as session, session.begin():
        existing = session.scalars(select(Restaurant).where(Restaurant.source_type == args.source_type, Restaurant.source_dataset == args.dataset_name)).all()
        by_id = {row.source_id: row for row in existing}
        for record in records:
            values = record.model_dump(exclude={"source_id", "source_type", "source_dataset"})
            row = by_id.get(record.source_id)
            if row is None:
                row = Restaurant(source_type=args.source_type, source_dataset=args.dataset_name, source_id=record.source_id, **values)
                session.add(row); by_id[record.source_id] = row; inserted += 1
            else:
                for key, value in values.items(): setattr(row, key, value)
                updated += 1
    print(json.dumps({"restaurants_inserted": inserted, "restaurants_updated": updated}))


if __name__ == "__main__":
    main()
