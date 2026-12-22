"""Pool actual keyword, semantic and hybrid results for manual judgments."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.app.core.database import get_session_factory
from backend.app.services.hybrid_search import _keyword_candidates, _vector_candidates, reciprocal_rank_fusion
from backend.app.models import Dish
from sqlalchemy import select


def main():
    source = json.loads((ROOT / "evals/semantic_search_queries.json").read_text(encoding="utf-8"))
    rows = []
    with get_session_factory()() as session:
        for query in source["queries"]:
            keyword = _keyword_candidates(session, query, None, 20)
            semantic = _vector_candidates(session, query, 20)
            hybrid = [dish_id for dish_id, _ in reciprocal_rank_fusion([keyword, semantic])[:20]]
            pool = []
            seen = set()
            for method, ids in (("keyword", keyword), ("semantic", semantic), ("hybrid", hybrid)):
                records = {item.id: item for item in session.scalars(select(Dish).where(Dish.id.in_(ids))).all()}
                for rank, dish_id in enumerate(ids, 1):
                    if dish_id in seen or dish_id not in records:
                        continue
                    seen.add(dish_id)
                    dish = records[dish_id]
                    pool.append({"dish_id": str(dish.id), "dish_name": dish.name,
                        "retrieved_by": [method], "rank_by_method": {method: rank},
                        "judgment": None, "notes": ""})
            # Merge method labels for dishes present in multiple ranked lists.
            methods = {str(dish_id): [method for method, ids in (("keyword",keyword),("semantic",semantic),("hybrid",hybrid)) if dish_id in ids] for dish_id in seen}
            for record in pool:
                record["retrieved_by"] = methods[record["dish_id"]]
                record["rank_by_method"] = {method: ids.index(__import__('uuid').UUID(record['dish_id'])) + 1 for method, ids in (("keyword",keyword),("semantic",semantic),("hybrid",hybrid)) if __import__('uuid').UUID(record['dish_id']) in ids}
            rows.append({"query": query, "results": pool})
    output = {"dataset":"twiggy-semantic-query-cases-v1", "judgment_values":["relevant","partially_relevant","irrelevant"],
              "instructions":"Review each actual dish record for this query. Set judgment only after human review; use notes for rationale. Null means unlabelled.", "queries":rows}
    (ROOT / "evals/search_relevance_annotations.json").write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding="utf-8")
    print({"queries":len(rows),"pooled_records":sum(len(row['results']) for row in rows),"judged":0})


if __name__ == "__main__": main()
