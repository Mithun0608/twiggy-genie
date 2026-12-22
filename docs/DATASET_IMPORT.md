# Dataset import and coverage

## Available sources

- `multibench/core-text-reg-zomato-restaurants`: a 41,665-row parquet snapshot with restaurant name, address, location, cuisine, rating, menu text and cost-for-two. It has no restaurant image, item-specific price/image, or stable restaurant ID in the published schema. Its card points to a Kaggle source and does not state a reuse license. Treat it as research data until downstream rights are confirmed.
- `logiover/swiggy-restaurant-scraper-sample-data`: 54 parquet rows with restaurant IDs, city/area, rating, cuisine, delivery time and restaurant image URL. The dataset card says CC BY 4.0 and requires attribution to the `logiover/swiggy-restaurant-scraper` Apify actor. It contains no linked menu items and warns that it is a static snapshot. Platform terms still apply to platform-origin media/data.
- `bharat-raghunathan/indian-foods-dataset`: 4,770 image rows in parquet, labeled by food class; dataset card says CC0-1.0. This is category imagery, not restaurant/menu imagery. Existing `import_food_dataset.py` maps only to a matching dish category and marks the image unverified/category-level.
- Actowiz advertises restaurant, menu item, price and menu-image fields and shows sample records. The listing offers paid plans (shown from $500/month) and a sample request, but publishes no dataset reuse license. Do not import until a sample and rights are supplied.

## Import commands

`download_restaurant_dataset.py` downloads and reports the parquet schema/revision for public Hugging Face sources. `import_restaurants.py` and `import_menu_items.py` accept the project's validated canonical CSV/JSON format; menu records must reference a restaurant source ID. `import_food_images.py` invokes the existing CC0 category-image importer.

The available restaurant snapshots cannot be safely normalized into the production catalog as-is: current catalog constraints need reliable restaurant coordinates, hours and delivery details, while the Zomato snapshot has ambiguous restaurant identity and no menu price/image per item. The Swiggy sample has an ID and restaurant image but no menu. No public source inspected here provides enough legally reusable linked restaurant/menu/image records to meet the requested coverage. No restaurant or dish rows from these candidates were imported during this change.

## Coverage at implementation time

- Candidate restaurant/menu rows imported: 0 / 0.
- Candidate restaurant images imported: 0.
- Candidate exact dish image mappings imported: 0.
- Candidate category image mappings: none during this change. The existing optional CC0 importer can make matching category-level mappings and reports them separately.
- Existing development fixtures are synthetic (see `backend/data/synthetic_development/manifest.json`) and must not be presented as real inventory.
- No migration was needed for restaurant-to-dish linkage: the existing `dishes.restaurant_id` foreign key and source identity indexes already implement it. Existing dish image provenance columns record category/source/license/verification metadata.

The download utility only accesses Hugging Face dataset files; it does not invoke live platform scrapers.
