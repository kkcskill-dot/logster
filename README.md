# Logster

Teams 회의·웨비나에 브라우저 봇으로 참석해 화면과 음성을 기록하고, 끝나면 자동으로 요약합니다.

## 동작 방식

1. **참석** — Playwright가 Chromium으로 Teams 웹 클라이언트에 게스트로 입장합니다. 마이크는 무음, 카메라는 검은 화면으로 고정됩니다.
2. **음성 녹음** — 브라우저 소리를 PulseAudio 가상 스피커로 보내고 ffmpeg가 녹음합니다(`audio.ogg`).
3. **화면 캡처** — 5초마다 스크린샷을 찍어 직전과 달라진 장면만 저장합니다(`slides/HH-MM-SS.jpg`).
4. **전사** — faster-whisper가 로컬에서 음성을 텍스트로 바꿉니다(`transcript.txt`).
5. **요약** — 전사문과 장면 이미지를 Claude에 넣어 요약을 만듭니다(`summary.md`).

## 실행

```bash
docker build -t logster .
docker run --rm -e ANTHROPIC_API_KEY=... -v "$PWD/runs:/app/runs" \
  logster run "<Teams 회의 링크>" --language ko
```

회의가 끝나면 `runs/<날짜-시각>/summary.md`에 결과가 생깁니다. 도중에 멈추려면 `Ctrl+C`를 누르세요. 그때까지의 기록으로 요약합니다.

단계별로 따로 돌릴 수도 있습니다.

```bash
python -m logster record "<링크>"          # 참석해서 기록만
python -m logster transcribe runs/<폴더>   # 전사만
python -m logster summarize runs/<폴더>    # 요약만
```

### 주요 옵션

| 옵션 | 기본값 | 설명 |
|---|---|---|
| `--name` | `AI 회의 기록 봇 (Logster)` | 회의에 표시될 이름 |
| `--language` | 자동 감지 | 음성 언어 코드. 한국어 회의는 `ko` 권장 |
| `--whisper-model` | `large-v3-turbo` | GPU가 없고 느리면 `small` |
| `--lobby-timeout` | 600 | 로비에서 승인을 기다리는 한도(초) |
| `--max-minutes` | 240 | 최대 기록 시간(분) |
| `--interval` | 5 | 화면 캡처 간격(초) |

환경 변수: `ANTHROPIC_API_KEY`(필수), `LOGSTER_CLAUDE_MODEL`, `LOGSTER_WHISPER_MODEL`, `LOGSTER_CHROMIUM_PATH`.

## 테스트

```bash
pip install -r requirements.txt pytest
scripts/with-av.sh python -m pytest
```

`tests/fake_meeting.html`은 Teams 참가 흐름을 흉내 낸 페이지입니다. 봇이 여기에 참석해 소리와 화면을 실제로 기록하는지 검증합니다.

## 알아둘 점

- **동의와 고지** — 참석자 모르게 녹음하면 법적 문제가 될 수 있습니다. 봇 이름으로 기록 사실을 드러내고, 주최자 동의를 받으세요. 외부 웨비나는 주최 측 약관을 확인하세요.
- **Teams UI 변경** — 버튼 셀렉터는 `logster/bot.py`의 `SELECTORS`에 모여 있습니다. 참석에 실패하면 기록 폴더의 `join_failed.png`를 보고 이 값을 고치면 됩니다.
- **참석이 안 되는 회의** — 로그인한 사용자만 허용하는 회의, 주최자가 로비에서 승인하지 않는 회의는 들어갈 수 없습니다.
- **화자 구분** — 소리가 하나로 섞여 녹음되므로 누가 말했는지는 구분하지 않습니다.
