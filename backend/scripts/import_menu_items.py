"""Import canonical menu records, requiring every record to reference a restaurant source ID."""
import argparse
import json
from pathlib import Path

from backend.app.core.database import get_session_factory
from backend.app.services.dataset_importer import import_catalog


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restaurants", required=True, type=Path)
    parser.add_argument("--menu", required=True, type=Path)
    parser.add_argument("--source-type", choices=("official", "synthetic"), required=True)
    parser.add_argument("--dataset-name", required=True)
    args = parser.parse_args()
    with get_session_factory()() as session:
        summary = import_catalog(session, args.restaurants, args.menu, source_type=args.source_type, dataset_name=args.dataset_name)
    print(json.dumps(summary.__dict__, indent=2))


if __name__ == "__main__":
    main()
