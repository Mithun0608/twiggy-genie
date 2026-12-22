"""Compute recommendation ranking metrics only from manually entered judgments."""
from __future__ import annotations

import json
import math
from pathlib import Path

ANNOTATIONS = Path(__file__).with_name("recommendation_relevance_annotations.json")
GAINS = {"relevant": 2, "partially_relevant": 1, "irrelevant": 0}


def metrics(rows: list[dict[str, object]], k: int = 5) -> dict[str, float | None]:
    # Do not compress ranks by dropping unjudged rows. Metrics are only valid
    # once the complete pooled result list for a scenario has been reviewed.
    if not rows or any(row.get("judgment") not in GAINS for row in rows):
        return {"precision_at_5": None, "recall_at_5": None, "mrr": None, "ndcg_at_5": None}
    top = rows[:k]
    gains = [GAINS[row["judgment"]] for row in top]
    relevant_total = sum(GAINS[row["judgment"]] == 2 for row in rows)
    precision = sum(gain == 2 for gain in gains) / k
    recall = sum(gain == 2 for gain in gains) / relevant_total if relevant_total else None
    mrr = next((1 / (index + 1) for index, gain in enumerate(gains) if gain == 2), 0.0)
    dcg = sum((2**gain - 1) / math.log2(index + 2) for index, gain in enumerate(gains))
    ideal = sorted((GAINS[row["judgment"]] for row in judged), reverse=True)[:k]
    idcg = sum((2**gain - 1) / math.log2(index + 2) for index, gain in enumerate(ideal))
    return {
        "precision_at_5": precision,
        "recall_at_5": recall,
        "mrr": mrr,
        "ndcg_at_5": dcg / idcg if idcg else None,
    }


def main() -> None:
    data = json.loads(ANNOTATIONS.read_text(encoding="utf-8"))
    labelled = [scenario for scenario in data["scenarios"] if scenario["results"] and all(row.get("judgment") in GAINS for row in scenario["results"])]
    if not labelled:
        print(json.dumps({
            "scenario_count": len(data["scenarios"]),
            "fully_manually_labelled_scenarios": 0,
            "partially_or_unlabelled_scenarios": len(data["scenarios"]),
            "candidate_rows": sum(len(scenario["results"]) for scenario in data["scenarios"]),
            "metrics_status": "NOT MEASURED: no human relevance judgments",
            "metrics": {"precision_at_5": None, "recall_at_5": None, "mrr": None, "ndcg_at_5": None},
        }, indent=2))
        return
    by_source: dict[str, list[dict[str, float | None]]] = {"personalized": [], "popular_suggestion": []}
    for scenario in labelled:
        by_source.setdefault(scenario["source"], []).append(metrics(scenario["results"]))
    summary = {
        source: {
            key: sum(row[key] for row in values if row[key] is not None) / sum(row[key] is not None for row in values)
            if any(row[key] is not None for row in values)
            else None
            for key in ("precision_at_5", "recall_at_5", "mrr", "ndcg_at_5")
        }
        for source, values in by_source.items()
    }
    print(json.dumps({"fully_manually_labelled_scenarios": len(labelled), "metrics": summary}, indent=2))


if __name__ == "__main__":
    main()
