# Evals (planned for v0.2)

This folder will hold the evaluation set for the AI parts of the system:

- `triage_cases.jsonl`: ~40 fictional support requests, each labelled with the correct
  category, the knowledge article that should be retrieved, and the action a senior
  agent would take (and whether it needs approval).
- `run_evals.py`: runs the triage pipeline on every case and reports classification
  accuracy, retrieval hit rate (was the right article in the top 3?), action accuracy,
  approval-routing accuracy, cost and latency.

Thresholds from CUSTOMER_PROBLEM.md: classification accuracy 90% or more, and zero
high-risk actions that skip approval. CI will run a small subset on every pull request.
