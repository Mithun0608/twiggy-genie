"""Download the CC0 Indian foods dataset and map verified categories to dishes.

Run from the repository root with the project virtualenv:
    python backend/scripts/import_food_dataset.py
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import pyarrow.parquet as parquet
from huggingface_hub import HfApi, hf_hub_download, snapshot_download
from PIL import Image, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.orm import Session
from tqdm.auto import tqdm

ROOT = Path(__file__).resolve().parents[2]
REPO_ID = "bharat-raghunathan/indian-foods-dataset"
DATASET_ID = f"hf:{REPO_ID}"
DATASET_LICENSE = "CC0-1.0"
CLASS_NAMES = (
    "biryani", "cholebhature", "dabeli", "dal", "dhokla", "dosa", "jalebi",
    "kathiroll", "kofta", "naan", "pakora", "paneer", "panipuri", "pavbhaji", "vadapav",
)
CATEGORY_ALIASES = {
    "biryani": ("biryani",),
    "cholebhature": ("chole bhature", "cholebhature", "chola bhatura"),
    "dabeli": ("dabeli",),
    "dal": ("dal", "daal"),
    "dhokla": ("dhokla",),
    "dosa": ("dosa",),
    "jalebi": ("jalebi",),
    "kathiroll": ("kathi roll", "kathiroll", "kathi wrap"),
    "kofta": ("kofta",),
    "naan": ("naan",),
    "pakora": ("pakora", "pakoda", "bhajiya"),
    "paneer": ("paneer",),
    "panipuri": ("pani puri", "panipuri", "golgappa", "gol gappa"),
    "pavbhaji": ("pav bhaji", "pavbhaji"),
    "vadapav": ("vada pav", "vadapav", "wada pav"),
}


def normalized(value: str) -> str:
    plain = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return " ".join(re.findall(r"[a-z0-9]+", plain.casefold()))


def category_for_dish(name: str) -> list[str]:
    tokens = f" {normalized(name)} "
    return [
        category for category, aliases in CATEGORY_ALIASES.items()
        if any(f" {normalized(alias)} " in tokens for alias in aliases)
    ]


def image_bytes(value: Any) -> bytes:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value)
    if isinstance(value, dict):
        encoded = value.get("bytes")
        if isinstance(encoded, (bytes, bytearray, memoryview)):
            return bytes(encoded)
        path = value.get("path")
        if path:
            return Path(path).read_bytes()
    raise ValueError("Parquet image value had no readable bytes or path")


def label_for(value: Any, class_names: tuple[str, ...]) -> str:
    if isinstance(value, str):
        return value.strip().casefold()
    if isinstance(value, dict):
        value = value.get("label", value.get("id"))
    if isinstance(value, int) and 0 <= value < len(class_names):
        return class_names[value]
    raise ValueError(f"Unsupported dataset target value: {value!r}")


def fetch_dataset(cache_dir: Path, token: str | None) -> tuple[str, list[Path], str]:
    api = HfApi(token=token)
    info = api.dataset_info(REPO_ID)
    license_value = getattr(info, "card_data", None)
    license_value = getattr(license_value, "license", None) if license_value else None
    if isinstance(license_value, list):
        license_value = license_value[0] if license_value else None
    if str(license_value).casefold() not in {"cc0-1.0", "cc0"}:
        raise RuntimeError(f"Dataset license is not a recognized CC0 license: {license_value!r}")
    revision = info.sha
    try:
        local_dir = snapshot_download(
            REPO_ID,
            repo_type="dataset",
            revision=revision,
            allow_patterns=["README.md", "data/*.parquet"],
            cache_dir=str(cache_dir),
            token=token,
            max_workers=4,
        )
        root = Path(local_dir)
        files = sorted(root.glob("data/*.parquet"))
        if not files:
            raise RuntimeError("Hugging Face snapshot contained no data/*.parquet files")
        return revision, files, license_value
    except Exception:
        # A retry uses the Hub's per-file downloader so a partial snapshot can resume.
        parquet_paths: list[Path] = []
        file_names = [name for name in api.list_repo_files(REPO_ID, repo_type="dataset", revision=revision) if name.endswith(".parquet")]
        for attempt in range(1, 4):
            try:
                parquet_paths = [
                    Path(hf_hub_download(REPO_ID, name, repo_type="dataset", revision=revision, cache_dir=str(cache_dir), token=token))
                    for name in file_names
                ]
                break
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(attempt * 2)
        return revision, parquet_paths, license_value


def store_local(output_root: Path, relative_path: str, content: bytes) -> None:
    destination = output_root / Path(relative_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        return
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    try:
        temporary.write_bytes(content)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def store_supabase(relative_path: str, content: bytes, *, base_url: str, key: str, bucket: str) -> None:
    import urllib.parse

    encoded_bucket = urllib.parse.quote(bucket, safe="")
    encoded_path = "/".join(urllib.parse.quote(part, safe="") for part in relative_path.split("/"))
    url = f"{base_url.rstrip('/')}/storage/v1/object/{encoded_bucket}/{encoded_path}"
    request = Request(url, data=content, method="POST", headers={
        "Authorization": f"Bearer {key}", "apikey": key, "Content-Type": "image/webp", "x-upsert": "true",
    })
    for attempt in range(1, 4):
        try:
            with urlopen(request, timeout=45) as response:
                if response.status not in (200, 201):
                    raise RuntimeError(f"Supabase upload returned HTTP {response.status}")
            return
        except (HTTPError, URLError, TimeoutError):
            if attempt == 3:
                raise
            time.sleep(attempt * 2)


def public_url(relative_path: str, *, backend: str, base_url: str) -> str:
    relative = "/".join(Path(relative_path).parts)
    if backend == "supabase":
        import urllib.parse
        bucket = os.environ["SUPABASE_STORAGE_BUCKET"]
        encoded = "/".join(urllib.parse.quote(part, safe="") for part in relative.split("/"))
        return f"{os.environ['SUPABASE_URL'].rstrip('/')}/storage/v1/object/public/{urllib.parse.quote(bucket, safe='')}/{encoded}"
    suffix = f"/static/food-images/{relative}"
    return f"{base_url.rstrip('/')}{suffix}" if base_url else suffix


def run_import() -> dict[str, Any]:
    sys.path.insert(0, str(ROOT))
    from backend.app.core.config import get_settings
    from backend.app.core.database import get_session_factory
    from backend.app.models import Dish

    settings = get_settings()
    backend = settings.image_storage_backend.casefold().strip()
    if backend not in {"local", "supabase"}:
        raise ValueError("IMAGE_STORAGE_BACKEND must be 'local' or 'supabase'")
    if backend == "supabase" and not all((settings.supabase_url, settings.supabase_service_role_key, settings.supabase_storage_bucket)):
        raise ValueError("Supabase storage requires SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, and SUPABASE_STORAGE_BUCKET")

    output_root = (ROOT / settings.image_storage_path).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    cache_dir = Path(tempfile.gettempdir()) / "twiggy-genie-hf-cache"
    token = os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_HUB_TOKEN")
    revision, files, license_value = fetch_dataset(cache_dir, token)

    images: dict[str, list[dict[str, str]]] = defaultdict(list)
    seen_hashes: set[str] = set()
    counts: Counter[str] = Counter()
    columns: tuple[str, str] | None = None
    total_rows = 0
    invalid_images: list[str] = []

    # The dataset card exposes ClassLabel names; target values in parquet are integer ids.
    class_names = CLASS_NAMES
    for parquet_path in files:
        parquet_file = parquet.ParquetFile(parquet_path)
        names = parquet_file.schema_arrow.names
        image_column = next((name for name in names if name.casefold() in {"image", "img", "picture"}), None)
        label_column = next((name for name in names if name.casefold() in {"target", "label", "class"}), None)
        if not image_column or not label_column:
            raise RuntimeError(f"Unexpected parquet columns in {parquet_path.name}: {names}")
        columns = (image_column, label_column)
        for batch in parquet_file.iter_batches(batch_size=48, columns=[image_column, label_column]):
            for row in batch.to_pylist():
                total_rows += 1
                try:
                    category = label_for(row[label_column], class_names)
                    raw = image_bytes(row[image_column])
                    digest = hashlib.sha256(raw).hexdigest()
                    if digest in seen_hashes:
                        counts["duplicates"] += 1
                        continue
                    seen_hashes.add(digest)
                    with Image.open(io.BytesIO(raw)) as image:
                        image.verify()
                    with Image.open(io.BytesIO(raw)) as image:
                        image = image.convert("RGB")
                        image.thumbnail((900, 900), Image.Resampling.LANCZOS)
                        buffer = io.BytesIO()
                        image.save(buffer, format="WEBP", quality=82, method=5)
                    relative_path = f"{category}/{digest}.webp"
                    content = buffer.getvalue()
                    if backend == "local":
                        store_local(output_root, relative_path, content)
                    else:
                        store_supabase(relative_path, content, base_url=settings.supabase_url or "", key=settings.supabase_service_role_key or "", bucket=settings.supabase_storage_bucket or "")
                    images[category].append({"sha256": digest, "relative_path": relative_path, "url": public_url(relative_path, backend=backend, base_url=settings.image_public_base_url)})
                    counts["valid_images"] += 1
                except (ValueError, OSError, UnidentifiedImageError, KeyError) as error:
                    invalid_images.append(f"{parquet_path.name}: {error}")
                    counts["invalid_images"] += 1
                if total_rows % 100 == 0:
                    print(f"Processed {total_rows} rows; {counts['valid_images']} valid images", flush=True)

    if not columns:
        raise RuntimeError("Dataset did not contain any parquet data")
    if counts["valid_images"] == 0:
        raise RuntimeError("No valid images were extracted; database was not changed")

    category_report: dict[str, Any] = {}
    mapped_dishes = 0
    assigned_images: set[str] = set()
    unmatched_images = 0
    mapping_rows: list[dict[str, Any]] = []

    factory = get_session_factory()
    with factory() as session:
        dishes = list(session.scalars(select(Dish).order_by(Dish.id)).all())
        dishes_by_category: dict[str, list[Dish]] = defaultdict(list)
        for dish in dishes:
            for category in category_for_dish(dish.name):
                dishes_by_category[category].append(dish)

        for category in class_names:
            category_images = sorted(images.get(category, []), key=lambda item: item["sha256"])
            matching_dishes = dishes_by_category.get(category, [])
            eligible = [dish for dish in matching_dishes if not dish.image_url or dish.image_source == DATASET_ID]
            assignments = min(len(category_images), len(eligible))
            for dish, item in zip(eligible, category_images):
                dish.image_url = item["url"]
                dish.image_source = DATASET_ID
                dish.image_category = category
                dish.image_license = DATASET_LICENSE
                # Dataset category labels do not verify the specific restaurant dish.
                dish.image_verified = False
                dish.image_dataset_id = f"{DATASET_ID}@{revision}:{category}:{item['sha256']}"
                assigned_images.add(item["sha256"])
                mapped_dishes += 1
                mapping_rows.append({"dish_id": str(dish.id), "dish_name": dish.name, "restaurant_id": str(dish.restaurant_id), "category": category, "dataset_image_id": dish.image_dataset_id, "image_url": item["url"]})
            unmatched_images += max(0, len(category_images) - assignments)
            category_report[category] = {
                "dataset_images": len(category_images),
                "matching_dishes": len(matching_dishes),
                "dishes_with_existing_non_dataset_image": len(matching_dishes) - len(eligible),
                "mapped_images": assignments,
                "unmatched_images": max(0, len(category_images) - assignments),
                "ambiguous_dish_matches": max(0, len(matching_dishes) - 1) if matching_dishes else 0,
            }

        session.commit()

    report = {
        "dataset": REPO_ID,
        "dataset_revision": revision,
        "license": license_value,
        "columns": {"image": columns[0], "label": columns[1]},
        "rows_seen": total_rows,
        "images_extracted": counts["valid_images"],
        "valid_images": counts["valid_images"],
        "invalid_images": counts["invalid_images"],
        "duplicate_images": counts["duplicates"],
        "categories_detected": len([category for category in class_names if images.get(category)]),
        "existing_dishes_matched": mapped_dishes,
        "database_records_updated": mapped_dishes,
        "unmatched_images": unmatched_images,
        "image_storage_backend": backend,
        "image_storage_location": str(output_root) if backend == "local" else "Supabase Storage",
        "category_report": category_report,
        "mapping_records": mapping_rows,
        "invalid_samples": invalid_images[:100],
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    reports_dir = ROOT / "backend" / "data" / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = reports_dir / "food_dataset_import_latest.json"
    temporary_report = report_path.with_suffix(".json.tmp")
    temporary_report.write_text(json.dumps(report, indent=2), encoding="utf-8")
    os.replace(temporary_report, report_path)
    print(json.dumps({key: value for key, value in report.items() if key != "mapping_records" and key != "invalid_samples"}, indent=2))
    print(f"Report written to {report_path}")
    return report


if __name__ == "__main__":
    run_import()
