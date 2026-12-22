# Station experiments

These are standalone experiments on separate branches based on `main`.
Each experiment README describes its fixture, command and expected result.
Passing an experiment supports the stated observation; it does not mean the feature is integrated or ready to deploy.

| Experiment | Where to start | What was demonstrated | Next useful check |
| --- | --- | --- | --- |
| FHIR intake | [`experiment/fhir-intake` at `c84ce5d`](https://github.com/plugin-healthcare/pluginlake/tree/c84ce5d/experiments/fhir-intake) | The offline HL7 validator accepted one synthetic base R4 Patient using seven pinned packages. | Use the same Patient with a profile requiring an identifier, then add the identifier and check that the verdict changes. |
| Retry-safe submission | [`experiment/retry-safe-submission` at `5482d03`](https://github.com/plugin-healthcare/pluginlake/tree/5482d03/experiments/retry-safe-submission) | Concurrent identical submissions and a later retry returned one receipt and left one queued item in SQLite. | Connect a worker and count actual jobs after redelivery across a worker restart. |
| Version-pinned inputs | [`experiment/version-pinned-inputs` at `ae29871`](https://github.com/plugin-healthcare/pluginlake/tree/ae29871/experiments/version-pinned-inputs) | In emulated S3, selecting a version preserved the original bytes after overwrite and failed after that version was deleted. | Repeat against a versioned, disposable bucket on a target storage provider with scoped credentials. |
| Station query engine | [`experiment/station-query-engine` at `800070b`](https://github.com/plugin-healthcare/pluginlake/tree/800070b/experiments/station-query-engine) | SQL and graph queries agreed with expected counts on both a read-only DuckLake and a DuckDB export. | Check snapshot freshness while a separate writer commits. |

## Continuing the work

For a published experiment, fetch its branch and follow its README on that branch.
For example, `git fetch origin experiment/fhir-intake` followed by `git switch --detach FETCH_HEAD` opens the fetched revision without merging it.
Record the fixture, tool versions, expected and observed results, and any inconclusive cases before changing an input or implementation.

For FHIR intake, profile enforcement comes before timing work: a fast base verdict does not demonstrate that a project profile was checked.
After profile validation, test a mixed delivery through receipt, validation, quarantine and bronze, then replay the original delivery ID and check the stored counts.
For the submission and storage trials, keep the distinction between local evidence and a real worker or object store explicit.
