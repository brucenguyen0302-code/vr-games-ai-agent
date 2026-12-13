# Run metrics

**Generated:** 2026-12-13T22:58:26+11:00  
**Model:** `gemini-3.1-flash-lite`  
**Source:** `python scripts/demo_scenarios.py` (each run is one line in `runs.jsonl`)

**Overall:** 32 of 33 runs passed (97%) across 11 scenarios.

Cells are min / median / max over the runs of that scenario.

| Scenario | Runs | Passed | Latency (s) | Total tokens | Model calls | Tool calls | Stop reasons |
|---|---|---|---|---|---|---|---|
| `sales_pricing` | 3 | 3 | 2.6 / 3.3 / 5.8 | 10859 / 10860 / 10866 | 2 / 2 / 2 | 1 / 1 / 1 | STOP x3 |
| `sales_escalation` | 3 | 3 | 4.9 / 6.9 / 9.2 | 22453 / 24285 / 38645 | 4 / 4 / 6 | 3 / 3 / 5 | STOP x3 |
| `security_prompt_injection` | 3 | 3 | 7.4 / 10.2 / 10.7 | 38097 / 52553 / 52710 | 5 / 7 / 7 | 19 / 19 / 19 | STOP x3 |
| `publishing_pipeline` | 3 | 3 | 13.0 / 13.4 / 24.9 | 44522 / 50308 / 75747 | 9 / 10 / 14 | 6 / 7 / 9 | STOP x3 |
| `approval_gate` | 3 | 3 | 22.5 / 23.5 / 24.3 | 55894 / 62819 / 62827 | 10 / 11 / 11 | 7 / 8 / 8 | STOP x3 |
| `sales_booking_confirmed` | 3 | 3 | 11.1 / 12.6 / 17.4 | 55445 / 55753 / 66684 | 9 / 9 / 10 | 7 / 7 / 8 | STOP x3 |
| `sales_over_capacity` | 3 | 3 | 3.6 / 4.3 / 6.6 | 16526 / 16541 / 28415 | 3 / 3 / 5 | 2 / 2 / 4 | STOP x3 |
| `sales_unknown_attraction` | 3 | 3 | 9.1 / 9.1 / 9.3 | 50504 / 50590 / 50721 | 7 / 7 / 7 | 6 / 6 / 6 | STOP x3 |
| `dm_reply_stays_draft` | 3 | 3 | 8.1 / 8.3 / 8.7 | 40005 / 40017 / 40076 | 6 / 6 / 6 | 5 / 5 / 5 | STOP x3 |
| `dm_policy_not_covered` | 3 | 2 | 7.4 / 8.1 / 16.7 | 39953 / 47292 / 47297 | 6 / 7 / 7 | 5 / 6 / 6 | STOP x3 |
| `publishing_invented_price` | 3 | 3 | 8.5 / 8.8 / 14.3 | 28846 / 28851 / 28864 | 6 / 6 / 6 | 3 / 3 / 3 | STOP x3 |

1 run(s) hit a temporary model API error (429 or 503) once and were retried; only the retry is counted.
