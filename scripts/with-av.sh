#!/usr/bin/env bash
# 가상 디스플레이(Xvfb)와 가상 오디오 장치(PulseAudio)를 띄운 뒤 주어진 명령을 실행한다.
# 사용: scripts/with-av.sh python -m logster run "<회의 링크>"
set -euo pipefail

export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/tmp/logster-runtime}"
mkdir -p "$XDG_RUNTIME_DIR" && chmod 700 "$XDG_RUNTIME_DIR"

if ! pactl info >/dev/null 2>&1; then
  # root로도 돌 수 있게 --system 없이 사용자 모드로 띄운다.
  pulseaudio --daemonize=yes --exit-idle-time=-1 --disallow-exit 2>/dev/null || \
    pulseaudio --daemonize=yes --exit-idle-time=-1 --disallow-exit --system=false
  for _ in $(seq 20); do pactl info >/dev/null 2>&1 && break; sleep 0.25; done
fi

# 브라우저 소리가 나가는 가상 스피커. 봇은 이 싱크의 monitor를 녹음한다.
if ! pactl list short sinks | grep -q '\blogster\b'; then
  pactl load-module module-null-sink sink_name=logster >/dev/null
fi
pactl set-default-sink logster

exec xvfb-run -a -s "-screen 0 1280x720x24" "$@"
