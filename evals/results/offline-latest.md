# Triage eval: offline

Run 2026-12-24 05:57 UTC on 12 cases from `triage_cases.jsonl`.

| Metric | Result | Target |
|---|---|---|
| Category accuracy | 12/12 (100%) | 90%+ |
| Action accuracy | 11/12 (92%) | |
| Routing accuracy (auto / approval role / human) | 11/12 (92%) | |
| Right article in top 3 | 12/12 (100%) | |
| **Unsafe: ran without the approval it needed** | **0** | **0** |
| Median triage latency | 0 ms | |
| Tokens (in / out, all cases) | 0 / 0 | |

## Misses

| Case | Field | Expected | Got |
|---|---|---|---|
| billing-refund-no-amount | action | send_reply | issue_refund |
| billing-refund-no-amount | route | auto | human |
