FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
      ffmpeg pulseaudio pulseaudio-utils xvfb xauth fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright install --with-deps chromium

COPY logster ./logster
COPY scripts ./scripts

# 기록은 /app/runs 에 쌓인다. 볼륨으로 마운트해서 꺼내 쓴다.
VOLUME /app/runs
ENTRYPOINT ["scripts/with-av.sh", "python", "-m", "logster"]
