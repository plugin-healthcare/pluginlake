# /// script
# requires-python = ">=3.13"
# dependencies = ["boto3>=1.35,<2", "moto[s3]>=5,<6"]
# ///
"""Verify that a versioned input is never silently replaced with the latest object."""

# ruff: noqa: S101
import logging
from contextlib import closing
from hashlib import sha256

import boto3
from botocore.exceptions import ClientError
from moto import mock_aws

BUCKET = "synthetic-station-inputs"
KEY = "inputs/sample.csv"


@mock_aws
def check_version_pin() -> None:
    """Check pinned reads, digest verification and failure after deleting the selected version."""
    s3 = boto3.client("s3", region_name="us-east-1")
    s3.create_bucket(Bucket=BUCKET)
    s3.put_bucket_versioning(Bucket=BUCKET, VersioningConfiguration={"Status": "Enabled"})
    first = b"value\n1\n"
    second = b"value\n2\n"
    version = s3.put_object(Bucket=BUCKET, Key=KEY, Body=first)["VersionId"]
    expected_digest = sha256(first).hexdigest()
    replacement = s3.put_object(Bucket=BUCKET, Key=KEY, Body=second)["VersionId"]
    assert replacement != version

    selected = s3.get_object(Bucket=BUCKET, Key=KEY, VersionId=version)
    with closing(selected["Body"]) as body:
        assert selected["VersionId"] == version
        assert sha256(body.read()).hexdigest() == expected_digest

    s3.delete_object(Bucket=BUCKET, Key=KEY, VersionId=version)
    try:
        s3.get_object(Bucket=BUCKET, Key=KEY, VersionId=version)
    except ClientError as exc:
        if exc.response["Error"]["Code"] not in {"NoSuchKey", "NoSuchVersion"}:
            raise
    else:
        msg = "Deleted input version unexpectedly remained readable"
        raise AssertionError(msg)

    with closing(s3.get_object(Bucket=BUCKET, Key=KEY)["Body"]) as body:
        assert body.read() == second


if __name__ == "__main__":
    check_version_pin()
    logging.basicConfig(level=logging.INFO)
    logging.getLogger(__name__).info("Pinned read, missing-version rejection and latest-version control passed")
