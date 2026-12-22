# Read-only station queries: SQL and property graphs

Can the same fixed aggregate query return the expected answer against a live DuckLake attachment and a standalone DuckDB export?
This example compares a relational join with a SQL property graph query (PGQ) over generated subjects and category memberships.
It exercises query equivalence, not a production gateway or a security boundary.

## Repeat the comparison

Use the repository's locked DuckDB environment with its matching `ducklake` and community `duckpgq` extensions installed.
Run from the repository root:

```bash
uv run --locked python experiments/station-query-engine/compare.py
```

The runner builds a temporary DuckLake with 100,000 subjects, copies it to a DuckDB file, and reopens each product read-only.
It executes both query templates on both products and exits unsuccessfully on any mismatch.

| Category | Synthetic membership rule | Expected distinct subjects |
| --- | --- | ---: |
| 0 | No subjects | 0 |
| 1 | Subject ID divisible by 20 | 5,000 |
| 2 | Subject ID divisible by 10 | 10,000 |

Subject IDs start at zero, and every subject in category 1 also belongs to category 2.
The empty category checks that a query preserves rows without graph matches.
Matching counts do not establish concurrent snapshot freshness, query authorization, disclosure protection or throughput.
