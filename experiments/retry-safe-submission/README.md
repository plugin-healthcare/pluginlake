# Retry-safe job submission

If two copies of the same submission arrive or the sender loses its receipt, does the station queue a second job?
This standalone experiment uses a temporary SQLite queue with a unique key per sender and request.
Each submission opens a fresh connection and checks the original bytes inside a write transaction.

```bash
uv run --locked pytest -q experiments/retry-safe-submission/test_submission.py
```

Four concurrent deliveries and a later retry must return one receipt and leave exactly one work item.
Reusing the key for different bytes must fail without changing that item.
A different sender can use the same key for its own submission.
This tests durable queue admission on one host, not exactly-once execution of a downstream job or authentication of the sender.
