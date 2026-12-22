# Version-pinned station inputs

Can a worker use the exact bytes selected for a job after another writer updates the same object key?
This standalone trial uses an in-process Moto S3 emulator, bucket versioning and two small synthetic CSV payloads.
It needs no cloud account, service endpoint or real credentials.

```bash
uv run --script experiments/version-pinned-inputs/check_input.py
```

The trial records the first upload's version ID and SHA-256 digest, writes different bytes at the same key, and reads the original version explicitly.
It then deletes only the selected version and requires that reading it fails while the newer object is still readable.
A caller must treat a missing version as an unavailable input rather than retrying without the version ID.
Passing these checks establishes emulator behavior, not compatibility with a particular storage provider or enforcement of station access policy.
