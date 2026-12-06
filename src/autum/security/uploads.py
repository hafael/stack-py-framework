from io import BytesIO
from typing import Optional
import uuid

from fastapi import HTTPException, UploadFile
from PIL import Image

from ..i18n import t

ALLOWED_FORMATS = {"PNG", "JPEG", "JPG"}
MAX_IMAGE_PIXELS = 25_000_000  # 25 megapixels (anti-decompression bomb)
CHUNK_SIZE = 64 * 1024

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


async def _read_limited(file: UploadFile, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=400,
                detail=t("validation.file_max_size", max_size_mb=max_bytes // (1024 * 1024)),
            )
        chunks.append(chunk)
    return b"".join(chunks)


async def validate_image_file(
    file: UploadFile,
    max_size_mb: int = 5,
    min_width: Optional[int] = None,
    min_height: Optional[int] = None,
    target_ratio: Optional[float] = None,
    ratio_tolerance: float = 0.1,
) -> bytes:
    """Validate uploaded image magic bytes, size, dimensions, and strip EXIF metadata."""
    max_size = max_size_mb * 1024 * 1024
    content = await _read_limited(file, max_size)

    try:
        with Image.open(BytesIO(content)) as probe:
            img_format = (probe.format or "").upper()
            if img_format not in ALLOWED_FORMATS:
                raise HTTPException(
                    status_code=400, detail=t("validation.invalid_image_format")
                )
            probe.verify()

        with Image.open(BytesIO(content)) as img:
            width, height = img.size

            if min_width and width < min_width:
                raise HTTPException(
                    status_code=400,
                    detail=t(
                        "validation.image_min_width", min_width=min_width, width=width
                    ),
                )
            if min_height and height < min_height:
                raise HTTPException(
                    status_code=400,
                    detail=t(
                        "validation.image_min_height",
                        min_height=min_height,
                        height=height,
                    ),
                )

            if target_ratio:
                current_ratio = width / height
                if abs(current_ratio - target_ratio) > ratio_tolerance:
                    ratio_desc = (
                        t("validation.ratio_horizontal")
                        if target_ratio > 1
                        else t("validation.ratio_square")
                    )
                    raise HTTPException(
                        status_code=400,
                        detail=t(
                            "validation.image_aspect_ratio",
                            ratio_desc=ratio_desc,
                            target_ratio=target_ratio,
                            current_ratio=f"{current_ratio:.2f}",
                        ),
                    )

            out = BytesIO()
            save_format = "PNG" if img_format == "PNG" else "JPEG"
            clean_img = img
            if save_format == "JPEG" and img.mode not in ("RGB", "L"):
                clean_img = img.convert("RGB")
            clean_img.save(out, format=save_format)
            return out.getvalue()

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail=t("validation.invalid_image_file"))


def get_secure_filename(original_filename: str, extension: str) -> str:
    """Generate a unique UUID-based filename to prevent path traversal."""
    return f"{uuid.uuid4()}.{extension}"
