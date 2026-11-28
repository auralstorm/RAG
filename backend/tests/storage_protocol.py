"""Real S3 compatibility checks used by the disposable infrastructure acceptance."""

import asyncio
import hashlib
from urllib.parse import urlsplit, urlunsplit

import httpx2
from app.core.config import Settings
from mypy_boto3_s3.client import S3Client
from mypy_boto3_s3.type_defs import CompletedMultipartUploadTypeDef, CompletedPartTypeDef


async def verify_storage_protocol(store: S3Client, settings: Settings, marker: str) -> None:
    """Check metadata, multipart integrity, presigning and unauthorized requests."""
    bucket = settings.object_storage_bucket
    admin_origin = settings.auth_admin_origins[0]
    object_name = f"p0-verify/{marker}-multipart.bin"
    # Use the S3 multipart API explicitly so the integration check covers completion.
    payload = b"rustfs-s3-compatibility\n" * 300_000
    digest = hashlib.sha256(payload).hexdigest()
    initiated = await asyncio.to_thread(
        store.create_multipart_upload,
        Bucket=bucket,
        Key=object_name,
        ContentType="application/octet-stream",
        Metadata={"sha256": digest},
    )
    upload_id = initiated["UploadId"]
    parts: list[CompletedPartTypeDef] = []
    async with httpx2.AsyncClient(trust_env=False, timeout=10) as multipart_http:
        preflight = await multipart_http.options(
            f"http://{settings.object_storage_endpoint}/{bucket}/{object_name}",
            headers={
                "Origin": admin_origin,
                "Access-Control-Request-Method": "PUT",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        assert preflight.status_code in {200, 204}
        assert preflight.headers.get("access-control-allow-origin") == admin_origin
        assert "PUT" in preflight.headers.get("access-control-allow-methods", "")
        for part_number, offset in enumerate(range(0, len(payload), 5 * 1024 * 1024), start=1):
            part = payload[offset : offset + 5 * 1024 * 1024]
            if part_number == 1:
                part_url = await asyncio.to_thread(
                    store.generate_presigned_url,
                    "upload_part",
                    Params={
                        "Bucket": bucket,
                        "Key": object_name,
                        "UploadId": upload_id,
                        "PartNumber": part_number,
                    },
                    ExpiresIn=60,
                )
                response = await multipart_http.put(
                    part_url,
                    headers={"Origin": admin_origin, "Content-Type": "application/octet-stream"},
                    content=part,
                )
                response.raise_for_status()
                assert response.headers.get("access-control-allow-origin") == admin_origin
                etag = response.headers["etag"]
            else:
                result = await asyncio.to_thread(
                    store.upload_part,
                    Bucket=bucket,
                    Key=object_name,
                    UploadId=upload_id,
                    PartNumber=part_number,
                    Body=part,
                )
                etag = result["ETag"]
            parts.append({"PartNumber": part_number, "ETag": etag})
    multipart_upload: CompletedMultipartUploadTypeDef = {"Parts": parts}
    await asyncio.to_thread(
        store.complete_multipart_upload,
        Bucket=bucket,
        Key=object_name,
        UploadId=upload_id,
        MultipartUpload=multipart_upload,
    )
    metadata = await asyncio.to_thread(store.head_object, Bucket=bucket, Key=object_name)
    assert metadata["ContentLength"] == len(payload)
    assert metadata["ContentType"] == "application/octet-stream"
    assert metadata["Metadata"]["sha256"] == digest
    response = await asyncio.to_thread(store.get_object, Bucket=bucket, Key=object_name)
    try:
        assert hashlib.sha256(response["Body"].read()).hexdigest() == digest
    finally:
        response["Body"].close()

    upload_key = f"p0-verify/{marker}-presigned.txt"
    upload_url = await asyncio.to_thread(
        store.generate_presigned_url,
        "put_object",
        Params={"Bucket": bucket, "Key": upload_key},
        ExpiresIn=60,
    )
    download_url = await asyncio.to_thread(
        store.generate_presigned_url,
        "get_object",
        Params={"Bucket": bucket, "Key": upload_key},
        ExpiresIn=60,
    )
    async with httpx2.AsyncClient(trust_env=False, timeout=10) as http:
        uploaded = await http.put(upload_url, content=marker.encode())
        assert uploaded.status_code == 200
        downloaded = await http.get(download_url)
        assert downloaded.status_code == 200
        assert downloaded.content == marker.encode()
        split = urlsplit(download_url)
        tampered = urlunsplit(split._replace(path=split.path + "-other-key"))
        assert (await http.get(tampered)).status_code == 403
        assert (await http.get(f"http://{settings.object_storage_endpoint}/{bucket}/{upload_key}")).status_code == 403
        assert (await http.get(upload_url)).status_code == 403
        injected = await http.put(
            upload_url, headers={"x-amz-copy-source": f"/{bucket}/{object_name}"}, content=b"injected"
        )
        assert injected.status_code == 403
        assert (await http.get(download_url)).content == marker.encode()
        await asyncio.to_thread(store.delete_object, Bucket=bucket, Key=upload_key)
        assert (await http.get(download_url)).status_code == 404
    await asyncio.to_thread(store.delete_object, Bucket=bucket, Key=object_name)
    empty_key = f"p0-verify/{marker}-empty"
    await asyncio.to_thread(store.put_object, Bucket=bucket, Key=empty_key, Body=b"")
    assert (await asyncio.to_thread(store.head_object, Bucket=bucket, Key=empty_key))["ContentLength"] == 0
    await asyncio.to_thread(store.delete_object, Bucket=bucket, Key=empty_key)
