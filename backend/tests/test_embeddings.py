from types import SimpleNamespace
import math

import pytest

from backend.app.services.embeddings import content_hash, dish_embedding_text, encode_texts


def test_embedding_text_uses_only_present_catalog_fields():
    dish = SimpleNamespace(name="Masala dosa", description="Crisp fermented rice crepe", cuisine="South Indian",
                           dietary_classification="vegetarian", spice_level="mild")
    restaurant = SimpleNamespace(name="Test Kitchen", cuisine="South Indian", description="Breakfast")
    text = dish_embedding_text(dish, restaurant)
    assert "Masala dosa" in text and "Crisp fermented rice crepe" in text
    assert "South Indian" in text and "Test Kitchen" in text
    assert "Ingredients:" not in text and "Category:" not in text
    assert len(content_hash(text)) == 64


class FakeModel:
    def __init__(self, values): self.values = values
    def encode(self, texts, **kwargs):
        assert kwargs["normalize_embeddings"] is True
        assert kwargs["batch_size"] == 2
        return self.values


def test_batch_embeddings_validate_dimension_and_normalization():
    vector = [0.0] * 384
    vector[0] = 1.0
    result = encode_texts(["a", "b"], model=FakeModel([vector, vector]), batch_size=2)
    assert len(result) == 2 and len(result[0]) == 384
    assert math.isclose(sum(x*x for x in result[0]), 1.0)


def test_invalid_embedding_dimension_fails_closed():
    with pytest.raises(ValueError, match="dimension"):
        encode_texts(["a"], model=FakeModel([[0.1] * 3]), batch_size=2)
