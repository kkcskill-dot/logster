"""녹음 파일을 faster-whisper로 전사한다 (로컬 실행, API 키 불필요)."""

from __future__ import annotations

import os
from pathlib import Path

from .slides import format_offset

DEFAULT_MODEL = os.environ.get("LOGSTER_WHISPER_MODEL", "large-v3-turbo")


def format_transcript(segments: list[tuple[float, str]]) -> str:
    return "\n".join(f"[{format_offset(start)}] {text.strip()}" for start, text in segments if text.strip())


def transcribe(audio_path: Path, model_name: str = DEFAULT_MODEL, language: str | None = None) -> str:
    """오디오를 전사해 '[HH:MM:SS] 문장' 형식의 텍스트를 돌려준다.

    language를 생략하면 자동 감지한다. 한국어 회의면 "ko"를 주는 편이 정확하다.
    """
    from faster_whisper import WhisperModel  # 무거운 import라 필요할 때만 불러온다.

    model = WhisperModel(model_name, device="auto", compute_type="auto")
    segments, _info = model.transcribe(str(audio_path), language=language, vad_filter=True)
    return format_transcript([(s.start, s.text) for s in segments])
