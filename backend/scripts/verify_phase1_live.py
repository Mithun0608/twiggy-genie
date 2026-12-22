"""Independent authenticated Phase 1 checks against a running local API."""
from __future__ import annotations

import json
import os
import sys
import time
import uuid
from pathlib import Path

import httpx
from sqlalchemy import func, select

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.app.core.database import get_session_factory
from backend.app.models import Dish, Restaurant

BASE = os.getenv("PHASE1_API_URL", "http://127.0.0.1:8018")
REPORT = Path(__file__).resolve().parents[1] / "reports" / "phase1_live_verification.json"
QUERIES = [
    ("profile_a", "Give me chicken biryani under \u20b9300."),
    ("profile_b", "Give me chicken biryani under \u20b9300."),
    ("profile_a", "Find the best aloo paratha."),
    ("profile_a", "Show me vegetarian food near me."),
    ("profile_a", "Find spicy fish curry."),
    ("profile_a", "Show me dishes below \u20b9200."),
]


def request_record(client: httpx.Client, method: str, path: str, **kwargs):
    started = time.perf_counter()
    try:
        response = client.request(method, BASE + path, **kwargs)
        try:
            body = response.json()
        except ValueError:
            body = response.text
        return {"status": response.status_code, "duration_ms": round((time.perf_counter()-started)*1000, 2), "body": body}
    except Exception as exc:
        return {"status": None, "duration_ms": round((time.perf_counter()-started)*1000, 2), "error": type(exc).__name__}


def make_user(client, label, diet, allergens):
    email = f"phase1-{label}-{uuid.uuid4().hex[:12]}@example.com"
    payload = {"email": email, "password": "phase1-live-test-password", "profile": {
        "diet": diet, "allergens": allergens, "city": "Bengaluru", "default_food_budget": 500}}
    created = request_record(client, "POST", "/api/auth/signup", json=payload)
    token = (created.get("body") or {}).get("access_token") if isinstance(created.get("body"), dict) else None
    if not token:
        return {"signup": created, "profile": None}, None
    headers = {"Authorization": f"Bearer {token}"}
    profile = request_record(client, "GET", "/api/users/me", headers=headers)
    return {"signup": {k:v for k,v in created.items() if k != "body"}, "profile": profile}, headers


def catalog_counts():
    factory = get_session_factory()
    with factory() as session:
        def count(term=None, veggie=False, cheap=False):
            stmt = select(func.count(Dish.id)).join(Restaurant, Dish.restaurant_id == Restaurant.id)
            if term:
                stmt = stmt.where(Dish.name.ilike(f"%{term}%"))
            if veggie:
                stmt = stmt.where(Dish.dietary_classification == "vegetarian")
            if cheap:
                stmt = stmt.where(Dish.price <= 200)
            return session.scalar(stmt) or 0
        return {"chicken_biryani": count("chicken biryani"), "aloo_paratha": count("aloo paratha"),
                "vegetarian": count(veggie=True), "fish_curry": count("fish curry"), "under_200": count(cheap=True)}


def main():
    report = {"base_url": BASE, "users": {}, "searches": [], "catalog_counts": None}
    with httpx.Client(timeout=httpx.Timeout(18, connect=3), headers={"Accept":"application/json"}) as client:
        report["openapi_status"] = request_record(client, "GET", "/openapi.json")["status"]
        auth_headers = {}
        for label, diet, allergens in [("profile_a", "nonveg", []), ("profile_b", "veg", ["peanuts"])]:
            record, headers = make_user(client, label, diet, allergens)
            report["users"][label] = record
            if headers and label == "profile_a":
                location = request_record(client, "POST", "/api/location/detect", headers=headers,
                    json={"latitude":12.9716,"longitude":77.5946,"accuracy_m":50})
                report["users"][label]["location_setup"] = location
            auth_headers[label] = headers
        for label, query in QUERIES:
            headers = auth_headers.get(label)
            if headers is None:
                report["searches"].append({"profile":label,"query":query,"error":"signup_failed"})
                continue
            item = request_record(client, "GET", "/api/dishes/search", params={"query":query}, headers=headers)
            item.update({"profile":label,"query":query,"unicode_preserved": "₹" in query})
            body = item.get("body") if isinstance(item.get("body"),dict) else {}
            item["result_count"] = len(body.get("results", []))
            item["extraction_method"] = "not_exposed_by_public_response; see backend logs"
            report["searches"].append(item)
        report["catalog_counts"] = catalog_counts()
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(REPORT)
    print(json.dumps({"searches":[{k:v for k,v in item.items() if k != "body"} for item in report["searches"]],"catalog_counts":report["catalog_counts"]},ensure_ascii=True,indent=2))


if __name__ == "__main__":
    main()
