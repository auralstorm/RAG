"""Verify the S3 adapter uses public Boto3 multipart operations."""

from urllib.parse import parse_qs, urlsplit

import boto3
from app.adapters.object_storage import S3MultipartObjectStore
from botocore.client import Config
from botocore.stub import Stubber
from mypy_boto3_s3.client import S3Client
from mypy_boto3_s3.type_defs import CompletedMultipartUploadTypeDef


def test_multipart_operations_use_public_s3_api() -> None:
    client: S3Client = boto3.client(  # pyright: ignore[reportUnknownMemberType]
        "s3",
        endpoint_url="http://127.0.0.1:9000",
        aws_access_key_id="test-access",
        aws_secret_access_key="test-secret",
        region_name="us-east-1",
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )
    adapter = S3MultipartObjectStore(client)
    stubber = Stubber(client)
    multipart_upload: CompletedMultipartUploadTypeDef = {"Parts": [{"PartNumber": 1, "ETag": '"part-etag"'}]}
    stubber.add_response(
        "create_multipart_upload",
        {"Bucket": "documents", "Key": "kb/object.txt", "UploadId": "upload-1"},
        {"Bucket": "documents", "Key": "kb/object.txt", "ContentType": "text/plain"},
    )
    stubber.add_response(
        "list_parts",
        {
            "Bucket": "documents",
            "Key": "kb/object.txt",
            "UploadId": "upload-1",
            "Parts": [{"PartNumber": 1, "ETag": '"part-etag"', "Size": 5}],
            "IsTruncated": False,
        },
        {"Bucket": "documents", "Key": "kb/object.txt", "UploadId": "upload-1", "MaxParts": 1000},
    )
    stubber.add_response(
        "complete_multipart_upload",
        {"Bucket": "documents", "Key": "kb/object.txt", "ETag": '"complete"'},
        {
            "Bucket": "documents",
            "Key": "kb/object.txt",
            "UploadId": "upload-1",
            "MultipartUpload": multipart_upload,
        },
    )
    stubber.add_response(
        "abort_multipart_upload",
        {},
        {"Bucket": "documents", "Key": "kb/object.txt", "UploadId": "upload-1"},
    )

    try:
        with stubber:
            upload_id = adapter.create_multipart_upload("documents", "kb/object.txt", "text/plain")
            assert upload_id == "upload-1"
            assert adapter.list_uploaded_parts("documents", "kb/object.txt", upload_id) == ((1, '"part-etag"', 5),)
            presigned_url = adapter.presign_upload_part("documents", "kb/object.txt", upload_id, 1, expires_seconds=300)
            query = parse_qs(urlsplit(presigned_url).query)
            assert query["uploadId"] == [upload_id]
            assert query["partNumber"] == ["1"]
            adapter.complete_multipart_upload("documents", "kb/object.txt", upload_id, [(1, '"part-etag"')])
            adapter.abort_multipart_upload("documents", "kb/object.txt", upload_id)
            stubber.assert_no_pending_responses()
    finally:
        client.close()
