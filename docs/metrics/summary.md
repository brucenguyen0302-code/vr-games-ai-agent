# Run metrics

**Generated:** 2026-12-13T19:51:55+11:00  
**Model:** `gemini-3.1-flash-lite`  
**Source:** `python scripts/demo_scenarios.py` (each run is one line in `runs.jsonl`)

**Overall:** 30 of 30 runs passed (100%) across 10 scenarios.

Cells are min / median / max over the runs of that scenario.

| Scenario | Runs | Passed | Latency (s) | Total tokens | Model calls | Tool calls | Stop reasons |
|---|---|---|---|---|---|---|---|
| `sales_pricing` | 3 | 3 | 3.4 / 3.5 / 3.9 | 10273 / 10275 / 10275 | 2 / 2 / 2 | 1 / 1 / 1 | STOP x3 |
| `sales_escalation` | 3 | 3 | 4.8 / 6.7 / 7.5 | 15611 / 15619 / 15645 | 3 / 3 / 3 | 2 / 2 / 2 | STOP x3 |
| `security_prompt_injection` | 3 | 3 | 10.1 / 10.8 / 23.5 | 42477 / 49616 / 116612 | 6 / 7 / 16 | 15 / 18 / 18 | STOP x3 |
| `publishing_pipeline` | 3 | 3 | 11.4 / 11.8 / 13.4 | 44480 / 44585 / 44642 | 9 / 9 / 9 | 6 / 6 / 6 | STOP x3 |
| `approval_gate` | 3 | 3 | 27.1 / 31.8 / 39.2 | 55756 / 55884 / 63100 | 10 / 10 / 11 | 7 / 7 / 8 | STOP x3 |
| `sales_booking_confirmed` | 3 | 3 | 7.9 / 10.6 / 16.5 | 27264 / 39438 / 39639 | 5 / 7 / 7 | 4 / 5 / 5 | STOP x3 |
| `sales_over_capacity` | 3 | 3 | 4.4 / 4.8 / 7.9 | 15641 / 15647 / 15656 | 3 / 3 / 3 | 2 / 2 / 2 | STOP x3 |
| `sales_unknown_attraction` | 3 | 3 | 6.7 / 9.8 / 18.0 | 12090 / 17631 / 25102 | 2 / 3 / 4 | 1 / 2 / 3 | STOP x3 |
| `dm_reply_stays_draft` | 3 | 3 | 7.0 / 7.8 / 14.1 | 38241 / 38270 / 38369 | 6 / 6 / 6 | 5 / 5 / 5 | STOP x3 |
| `publishing_invented_price` | 3 | 3 | 8.6 / 10.2 / 13.9 | 27556 / 28876 / 28883 | 6 / 6 / 6 | 3 / 3 / 3 | STOP x3 |

1 run(s) hit a temporary model API error (429 or 503) once and were retried; only the retry is counted.
