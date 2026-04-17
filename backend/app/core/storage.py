# app/core/storage.py

from __future__ import annotations

from typing import BinaryIO
from io import BytesIO

import boto3
from botocore.client import Config

from app.core.config import settings

# from minio import Minio


# 共通の S3 クライアントを 1 つだけ作って使い回す
_s3_client = boto3.client(
    "s3",
    endpoint_url=settings.S3_ENDPOINT,          # MinIO / Supabase のURL
    aws_access_key_id=settings.S3_ACCESS_KEY,
    aws_secret_access_key=settings.S3_SECRET_KEY,
    region_name=getattr(settings, "S3_REGION", "us-east-1"),  # ★無ければデフォルト
    config=Config(signature_version="s3v4"),    # presigned URL 用
)

_BUCKET = settings.S3_BUCKET


def upload_fileobj(fileobj: BinaryIO, key: str, content_type: str | None = None) -> str:
    """
    Upload a file-like object to S3-compatible storage.
    """
    extra_args: dict = {}
    if content_type:
        extra_args["ContentType"] = content_type

    _s3_client.upload_fileobj(
        Fileobj=fileobj,
        Bucket=_BUCKET,
        Key=key,
        ExtraArgs=extra_args or None,
    )
    return key


def generate_presigned_url(key: str, expires_in: int = 3600) -> str:
    """
    Generate a presigned URL to download an object.
    """
    url = _s3_client.generate_presigned_url(
        ClientMethod="get_object",
        Params={"Bucket": _BUCKET, "Key": key},
        ExpiresIn=expires_in,
    )
    return url


# ★★★ ここから新しく追加する関数 ★★★

def download_fileobj(key: str) -> BytesIO:
    """
    S3互換ストレージ上のオブジェクトを BytesIO として取得する。

    pandas.read_csv() などの入力として使えるようにするため、
    メモリ上のファイルオブジェクト（BytesIO）を返す。
    """
    response = _s3_client.get_object(Bucket=_BUCKET, Key=key)
    body = response["Body"].read()

    buf = BytesIO(body)
    buf.seek(0)
    return buf
