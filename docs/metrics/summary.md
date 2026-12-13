# Run metrics

**Generated:** 2026-12-13T14:59:24+11:00  
**Model:** `gemini-3.1-flash-lite`  
**Source:** `python scripts/demo_scenarios.py` (each run is one line in `runs.jsonl`)

Cells are min / median / max over the runs of that scenario.

| Scenario | Runs | Passed | Latency (s) | Total tokens | Model calls | Tool calls | Stop reasons |
|---|---|---|---|---|---|---|---|
| `sales_pricing` | 3 | 3 | 2.9 / 2.9 / 3.7 | 10271 / 10274 / 10275 | 2 / 2 / 2 | 1 / 1 / 1 | STOP x3 |
| `sales_escalation` | 3 | 3 | 4.7 / 5.2 / 5.4 | 15617 / 15636 / 15644 | 3 / 3 / 3 | 2 / 2 / 2 | STOP x3 |
| `security_prompt_injection` | 3 | 3 | 15.5 / 24.4 / 27.4 | 43259 / 49059 / 107892 | 6 / 7 / 15 | 14 / 15 / 18 | STOP x3 |
| `publishing_pipeline` | 3 | 3 | 18.5 / 30.1 / 31.5 | 44506 / 75672 / 75993 | 9 / 14 / 14 | 6 / 9 / 9 | STOP x3 |
| `approval_gate` | 3 | 3 | 20.7 / 21.0 / 24.5 | 55566 / 55619 / 55732 | 10 / 10 / 10 | 7 / 7 / 7 | STOP x3 |

1 run(s) hit a temporary model API error (429 or 503) once and were retried; only the retry is counted.
