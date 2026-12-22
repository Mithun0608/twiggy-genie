"""Extract appropriately licensed category images and link only to matching menu categories."""
from backend.scripts.import_food_dataset import run_import
import json

if __name__ == "__main__":
    print(json.dumps(run_import(), indent=2))
