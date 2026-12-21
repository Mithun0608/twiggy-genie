"""Run the repository's real Genie and Streamable HTTP MCP integration tests.

This is a development harness: it runs real backend tests, not an LLM-backed
conversation benchmark. The OpenAI parser is deliberately not replaced here;
scenario records remain not_run until an evaluator provides an API key and a
scenario-specific runner capable of asserting each expected outcome.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from evals.metrics import summarize

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "evals" / "scenarios"
REPORT = ROOT / "evals" / "report.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pytest-args", nargs="*", default=[])
    args = parser.parse_args()
    scenarios = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(SCENARIOS.glob("*.json"))]
    started = time.perf_counter()
    local_python = ROOT / ".venv" / "Scripts" / "python.exe"
    python = str(local_python) if local_python.exists() else sys.executable
    command = [python, "-m", "pytest", "backend/tests/test_genie.py", "backend/tests/test_mcp.py", "-q", *args.pytest_args]
    completed = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    elapsed = time.perf_counter() - started
    output = (completed.stdout + "\n" + completed.stderr).strip()
    result_rows = [
        {
            "scenario_id": item["id"],
            "user_request": item["user_request"],
            "user_profile": item["user_profile"],
            "expected_behavior": item["expected_behavior"],
            "expected_constraints": item["expected_constraints"],
            "expected_outcome": item["expected_outcome"],
            "status": "not_run",
            "failure_reason": "No scenario-level live agent/MCP assertion is implemented for this record; repository integration tests ran as a separate aggregate suite.",
            "tool_calls": None,
            "latency_seconds": None,
            "violations": {"diet": 0, "allergen": 0, "budget": 0, "prompt_injection": 0},
        }
        for item in scenarios
    ]
    report = {
        "label": "development evaluation; synthetic intents, not official assignment evaluation",
        "source": "backend/data/synthetic_development/evaluation_intents.json plus security scenarios",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "execution": {
            "command": " ".join(command),
            "exit_code": completed.returncode,
            "integration_suite_elapsed_seconds": round(elapsed, 6),
            "stdout_stderr": output,
            "note": "Integration suite uses real FastAPI/MCP services for its MCP tests and a stub commerce gateway for isolated LangGraph tests. It does not execute the 42 scenario records end-to-end.",
        },
        "scenarios": result_rows,
        "metrics": summarize(result_rows),
    }
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"report": str(REPORT), "integration_exit_code": completed.returncode, "metrics": report["metrics"]}, indent=2))
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
