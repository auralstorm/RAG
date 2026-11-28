"""S3 protocol client lifecycle and document object-storage adapter."""

from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import BinaryIO

import boto3
from boto3.s3.transfer import TransferConfig
from botocore.client import Config
from botocore.exceptions import ClientError
from mypy_boto3_s3.client import S3Client
from mypy_boto3_s3.type_defs import CompletedMultipartUploadTypeDef

from app.core.config import Settings


@dataclass(frozen=True)
class S3ObjectStat:
    """Expose the object metadata needed by document intake."""

    size: int


class S3MultipartObjectStore:
    """Expose only the S3 operations required by versioned document intake."""

    def __init__(self, client: S3Client) -> None:
        self.client = client

    def put_object(
        self,
        bucket_name: str,
        object_name: str,
        data: BinaryIO,
        length: int,
        *,
        content_type: str,
        part_size: int,
    ) -> None:
        if length <= 0:
            raise ValueError("S3 object length must be positive")
        self.client.upload_fileobj(
            data,
            bucket_name,
            object_name,
            ExtraArgs={"ContentType": content_type},
            Config=TransferConfig(
                multipart_threshold=part_size,
                multipart_chunksize=part_size,
                max_concurrency=1,
                use_threads=False,
            ),
        )

    def stat_object(self, bucket_name: str, object_name: str) -> S3ObjectStat:
        response = self.client.head_object(Bucket=bucket_name, Key=object_name)
        return S3ObjectStat(size=response["ContentLength"])

    def remove_object(self, bucket_name: str, object_name: str) -> None:
        self.client.delete_object(Bucket=bucket_name, Key=object_name)

    def create_multipart_upload(self, bucket_name: str, object_name: str, content_type: str) -> str:
        response = self.client.create_multipart_upload(Bucket=bucket_name, Key=object_name, ContentType=content_type)
        upload_id = response.get("UploadId")
        if not upload_id:
            raise RuntimeError("S3 multipart initiation omitted its upload ID")
        return upload_id

    def presign_upload_part(
        self,
        bucket_name: str,
        object_name: str,
        upload_id: str,
        part_number: int,
        *,
        expires_seconds: int,
    ) -> str:
        return self.client.generate_presigned_url(
            "upload_part",
            Params={
                "Bucket": bucket_name,
                "Key": object_name,
                "UploadId": upload_id,
                "PartNumber": part_number,
            },
            ExpiresIn=expires_seconds,
        )

    def complete_multipart_upload(
        self,
        bucket_name: str,
        object_name: str,
        upload_id: str,
        parts: list[tuple[int, str]],
    ) -> None:
        multipart_upload: CompletedMultipartUploadTypeDef = {
            "Parts": [
                {
                    "PartNumber": part_number,
                    "ETag": etag if etag.startswith('"') and etag.endswith('"') else f'"{etag}"',
                }
                for part_number, etag in parts
            ]
        }
        self.client.complete_multipart_upload(
            Bucket=bucket_name,
            Key=object_name,
            UploadId=upload_id,
            MultipartUpload=multipart_upload,
        )

    def list_uploaded_parts(
        self, bucket_name: str, object_name: str, upload_id: str
    ) -> tuple[tuple[int, str, int], ...]:
        marker: int | None = None
        parts: list[tuple[int, str, int]] = []
        while True:
            if marker is None:
                result = self.client.list_parts(Bucket=bucket_name, Key=object_name, UploadId=upload_id, MaxParts=1000)
            else:
                result = self.client.list_parts(
                    Bucket=bucket_name,
                    Key=object_name,
                    UploadId=upload_id,
                    MaxParts=1000,
                    PartNumberMarker=marker,
                )
            for part in result.get("Parts", []):
                part_number = part.get("PartNumber")
                etag = part.get("ETag")
                size = part.get("Size")
                if part_number is not None and etag is not None and size is not None:
                    parts.append((part_number, etag, size))
            if not result.get("IsTruncated", False):
                return tuple(parts)
            marker = result["NextPartNumberMarker"]

    def abort_multipart_upload(self, bucket_name: str, object_name: str, upload_id: str) -> None:
        self.client.abort_multipart_upload(Bucket=bucket_name, Key=object_name, UploadId=upload_id)

    def stat_object_if_exists(self, bucket_name: str, object_name: str) -> S3ObjectStat | None:
        try:
            return self.stat_object(bucket_name, object_name)
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code")
            if code in {"404", "NoSuchKey", "NoSuchObject", "NotFound"}:
                return None
            raise

    def read_object_chunks(self, bucket_name: str, object_name: str, *, chunk_size: int) -> Iterator[bytes]:
        response = self.client.get_object(Bucket=bucket_name, Key=object_name)
        body = response["Body"]
        try:
            while chunk := body.read(chunk_size):
                yield chunk
        finally:
            body.close()


@contextmanager
def open_s3_client(settings: Settings) -> Generator[S3Client]:
    """Open a bounded local S3 client and release its pool even on failure."""
    client: S3Client = boto3.client(  # pyright: ignore[reportUnknownMemberType]
        "s3",
        endpoint_url=f"http://{settings.object_storage_endpoint}",
        aws_access_key_id=settings.object_storage_access_key.get_secret_value() or None,
        aws_secret_access_key=settings.object_storage_secret_key.get_secret_value() or None,
        region_name="us-east-1",
        config=Config(
            connect_timeout=settings.dependency_timeout,
            read_timeout=settings.dependency_timeout,
            retries={"max_attempts": 0},
            signature_version="s3v4",
            s3={"addressing_style": "path"},
        ),
    )
    try:
        yield client
    finally:
        client.close()


@contextmanager
def open_document_object_store(settings: Settings) -> Generator[S3MultipartObjectStore]:
    """Bind a bounded S3 client to the document storage port for one operation."""
    with open_s3_client(settings) as client:
        yield S3MultipartObjectStore(client)
