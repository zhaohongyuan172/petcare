import io
from pathlib import Path
from uuid import uuid4

import boto3
from django.conf import settings
from django.core import signing
from django.http import FileResponse, Http404
from django.urls import reverse
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework.exceptions import ValidationError

PHOTO_MAX_BYTES = 5 * 1024 * 1024
PHOTO_MAX_PIXELS = 24_000_000
URL_AGE = 300


def bucket():
    return boto3.client("s3", endpoint_url=settings.S3_ENDPOINT, region_name=settings.S3_REGION)


def upload_photo(upload):
    if upload.size > PHOTO_MAX_BYTES:
        raise ValidationError("照片不能超过 5 MB。")
    result = io.BytesIO()
    try:
        with Image.open(upload) as image:
            if image.format not in {"JPEG", "PNG", "WEBP"} or image.width * image.height > PHOTO_MAX_PIXELS:
                raise ValidationError("请选择尺寸合适的 JPG、PNG 或 WebP 图片。")
            photo = ImageOps.exif_transpose(image)
            photo.thumbnail((1800, 1800))
            photo.convert("RGB").save(result, "JPEG", quality=88)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValidationError("无法读取该照片。") from exc
    key = "visits/" + uuid4().hex + ".jpg"
    if settings.S3_BUCKET:
        bucket().put_object(
            Bucket=settings.S3_BUCKET, Key=key, Body=result.getvalue(), ContentType="image/jpeg",
            CacheControl="private, no-store",
        )
    else:
        path = Path(settings.MEDIA_ROOT) / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(result.getvalue())
    return key


def delete_photo(key):
    if settings.S3_BUCKET:
        bucket().delete_object(Bucket=settings.S3_BUCKET, Key=key)
    else:
        (Path(settings.MEDIA_ROOT) / key).unlink(missing_ok=True)


def photo_url(key, request):
    if not key:
        return ""
    if settings.S3_BUCKET:
        return bucket().generate_presigned_url(
            "get_object", Params={"Bucket": settings.S3_BUCKET, "Key": key}, ExpiresIn=URL_AGE,
        )
    signature = signing.dumps(key, salt="visit-photo")
    return request.build_absolute_uri(reverse("local-photo", kwargs={"signature": signature}))


def local_photo(request, signature):
    if not settings.DEBUG or settings.S3_BUCKET:
        raise Http404
    try:
        key = signing.loads(signature, salt="visit-photo", max_age=URL_AGE)
        path = Path(settings.MEDIA_ROOT) / key
        response = FileResponse(path.open("rb"), content_type="image/jpeg")
    except (signing.BadSignature, OSError) as exc:
        raise Http404 from exc
    response["Cache-Control"] = "private, no-store"
    return response
