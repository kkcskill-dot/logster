"""Teams 웹 클라이언트에 게스트로 참석해 오디오와 화면을 기록한다.

오디오는 Chromium이 PulseAudio 가상 싱크로 내보낸 소리를 ffmpeg로 녹음하고,
화면은 주기적으로 스크린샷을 찍어 바뀐 장면만 저장한다.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeout, sync_playwright

from .slides import SlideCollector

# Teams 웹 UI 셀렉터. Teams가 UI를 바꾸면 여기만 고치면 된다.
# 각 항목은 앞에서부터 순서대로 시도한다.
SELECTORS: dict[str, list[str]] = {
    "continue_in_browser": [
        '[data-tid="joinOnWeb"]',
        'button:has-text("Continue on this browser")',
        'button:has-text("Join on the web instead")',
    ],
    "name_input": [
        '[data-tid="prejoin-display-name-input"]',
        'input[placeholder*="name" i]',
    ],
    "mic_toggle": ['[data-tid="toggle-mute"]', '[aria-label*="Mic" i][role="switch"]'],
    "camera_toggle": ['[data-tid="toggle-video"]', '[aria-label*="Camera" i][role="switch"]'],
    "join_button": [
        '[data-tid="prejoin-join-button"]',
        'button:has-text("Join now")',
    ],
    "hangup": [
        "#hangup-button",
        '[data-tid="hangup-main-btn"]',
        'button[aria-label*="Leave" i]',
    ],
}


@dataclass
class BotConfig:
    meeting_url: str
    out_dir: Path
    display_name: str = "AI 회의 기록 봇 (Logster)"
    pulse_source: str = os.environ.get("LOGSTER_PULSE_SOURCE", "logster.monitor")
    chromium_path: str | None = os.environ.get("LOGSTER_CHROMIUM_PATH")
    screenshot_interval: float = 5.0
    lobby_timeout: float = 600.0  # 로비에서 승인을 기다리는 최대 시간(초)
    max_duration: float = 4 * 3600.0  # 회의 최대 기록 시간(초)
    record_audio: bool = True


class JoinError(RuntimeError):
    pass


def _first_visible(page: Page, key: str, timeout: float = 0):
    """SELECTORS[key] 중 화면에 보이는 첫 요소를 돌려준다. 없으면 None."""
    deadline = time.monotonic() + timeout
    while True:
        for sel in SELECTORS[key]:
            loc = page.locator(sel).first
            try:
                if loc.is_visible():
                    return loc
            except Exception:
                pass
        if time.monotonic() >= deadline:
            return None
        page.wait_for_timeout(500)


def _make_fake_media(out_dir: Path) -> tuple[Path, Path]:
    """봇의 마이크/카메라로 쓸 무음 오디오와 검은 화면 파일을 만든다.

    참가 전 화면에서 끄기에 실패하더라도 다른 참석자에게 아무것도 송출되지 않게 한다.
    """
    wav, y4m = out_dir / ".silence.wav", out_dir / ".black.y4m"
    quiet = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi"]
    subprocess.run(quiet + ["-i", "anullsrc=r=48000:cl=mono", "-t", "2", str(wav)], check=True)
    subprocess.run(
        quiet + ["-i", "color=black:s=320x240:r=5", "-t", "1", "-pix_fmt", "yuv420p", str(y4m)],
        check=True,
    )
    return wav, y4m


def _turn_off(page: Page, key: str) -> None:
    toggle = _first_visible(page, key)
    if toggle is None:
        return
    try:
        state = toggle.get_attribute("aria-checked") or toggle.get_attribute("aria-pressed")
        if state == "true":
            toggle.click()
    except Exception:
        pass


def _join(page: Page, cfg: BotConfig) -> None:
    page.goto(cfg.meeting_url, wait_until="domcontentloaded", timeout=60_000)

    # "앱으로 열기 / 브라우저에서 계속" 안내 화면은 나올 때만 넘긴다.
    cont = _first_visible(page, "continue_in_browser", timeout=15)
    if cont is not None:
        cont.click()

    name = _first_visible(page, "name_input", timeout=60)
    if name is None:
        raise JoinError(
            "참가 전 화면의 이름 입력란을 찾지 못했습니다. "
            "로그인이 필요한 회의이거나 Teams UI가 바뀌었을 수 있습니다."
        )
    name.fill(cfg.display_name)
    _turn_off(page, "mic_toggle")
    _turn_off(page, "camera_toggle")

    join = _first_visible(page, "join_button", timeout=10)
    if join is None:
        raise JoinError("참가 버튼을 찾지 못했습니다.")
    join.click()

    # 통화 종료 버튼이 보이면 입장한 것이다. 그 전까지는 로비 대기로 본다.
    if _first_visible(page, "hangup", timeout=cfg.lobby_timeout) is None:
        raise JoinError(f"{int(cfg.lobby_timeout)}초 안에 회의에 입장하지 못했습니다(로비 미승인).")


def _start_audio(cfg: BotConfig, path: Path) -> subprocess.Popen:
    return subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "pulse", "-i", cfg.pulse_source,
         "-ac", "1", "-ar", "16000", "-c:a", "libopus", "-b:a", "32k", str(path)],
        stdin=subprocess.DEVNULL,
    )


def _stop_audio(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.send_signal(signal.SIGINT)  # SIGINT여야 ffmpeg가 파일을 정상 마감한다.
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()


def record_meeting(cfg: BotConfig) -> dict:
    """회의에 참석해 끝날 때까지 기록하고, 결과 메타데이터를 돌려준다."""
    out = cfg.out_dir
    out.mkdir(parents=True, exist_ok=True)
    audio_path = out / "audio.ogg"
    slides = SlideCollector(out / "slides")
    wav, y4m = _make_fake_media(out)

    stop = False

    def _on_signal(*_):
        nonlocal stop
        stop = True

    old_int = signal.signal(signal.SIGINT, _on_signal)
    old_term = signal.signal(signal.SIGTERM, _on_signal)

    audio_proc = None
    ended_by = "meeting_ended"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=False,  # 오디오를 실제로 재생해야 하므로 (Xvfb 위에서) 창을 띄운다.
            executable_path=cfg.chromium_path,
            args=[
                "--autoplay-policy=no-user-gesture-required",
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-audio-capture={wav}",
                f"--use-file-for-fake-video-capture={y4m}",
                "--disable-notifications",
                "--window-size=1280,720",
            ],
        )
        context = browser.new_context(viewport={"width": 1280, "height": 720}, locale="en-US")
        page = context.new_page()
        try:
            _join(page, cfg)
            started = time.time()
            if cfg.record_audio:
                audio_proc = _start_audio(cfg, audio_path)
            print(f"[logster] 입장 완료. 기록 시작 → {out}", flush=True)

            missing = 0
            while not stop:
                elapsed = time.time() - started
                if elapsed >= cfg.max_duration:
                    ended_by = "max_duration"
                    break
                if audio_proc is not None and audio_proc.poll() is not None:
                    raise RuntimeError("오디오 녹음(ffmpeg)이 중단되었습니다. PulseAudio 설정을 확인하세요.")
                # 종료 버튼이 연속으로 안 보이면 회의가 끝났거나 내보내진 것이다.
                missing = 0 if _first_visible(page, "hangup") is not None else missing + 1
                if missing >= 3:
                    break
                if missing == 0:  # 회의 화면일 때만 캡처한다 (종료 안내 화면 제외).
                    try:
                        saved = slides.offer(page.screenshot(type="png"), elapsed)
                        if saved:
                            print(f"[logster] 새 장면 저장: {saved.name}", flush=True)
                    except PlaywrightTimeout:
                        pass
                page.wait_for_timeout(int(cfg.screenshot_interval * 1000))
            if stop:
                ended_by = "interrupted"
                hang = _first_visible(page, "hangup")
                if hang is not None:
                    hang.click()
        except JoinError:
            page.screenshot(path=str(out / "join_failed.png"))
            raise
        finally:
            if audio_proc is not None:
                _stop_audio(audio_proc)
            browser.close()
            signal.signal(signal.SIGINT, old_int)
            signal.signal(signal.SIGTERM, old_term)
            wav.unlink(missing_ok=True)
            y4m.unlink(missing_ok=True)

    meta = {
        "meeting_url": cfg.meeting_url,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(started)),
        "duration_seconds": round(time.time() - started),
        "ended_by": ended_by,
        "audio": audio_path.name if cfg.record_audio else None,
        "slides": [p.name for p in slides.saved],
    }
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    return meta
