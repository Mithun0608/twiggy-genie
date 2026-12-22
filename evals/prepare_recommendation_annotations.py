"""Build a human-review template from the isolated recommendation demo report."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "backend" / "reports" / "recommendation_demo_validation.json"
OUTPUT = ROOT / "evals" / "recommendation_relevance_annotations.json"


def main() -> None:
    report = json.loads(SOURCE.read_text(encoding="utf-8"))
    users = report["synthetic_user_scenarios"]
    scenarios = []
    for index, row in enumerate(report["scenario_results"], start=1):
        results = row["result"]["results"]
        scenarios.append(
            {
                "scenario_id": f"REC-{index:02d}",
                "scenario": row["scenario"],
                "synthetic_user": row["user"],
                "profile_and_history_context": users[row["user"]],
                "source": row["result"]["source"],
                "recommendation_count": row["result"]["count"],
                "judgment_instructions": "Review whether each catalog item is relevant to this synthetic scenario and its explanation. Judge dietary/allergen safety separately; a safe item is not automatically relevant.",
                "results": [
                    {
                        "rank": rank,
                        **result,
                        "judgment": None,
                        "notes": "",
                    }
                    for rank, result in enumerate(results[:10], start=1)
                ],
            }
        )
    output = {
        "dataset": "twiggy-recommendation-demo-v1",
        "source_report": "backend/reports/recommendation_demo_validation.json",
        "label_status": "unlabelled; no relevance judgments are asserted",
        "judgment_values": ["relevant", "partially_relevant", "irrelevant"],
        "gain_mapping": {"irrelevant": 0, "partially_relevant": 1, "relevant": 2},
        "reviewer": None,
        "reviewed_at": None,
        "scenarios": scenarios,
    }
    OUTPUT.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print({"scenarios": len(scenarios), "candidate_rows": sum(len(row["results"]) for row in scenarios), "human_labels": 0, "output": str(OUTPUT)})


if __name__ == "__main__":
    main()
