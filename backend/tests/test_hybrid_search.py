from uuid import uuid4
from sqlalchemy.orm import Session

from backend.app.services.hybrid_search import reciprocal_rank_fusion
from backend.app.services import hybrid_search
from backend.app.core.config import get_settings


def test_rrf_merges_lists_deduplicates_and_rewards_cross_retrieval():
    shared, keyword_only, semantic_only = uuid4(), uuid4(), uuid4()
    results = reciprocal_rank_fusion([[shared, keyword_only], [shared, semantic_only]], k=60)
    scores = dict(results)
    assert [key for key, _ in results][0] == shared
    assert scores[shared] == 2 / 61
    assert scores[keyword_only] == scores[semantic_only] == 1 / 62


def test_rrf_empty_retrieval_is_empty():
    assert reciprocal_rank_fusion([[], []]) == []


def test_keyword_fallback_when_vector_retrieval_fails(monkeypatch):
    keyword_id = uuid4()
    monkeypatch.setattr(hybrid_search, "_keyword_candidates", lambda *args: [keyword_id])
    def failed(*args): raise RuntimeError("controlled vector failure")
    monkeypatch.setattr(hybrid_search, "_vector_candidates", failed)
    ids, mode, scores, keyword, semantic = hybrid_search.retrieve_hybrid_candidates(
        object(), "crispy dinner", None, request_id="test-request"
    )
    assert ids == {keyword_id} and mode == "keyword"
    assert keyword == {keyword_id} and semantic == set()
    assert scores[keyword_id] > 0


def test_semantic_only_when_keyword_retrieval_is_empty(monkeypatch):
    semantic_id = uuid4()
    monkeypatch.setattr(hybrid_search, "_keyword_candidates", lambda *args: [])
    monkeypatch.setattr(hybrid_search, "_vector_candidates", lambda *args: [semantic_id])
    ids, mode, _, keyword, semantic = hybrid_search.retrieve_hybrid_candidates(
        object(), "warm filling rice", None, request_id="test-request"
    )
    assert ids == {semantic_id} and mode == "semantic"
    assert keyword == set() and semantic == {semantic_id}


def test_model_unavailable_uses_keyword_results(monkeypatch):
    keyword_id = uuid4()
    monkeypatch.setattr(hybrid_search, "_keyword_candidates", lambda *args: [keyword_id])
    def unavailable(*args, **kwargs): raise RuntimeError("embedding model unavailable")
    monkeypatch.setattr(hybrid_search, "encode_texts", unavailable)
    ids, mode, _, keyword, semantic = hybrid_search.retrieve_hybrid_candidates(
        object(), "warm dinner", None, request_id="model-unavailable"
    )
    assert ids == {keyword_id} and mode == "keyword"
    assert keyword == {keyword_id} and not semantic


def test_real_postgres_pgvector_retrieval_when_database_available():
    import pytest
    from backend.app.core.database import get_engine

    try:
        engine = get_engine()
        with engine.connect() as connection:
            extension = connection.exec_driver_sql("select extversion from pg_extension where extname='vector'").scalar()
            if extension is None:
                pytest.skip("pgvector extension is not enabled")
    except Exception as error:
        pytest.skip(f"configured PostgreSQL unavailable: {type(error).__name__}")
    with Session(engine) as session:
        results = hybrid_search._vector_candidates(session, "chicken biryani with rice", 5)
    assert results
