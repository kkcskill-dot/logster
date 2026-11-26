"""화면 스크린샷 중 '내용이 바뀐 장면'만 골라 저장한다."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

_THUMB = (64, 36)


def _fingerprint(png_bytes: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png_bytes)).convert("L").resize(_THUMB)


def difference(a: Image.Image, b: Image.Image) -> float:
    """두 지문 이미지의 평균 픽셀 차이 (0~255)."""
    return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]


def format_offset(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


class SlideCollector:
    """직전에 저장한 장면과 충분히 다를 때만 스크린샷을 저장한다."""

    def __init__(self, out_dir: Path, threshold: float = 6.0):
        self.out_dir = out_dir
        self.threshold = threshold
        self._last: Image.Image | None = None
        self.saved: list[Path] = []
        out_dir.mkdir(parents=True, exist_ok=True)

    def offer(self, png_bytes: bytes, offset_seconds: float) -> Path | None:
        fp = _fingerprint(png_bytes)
        if self._last is not None and difference(self._last, fp) < self.threshold:
            return None
        self._last = fp
        # 파일명에 회의 시작 기준 경과 시간을 넣어 전사문과 맞춰 볼 수 있게 한다.
        name = format_offset(offset_seconds).replace(":", "-") + ".jpg"
        path = self.out_dir / name
        Image.open(io.BytesIO(png_bytes)).convert("RGB").save(path, "JPEG", quality=80)
        self.saved.append(path)
        return path
