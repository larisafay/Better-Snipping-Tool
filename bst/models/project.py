"""Native .bstproject persistence and multi-format image export (PNG, JPG, BMP, WebP)."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage


PROJECT_FORMAT_ID = "BetterSnippingToolProject"
PROJECT_FORMAT_VERSION = 1


def qimage_to_png_bytes(image: QImage) -> bytes:
    """Encode a QImage to lossless PNG bytes."""
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf, "PNG")
    data = bytes(buf.data())
    buf.close()
    return data


def png_bytes_to_qimage(data: bytes) -> QImage:
    """Decode PNG bytes into an ARGB32 QImage."""
    img = QImage()
    img.loadFromData(data, "PNG")
    return img.convertToFormat(QImage.Format.Format_ARGB32)


def save_project(filepath: str, base_image: QImage, annotations: List[Dict[str, Any]]) -> None:
    """Save the base screenshot and all editable vector/text annotations to a .bstproject file."""
    if base_image.isNull():
        raise ValueError("Cannot save project without a base image.")

    png_b64 = base64.b64encode(qimage_to_png_bytes(base_image)).decode("ascii")
    payload = {
        "format": PROJECT_FORMAT_ID,
        "version": PROJECT_FORMAT_VERSION,
        "image_width": base_image.width(),
        "image_height": base_image.height(),
        "base_image_png_b64": png_b64,
        "annotations": annotations,
    }
    Path(filepath).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def load_project(filepath: str) -> Tuple[QImage, List[Dict[str, Any]]]:
    """Load a .bstproject file and return (base_image, annotations_list)."""
    raw = Path(filepath).read_text(encoding="utf-8")
    payload = json.loads(raw)
    if payload.get("format") != PROJECT_FORMAT_ID:
        raise ValueError("Not a valid Better-Snipping-Tool project file.")

    png_bytes = base64.b64decode(payload["base_image_png_b64"])
    base_image = png_bytes_to_qimage(png_bytes)
    if base_image.isNull():
        raise ValueError("Failed to decode embedded base image.")
    annotations = list(payload.get("annotations", []))
    return base_image, annotations


def export_image(filepath: str, image: QImage, jpg_quality: int = 94) -> None:
    """Export a flattened QImage to PNG, JPG, BMP, or WebP via Pillow for full format reliability."""
    if image.isNull():
        raise ValueError("Cannot export an empty image.")

    png_bytes = qimage_to_png_bytes(image)
    pil_img = Image.open(io.BytesIO(png_bytes)).convert("RGBA")

    ext = Path(filepath).suffix.lower()
    if ext in (".jpg", ".jpeg"):
        bg = Image.new("RGB", pil_img.size, (255, 255, 255))
        bg.paste(pil_img, mask=pil_img.split()[3])
        bg.save(filepath, format="JPEG", quality=jpg_quality, subsampling=0)
    elif ext == ".bmp":
        bg = Image.new("RGB", pil_img.size, (255, 255, 255))
        bg.paste(pil_img, mask=pil_img.split()[3])
        bg.save(filepath, format="BMP")
    elif ext == ".webp":
        pil_img.save(filepath, format="WEBP", quality=92)
    else:
        pil_img.save(filepath, format="PNG")
