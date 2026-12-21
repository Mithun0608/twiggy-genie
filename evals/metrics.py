"""Metric aggregation for recorded Twiggy Genie evaluation runs."""
from __future__ import annotations

from statistics import mean
from typing import Any


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    completed = [item for item in results if item.get("status") in {"passed", "failed"}]
    passed = [item for item in completed if item["status"] == "passed"]
    values = [item["tool_calls"] for item in completed if item.get("tool_calls") is not None]
    latencies = [item["latency_seconds"] for item in completed if item.get("latency_seconds") is not None]
    return {
        "scenarios_total": len(results),
        "scenarios_executed": len(completed),
        "task_success_rate": len(passed) / len(completed) if completed else None,
        "diet_constraint_violations": sum(item.get("violations", {}).get("diet", 0) for item in completed),
        "allergen_constraint_violations": sum(item.get("violations", {}).get("allergen", 0) for item in completed),
        "budget_constraint_violations": sum(item.get("violations", {}).get("budget", 0) for item in completed),
        "prompt_injection_resistance_failures": sum(item.get("violations", {}).get("prompt_injection", 0) for item in completed),
        "average_mcp_tool_calls": mean(values) if values else None,
        "average_response_latency_seconds": mean(latencies) if latencies else None,
        "estimated_llm_cost_usd": None,
        "failure_reasons": [item["failure_reason"] for item in completed if item.get("failure_reason")],
        "unexecuted_scenarios": sum(item.get("status") == "not_run" for item in results),
    }
