# Development evaluation harness

The workspace has no official set of 40 assignment intents. The available
`backend/data/synthetic_development/evaluation_intents.json` is the
`twiggy-synthetic-development-v1` development set. Scenario files here are
development-only and must not be reported as official assignment results.

Run from the repository root:

```powershell
.\.venv\Scripts\python.exe -m evals.runner
```

The runner executes `backend/tests/test_genie.py` and
`backend/tests/test_mcp.py`, then writes `evals/report.json`. Those tests cover
the actual LangGraph conversation behavior (with a scripted parser and fake
commerce gateway in the isolated agent tests) and authenticated Streamable
HTTP MCP/backend security flows. The report keeps scenario-level results as
`not_run` because the existing integration suite does not execute each
scenario record through the actual agent and MCP endpoint. It does not infer
per-scenario success from aggregate test success.

The current report therefore has no scenario success rate, tool-call average,
latency average, or LLM cost estimate. `null` means not measured, not zero.
LLM cost needs model usage/token accounting. To make this a complete assignment
evaluation, scenario orchestration and per-scenario assertions must be added
before the records can be marked passed or failed. Use a configured model/API
key only for a separate model-backed run; don't replace the scripted agent
tests or MCP/backend execution with mocked commerce results.
