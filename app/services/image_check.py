"""Basic checks on uploaded reference photos.

Covers file validity, format, resolution and aspect ratio. Face detection and
blur checks are NOT in phase 1, so a photo with no face, or two faces, still
passes. Those checks are planned for phase 3.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field

from PIL import Image, UnidentifiedImageError

MIN_SIDE = 512
MAX_ASPECT_RATIO = 1.8
MAX_BYTES = 15 * 1024 * 1024
ALLOWED_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}


@dataclass
class ImageCheck:
    problems: list[str] = field(default_factory=list)
    # File extension to store the image under, set only when the image is usable.
    fmt: str | None = None


def inspect(data: bytes) -> ImageCheck:
    result = ImageCheck()
    if not data:
        result.problems.append("الملف فارغ")
        return result
    if len(data) > MAX_BYTES:
        result.problems.append("حجم الملف أكبر من 15 ميغابايت")
        return result

    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt = img.format
            width, height = img.size
    except (UnidentifiedImageError, OSError):
        result.problems.append("الملف ليس صورة صالحة")
        return result

    if fmt not in ALLOWED_FORMATS:
        result.problems.append("الصيغة غير مدعومة (JPG أو PNG أو WEBP)")
    if min(width, height) < MIN_SIDE:
        result.problems.append(f"الدقة منخفضة: أقصر ضلع يجب أن يكون {MIN_SIDE} بكسل على الأقل")
    if max(width, height) / min(width, height) > MAX_ASPECT_RATIO:
        result.problems.append("نسبة الأبعاد غير مناسبة لصورة وجه")

    if not result.problems:
        result.fmt = ALLOWED_FORMATS[fmt]
    return result
