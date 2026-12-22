"""Download and inspect the listed public restaurant dataset snapshots.

This utility records source schemas and licensing metadata. It does not scrape
delivery platforms or infer menu relationships from restaurant-only rows.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from huggingface_hub import HfApi, hf_hub_download
import pyarrow.parquet as pq

SOURCES = {
    "zomato": "multibench/core-text-reg-zomato-restaurants",
    "swiggy": "logiover/swiggy-restaurant-scraper-sample-data",
    "food_images": "bharat-raghunathan/indian-foods-dataset",
}


def inspect(repo: str, destination: Path, token: str | None = None) -> dict[str, object]:
    api = HfApi(token=token)
    info = api.dataset_info(repo)
    files = api.list_repo_files(repo, repo_type="dataset", revision=info.sha)
    parquet_files = [name for name in files if name.endswith(".parquet")]
    downloaded: list[str] = []
    schemas: list[dict[str, object]] = []
    for name in parquet_files:
        local = Path(hf_hub_download(repo, name, repo_type="dataset", revision=info.sha, token=token, local_dir=str(destination / repo.replace("/", "__"))))
        downloaded.append(str(local))
        schema = pq.read_schema(local)
        schemas.append({"file": name, "columns": [{"name": field.name, "type": str(field.type)} for field in schema]})
    card = getattr(info, "card_data", None)
    license_value = getattr(card, "license", None) if card else None
    return {"repo": repo, "revision": info.sha, "license": license_value, "files": downloaded, "schemas": schemas}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("backend/data/source_snapshots"))
    parser.add_argument("--sources", nargs="+", choices=sorted(SOURCES), default=list(SOURCES))
    args = parser.parse_args()
    reports = []
    for key in args.sources:
        reports.append(inspect(SOURCES[key], args.output))
    args.output.mkdir(parents=True, exist_ok=True)
    report_path = args.output / "dataset_inspection.json"
    report_path.write_text(json.dumps(reports, indent=2), encoding="utf-8")
    print(json.dumps({"report": str(report_path), "sources": reports}, indent=2))


if __name__ == "__main__":
    main()
