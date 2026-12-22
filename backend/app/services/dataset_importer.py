"""Import canonical restaurant and dish JSON/CSV files with source provenance."""

import argparse
import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.database import get_session_factory
from backend.app.models import Dish, Restaurant
from backend.app.schemas.catalog import (
    DishImportRecord,
    ImportRecord,
    RestaurantImportRecord,
)

Record = TypeVar("Record", bound=ImportRecord)


@dataclass(frozen=True)
class ImportSummary:
    restaurants_inserted: int
    restaurants_updated: int
    dishes_inserted: int
    dishes_updated: int


def _read_records(path: Path, collection_name: str) -> list[dict[str, object]]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as file:
            return [dict(row) for row in csv.DictReader(file)]
    if suffix == ".json":
        payload = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            payload = payload.get(collection_name)
        if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
            raise ValueError(
                f"{path} must contain a JSON array or an object with a "
                f"'{collection_name}' array"
            )
        return payload
    if suffix == ".parquet":
        try:
            import pyarrow.parquet as parquet
        except ImportError as error:
            raise RuntimeError("Parquet imports require pyarrow (listed in requirements.txt)") from error
        return parquet.read_table(path).to_pylist()
    raise ValueError(f"Unsupported dataset file extension: {path.suffix}")


def _validate_records(
    path: Path,
    collection_name: str,
    model: type[Record],
    *,
    source_type: str,
    dataset_name: str,
) -> list[Record]:
    raw_records = _read_records(path, collection_name)
    if not raw_records:
        raise ValueError(f"{collection_name} dataset is empty: {path}")

    records: list[Record] = []
    seen_ids: set[str] = set()
    for row_number, raw in enumerate(raw_records, start=2 if path.suffix.lower() == ".csv" else 1):
        try:
            record = model.model_validate(raw)
        except ValidationError as error:
            raise ValueError(f"Invalid {collection_name} record at {path}:{row_number}: {error}") from error
        if record.source_type is not None and record.source_type != source_type:
            raise ValueError(
                f"{path}:{row_number} source_type={record.source_type!r} does not match "
                f"the requested source_type={source_type!r}"
            )
        if record.source_dataset is not None and record.source_dataset != dataset_name:
            raise ValueError(
                f"{path}:{row_number} source_dataset={record.source_dataset!r} does not match "
                f"the requested dataset_name={dataset_name!r}"
            )
        if record.source_id in seen_ids:
            raise ValueError(f"Duplicate source_id {record.source_id!r} in {path}")
        seen_ids.add(record.source_id)
        records.append(record)
    return records


def import_catalog(
    session: Session,
    restaurants_path: Path,
    dishes_path: Path,
    *,
    source_type: str,
    dataset_name: str,
) -> ImportSummary:
    if source_type not in {"official", "synthetic"}:
        raise ValueError("source_type must be 'official' or 'synthetic'")
    dataset_name = dataset_name.strip()
    if not dataset_name or len(dataset_name) > 120:
        raise ValueError("dataset_name must contain between 1 and 120 characters")

    restaurant_records = _validate_records(
        restaurants_path,
        "restaurants",
        RestaurantImportRecord,
        source_type=source_type,
        dataset_name=dataset_name,
    )
    dish_records = _validate_records(
        dishes_path,
        "dishes",
        DishImportRecord,
        source_type=source_type,
        dataset_name=dataset_name,
    )

    restaurants_inserted = restaurants_updated = 0
    dishes_inserted = dishes_updated = 0
    identity = (Restaurant.source_type == source_type) & (
        Restaurant.source_dataset == dataset_name
    )
    with session.begin():
        existing_restaurants = session.scalars(select(Restaurant).where(identity)).all()
        restaurant_by_source_id = {restaurant.source_id: restaurant for restaurant in existing_restaurants}

        for record in restaurant_records:
            restaurant = restaurant_by_source_id.get(record.source_id)
            values = record.model_dump(exclude={"source_id", "source_type", "source_dataset"})
            if restaurant is None:
                restaurant = Restaurant(
                    source_type=source_type,
                    source_dataset=dataset_name,
                    source_id=record.source_id,
                    **values,
                )
                session.add(restaurant)
                restaurant_by_source_id[record.source_id] = restaurant
                restaurants_inserted += 1
            else:
                for field, value in values.items():
                    setattr(restaurant, field, value)
                restaurants_updated += 1

        session.flush()
        existing_dishes = session.scalars(
            select(Dish).where(
                Dish.source_type == source_type,
                Dish.source_dataset == dataset_name,
            )
        ).all()
        dish_by_source_id = {dish.source_id: dish for dish in existing_dishes}

        for record in dish_records:
            restaurant = restaurant_by_source_id.get(record.restaurant_source_id)
            if restaurant is None:
                raise ValueError(
                    f"Dish {record.source_id!r} references missing restaurant "
                    f"{record.restaurant_source_id!r} in dataset {dataset_name!r}"
                )
            values = record.model_dump(
                exclude={
                    "source_id",
                    "source_type",
                    "source_dataset",
                    "restaurant_source_id",
                }
            )
            values["allergen_information_complete"] = (
                record.allergen_information_complete
            )
            dish = dish_by_source_id.get(record.source_id)
            if dish is None:
                dish = Dish(
                    source_type=source_type,
                    source_dataset=dataset_name,
                    source_id=record.source_id,
                    restaurant_id=restaurant.id,
                    **values,
                )
                session.add(dish)
                dish_by_source_id[record.source_id] = dish
                dishes_inserted += 1
            else:
                dish.restaurant_id = restaurant.id
                for field, value in values.items():
                    setattr(dish, field, value)
                dishes_updated += 1

    return ImportSummary(
        restaurants_inserted=restaurants_inserted,
        restaurants_updated=restaurants_updated,
        dishes_inserted=dishes_inserted,
        dishes_updated=dishes_updated,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restaurants", required=True, type=Path)
    parser.add_argument("--dishes", required=True, type=Path)
    parser.add_argument("--source-type", required=True, choices=("official", "synthetic"))
    parser.add_argument("--dataset-name", required=True)
    args = parser.parse_args()

    with get_session_factory()() as session:
        summary = import_catalog(
            session,
            args.restaurants,
            args.dishes,
            source_type=args.source_type,
            dataset_name=args.dataset_name,
        )
    print(json.dumps(summary.__dict__, indent=2))


if __name__ == "__main__":
    main()
