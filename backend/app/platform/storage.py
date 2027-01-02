"""Private file storage. Any S3-compatible service works."""

import uuid
from functools import lru_cache
from typing import TYPE_CHECKING, BinaryIO

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import get_settings

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


@lru_cache
def _client() -> "S3Client":
    settings = get_settings()
    client = boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key.get_secret_value(),
        region_name=settings.s3_region,
        config=Config(
            s3={"addressing_style": "path"},
            connect_timeout=5,
            read_timeout=60,
            retries={"max_attempts": 3},
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )
    try:
        client.head_bucket(Bucket=settings.s3_bucket)
    except ClientError as error:
        if error.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
            raise
        client.create_bucket(Bucket=settings.s3_bucket)
    return client


def put(key: str, body: BinaryIO | bytes, content_type: str = "application/octet-stream") -> None:
    _client().put_object(
        Bucket=get_settings().s3_bucket, Key=key, Body=body, ContentType=content_type
    )


def open_stream(key: str):  # type: ignore[no-untyped-def]
    return _client().get_object(Bucket=get_settings().s3_bucket, Key=key)["Body"]


def download(key: str, path: str) -> None:
    _client().download_file(get_settings().s3_bucket, key, path)


def delete_prefix(prefix: str) -> None:
    if prefix.count("/") < 2:
        raise ValueError("Refusing to delete a whole student or everything")
    _delete(prefix)


def delete_student(user_id: uuid.UUID) -> None:
    _delete(f"{uuid.UUID(str(user_id))}/")


def _delete(prefix: str) -> None:
    bucket = get_settings().s3_bucket
    pages = _client().get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix)
    for page in pages:
        for item in page.get("Contents", []):
            _client().delete_object(Bucket=bucket, Key=item["Key"])


def list_keys(prefix: str) -> list[str]:
    pages = (
        _client()
        .get_paginator("list_objects_v2")
        .paginate(Bucket=get_settings().s3_bucket, Prefix=prefix)
    )
    return [item["Key"] for page in pages for item in page.get("Contents", [])]
