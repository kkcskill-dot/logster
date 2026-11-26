"""명령줄 진입점.

  python -m logster run <회의 링크>        참석 → 전사 → 요약까지 한 번에
  python -m logster record <회의 링크>     참석해서 기록만
  python -m logster transcribe <기록 폴더>  녹음 전사만
  python -m logster summarize <기록 폴더>   요약만
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path


def _record(args) -> Path:
    from .bot import BotConfig, record_meeting

    out = Path(args.out) / time.strftime("%Y%m%d-%H%M%S")
    cfg = BotConfig(
        meeting_url=args.url,
        out_dir=out,
        display_name=args.name,
        lobby_timeout=args.lobby_timeout,
        max_duration=args.max_minutes * 60,
        screenshot_interval=args.interval,
    )
    meta = record_meeting(cfg)
    print(f"[logster] 기록 종료 ({meta['ended_by']}, {meta['duration_seconds']}초)")
    return out


def _transcribe(run_dir: Path, args) -> None:
    from .transcribe import transcribe

    print("[logster] 전사 중…", flush=True)
    text = transcribe(run_dir / "audio.ogg", model_name=args.whisper_model, language=args.language)
    (run_dir / "transcript.txt").write_text(text)
    print(f"[logster] 전사 완료 → {run_dir / 'transcript.txt'}")


def _summarize(run_dir: Path) -> None:
    from .summarize import summarize

    transcript = (run_dir / "transcript.txt").read_text()
    slides = sorted((run_dir / "slides").glob("*.jpg"))
    if not transcript.strip() and not slides:
        sys.exit("[logster] 전사문과 화면 캡처가 모두 비어 있어 요약할 내용이 없습니다.")
    print("[logster] 요약 중…", flush=True)
    (run_dir / "summary.md").write_text(summarize(transcript, slides))
    print(f"[logster] 요약 완료 → {run_dir / 'summary.md'}")


def main() -> None:
    from .transcribe import DEFAULT_MODEL

    parser = argparse.ArgumentParser(prog="logster", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    def add_record_args(p):
        p.add_argument("url", help="Teams 회의/웨비나 참가 링크")
        p.add_argument("--name", default="AI 회의 기록 봇 (Logster)", help="회의에 표시될 이름")
        p.add_argument("--out", default="runs", help="기록을 저장할 상위 폴더")
        p.add_argument("--lobby-timeout", type=float, default=600, help="로비 대기 한도(초)")
        p.add_argument("--max-minutes", type=float, default=240, help="최대 기록 시간(분)")
        p.add_argument("--interval", type=float, default=5, help="화면 캡처 간격(초)")

    def add_stt_args(p):
        p.add_argument("--whisper-model", default=DEFAULT_MODEL)
        p.add_argument("--language", default=None, help='음성 언어 코드(예: "ko"). 생략하면 자동 감지')

    p_run = sub.add_parser("run", help="참석 → 전사 → 요약")
    add_record_args(p_run)
    add_stt_args(p_run)
    add_record_args(sub.add_parser("record", help="참석해서 기록만"))
    p_tr = sub.add_parser("transcribe", help="기록 폴더의 녹음을 전사")
    p_tr.add_argument("run_dir", type=Path)
    add_stt_args(p_tr)
    sub.add_parser("summarize", help="기록 폴더를 요약").add_argument("run_dir", type=Path)

    args = parser.parse_args()
    if args.cmd == "record":
        _record(args)
    elif args.cmd == "transcribe":
        _transcribe(args.run_dir, args)
    elif args.cmd == "summarize":
        _summarize(args.run_dir)
    else:
        run_dir = _record(args)
        _transcribe(run_dir, args)
        _summarize(run_dir)


if __name__ == "__main__":
    main()
