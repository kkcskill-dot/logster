import io
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from logster.slides import SlideCollector, format_offset
from logster.summarize import build_content, select_slides
from logster.transcribe import format_transcript


def _png(color) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (320, 180), color).save(buf, "PNG")
    return buf.getvalue()


def test_format_offset():
    assert format_offset(3725.9) == "01:02:05"


def test_slide_collector_keeps_only_changed_scenes(tmp_path):
    c = SlideCollector(tmp_path)
    assert c.offer(_png("white"), 0) is not None
    assert c.offer(_png("white"), 5) is None
    assert c.offer(_png("navy"), 65) is not None
    assert [p.name for p in c.saved] == ["00-00-00.jpg", "00-01-05.jpg"]


def test_format_transcript_skips_blank_segments():
    assert format_transcript([(0, " 안녕하세요 "), (4, "  "), (61, "시작합니다")]) == (
        "[00:00:00] 안녕하세요\n[00:01:01] 시작합니다"
    )


def test_select_slides_samples_evenly():
    slides = [Path(f"{i}.jpg") for i in range(200)]
    picked = select_slides(slides, limit=50)
    assert len(picked) == 50 and picked[0] == slides[0] and picked[-1] == slides[196]
    assert select_slides(slides[:10], limit=50) == slides[:10]


def test_build_content_orders_slides_then_transcript(tmp_path):
    c = SlideCollector(tmp_path)
    c.offer(_png("white"), 90)
    content = build_content("[00:00:01] 테스트", c.saved)
    assert [b["type"] for b in content] == ["text", "image", "text", "text"]
    assert content[0]["text"] == "화면 캡처 [00:01:30]"
    assert "[00:00:01] 테스트" in content[2]["text"]


@pytest.mark.skipif(
    not (os.environ.get("DISPLAY") and shutil.which("pactl")
         and subprocess.run(["pactl", "info"], capture_output=True).returncode == 0),
    reason="Xvfb와 PulseAudio가 필요합니다 (scripts/with-av.sh pytest 로 실행)",
)
def test_bot_records_fake_meeting(tmp_path):
    """가짜 회의 페이지에 참석해 오디오와 화면이 실제로 기록되는지 확인한다."""
    from logster.bot import BotConfig, record_meeting

    url = (Path(__file__).parent / "fake_meeting.html").as_uri()
    meta = record_meeting(BotConfig(meeting_url=url, out_dir=tmp_path, screenshot_interval=1,
                                    display_name="테스트 봇", lobby_timeout=20))

    assert meta["ended_by"] == "meeting_ended"
    assert len(meta["slides"]) == 3

    # 녹음에 440Hz 톤이 들어 있어야 한다 (무음이면 평균 음량이 매우 낮다).
    out = subprocess.run(
        ["ffmpeg", "-i", str(tmp_path / "audio.ogg"), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True, text=True,
    ).stderr
    mean_db = float(out.split("mean_volume:")[1].split("dB")[0])
    assert mean_db > -40, out
