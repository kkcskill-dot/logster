"""전사문과 화면 캡처를 Claude에 넣어 회의 요약을 만든다."""

from __future__ import annotations

import base64
import os
from pathlib import Path

import anthropic

MODEL = os.environ.get("LOGSTER_CLAUDE_MODEL", "claude-opus-5-5")
MAX_SLIDES = 80  # 한 번의 요청에 넣는 이미지 수 상한

SYSTEM = """\
당신은 회의 기록 담당자입니다. 회의에 참석하지 못한 동료가 이 요약만 읽고도 \
무슨 이야기가 오갔고 무엇이 정해졌는지 알 수 있어야 합니다.

입력으로 화면 캡처(회의 시작 기준 경과 시간이 붙어 있음)와 음성 전사문을 받습니다. \
전사문은 자동 음성 인식 결과라 고유명사나 숫자가 틀릴 수 있으니, 화면에 보이는 표기와 \
다르면 화면 쪽을 따르세요. 화면 캡처에는 회의 도구의 버튼이나 참석자 목록 같은 UI도 \
함께 찍혀 있는데, 공유된 자료의 내용만 다루면 됩니다.

기록에 없는 내용은 지어내지 말고, 담당자나 기한이 언급되지 않았다면 '미정'이라고 적으세요.

아래 구성의 마크다운으로, 한국어로 작성하세요.

# (회의 주제를 한 줄로)
## 한눈에 보기 — 3~5문장
## 주요 내용 — 주제별로 묶고, 근거가 된 시각을 [HH:MM:SS]로 표기
## 결정 사항
## 액션 아이템 — 할 일 / 담당자 / 기한
## 공유 자료 요점 — 화면에 나온 수치, 일정, 도표의 핵심
## 미해결 질문
"""


def select_slides(slides: list[Path], limit: int = MAX_SLIDES) -> list[Path]:
    """장면이 상한보다 많으면 전 구간에서 고르게 뽑는다."""
    if len(slides) <= limit:
        return slides
    step = len(slides) / limit
    return [slides[int(i * step)] for i in range(limit)]


def build_content(transcript: str, slides: list[Path]) -> list[dict]:
    content: list[dict] = []
    for path in slides:
        offset = path.stem.replace("-", ":")
        content.append({"type": "text", "text": f"화면 캡처 [{offset}]"})
        content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/jpeg",
                "data": base64.standard_b64encode(path.read_bytes()).decode(),
            },
        })
    content.append({"type": "text", "text": f"<transcript>\n{transcript}\n</transcript>"})
    content.append({"type": "text", "text": "위 기록을 바탕으로 회의 요약을 작성해 주세요."})
    return content


def summarize(transcript: str, slides: list[Path], client: anthropic.Anthropic | None = None) -> str:
    client = client or anthropic.Anthropic()
    chosen = select_slides(sorted(slides))
    if len(chosen) < len(slides):
        print(f"[logster] 장면 {len(slides)}개 중 {len(chosen)}개만 요약에 사용합니다.", flush=True)

    with client.beta.messages.stream(
        model=MODEL,
        max_tokens=32000,
        system=SYSTEM,
        output_config={"effort": "high"},
        # 안전 분류기가 요청을 거절하면 서버가 대체 모델로 같은 요청을 다시 실행한다.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{"role": "user", "content": build_content(transcript, chosen)}],
    ) as stream:
        message = stream.get_final_message()

    if message.stop_reason == "refusal":
        raise RuntimeError("모델이 요약 요청을 거절했습니다.")
    text = "".join(b.text for b in message.content if b.type == "text")
    if message.stop_reason == "max_tokens":
        text += "\n\n> ⚠️ 출력 길이 한도에 걸려 요약이 중간에 끊겼습니다."
    return text
