"""Compute ranking metrics only from explicitly reviewed annotation judgments."""
import json
import math
from pathlib import Path


def metrics(ranking, judgments, k=5):
    top = ranking[:k]
    gains = [judgments.get(item, 0) for item in top]
    relevant_total = sum(value == 2 for value in judgments.values())
    precision = sum(value == 2 for value in gains) / k
    recall = sum(value == 2 for value in gains) / relevant_total if relevant_total else None
    reciprocal = next((1 / (index + 1) for index, value in enumerate(gains) if value == 2), 0.0)
    dcg = sum((2**value - 1) / math.log2(index + 2) for index, value in enumerate(gains))
    ideal = sorted(judgments.values(), reverse=True)[:k]
    idcg = sum((2**value - 1) / math.log2(index + 2) for index, value in enumerate(ideal))
    return {"precision_at_5":precision,"recall_at_5":recall,"reciprocal_rank":reciprocal,"ndcg_at_5":dcg/idcg if idcg else None}


def main():
    path=Path(__file__).with_name("search_relevance_annotations.json")
    data=json.loads(path.read_text(encoding="utf-8"))
    labeled=[q for q in data["queries"] if any(r["judgment"] is not None for r in q["results"])]
    values={"relevant":2,"partially_relevant":1,"irrelevant":0}
    report={"query_count":len(data["queries"]),"manually_labelled_queries":len(labeled),"unlabelled_queries":len(data["queries"])-len(labeled),"methods":{}}
    for method in ("keyword","semantic","hybrid"):
        rows=[]
        for query in labeled:
            ranked=sorted((r for r in query["results"] if method in r.get("rank_by_method",{})),key=lambda r:r["rank_by_method"][method])
            judgments={r["dish_id"]:values[r["judgment"]] for r in query["results"] if r["judgment"] in values}
            rows.append(metrics([r["dish_id"] for r in ranked],judgments))
        report["methods"][method]={key:(sum(row[key] for row in rows if row[key] is not None)/sum(row[key] is not None for row in rows) if any(row[key] is not None for row in rows) else None) for key in ("precision_at_5","recall_at_5","reciprocal_rank","ndcg_at_5")}
    print(json.dumps(report,indent=2))


if __name__ == "__main__": main()
