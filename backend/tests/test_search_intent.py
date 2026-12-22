import asyncio
from decimal import Decimal

import pytest

from backend.app.llm.provider_manager import ProviderError
from backend.app.schemas.search_intent import SearchIntent
from backend.app.services.search_intent import extract_search_intent


class FakeManager:
    def __init__(self, result=None, error=None):
        self.result, self.error = result, error

    async def parse_intent(self, schema, messages):
        if self.error:
            raise self.error
        return self.result, "groq", "test-model"


def test_successful_structured_extraction_and_budgets():
    intent = SearchIntent(dish="chicken biryani", maximum_price=300, minimum_price=100,
                          dietary_preference="non_vegetarian", allergens_to_avoid=["peanuts"])
    result = asyncio.run(extract_search_intent("chicken biryani", manager=FakeManager(intent)))
    assert result == intent
    assert result.maximum_price == Decimal("300")
    assert result.minimum_price == Decimal("100")


def test_invalid_structured_output_falls_back():
    assert asyncio.run(extract_search_intent("x", manager=FakeManager({"maximum_price": -1}))) is None


def test_timeout_falls_back(monkeypatch):
    monkeypatch.setattr("backend.app.services.search_intent._TIMEOUT_SECONDS", 0.001)
    async def slow_parse(schema, messages):
        await asyncio.sleep(1)
    assert asyncio.run(extract_search_intent("x", manager=type("M", (), {"parse_intent": slow_parse})())) is None


def test_provider_failure_falls_back():
    assert asyncio.run(extract_search_intent("x", manager=FakeManager(error=ProviderError("offline")))) is None


def test_dietary_and_allergen_intent_validates():
    intent = SearchIntent(dietary_preference="vegetarian", allergens_to_avoid=["peanuts"])
    assert intent.dietary_preference == "vegetarian"
    assert intent.allergens_to_avoid == ["peanuts"]
