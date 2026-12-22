"""Generate or refresh stale dish embeddings in the configured PostgreSQL DB."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.core.database import get_session_factory
from backend.app.services.embeddings import embed_stale_dishes, preview_stale_dishes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-size", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true", help="Count stale/reusable rows without loading the model or writing embeddings")
    args = parser.parse_args()
    with get_session_factory()() as session:
        if args.dry_run:
            print(preview_stale_dishes(session))
        else:
            print(embed_stale_dishes(session, batch_size=args.batch_size))


if __name__ == "__main__":
    main()
