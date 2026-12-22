# FHIR intake experiments

Can the station receive a synthetic FHIR delivery and validate it locally before writing accepted resources to bronze?
The experiments below tested individual components; they did not demonstrate the full pipeline.

| Component | Observation | Limit |
| --- | --- | --- |
| FastAPI receipt | A collection Bundle, resource-per-line NDJSON and malformed NDJSON were stored byte for byte when the worker client failed. | A receipt does not mean the data conforms to FHIR. |
| Framing | The reader identified a malformed second NDJSON line without losing the third resource and retained collection Bundle entry positions. | Framing does not check cross-resource references. |
| Base validation | The base R4 validator returned an `OperationOutcome` with one informational `All OK` and no warnings or errors for `patient.json`. | One synthetic Patient, no project profile or remote terminology server. |
| Quarantine | A local adapter retrieved a rejection by delivery and source position after reopening its store. | The access check and lineage events were simulated. |
| Bronze | A local file-backed DuckLake writer preserved two deliveries across replay and rolled back an interrupted transaction before retry. | Sequential writes and explicit rollback only; no process crash or production backend was tested. |

## Repeat the base validation

Use [HL7 Validator CLI 7.0.10](https://github.com/hapifhir/org.hl7.fhir.core/releases/tag/7.0.10) and the seven exact FHIR package archives listed in `inputs.sha256`.
Get `hl7.fhir.r4.core/4.0.1` from `https://packages.simplifier.net/hl7.fhir.r4.core/4.0.1` and the remaining six from the [FHIR package registry](https://packages2.fhir.org).
Put the JAR and tarballs in a dedicated input directory outside the repository, using the filenames in the manifest.
With the pinned Linux ARM64 Temurin image already present in Docker, run:

```bash
bash experiments/fhir-intake/validate-patient.sh /absolute/path/to/inputs
```

The script verifies the inputs, prepares a disposable version-4 FHIR cache, validates the synthetic Patient without network access, and prints the resulting `OperationOutcome`.
An unavailable dependency is a processing failure, not a rejected Patient.
In one cold run the container took 33.45 seconds, including 32.66 seconds loading and 90 milliseconds validating.
These are observations for one fixture, not estimates of API response time.
