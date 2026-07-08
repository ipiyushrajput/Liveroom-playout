FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 python3-pip python3-gi python3-gst-1.0 \
        gstreamer1.0-tools \
        gstreamer1.0-plugins-base \
        gstreamer1.0-plugins-good \
        gstreamer1.0-plugins-bad \
        gstreamer1.0-plugins-ugly \
        gstreamer1.0-libav \
        gstreamer1.0-x \
        srt-tools ffmpeg fonts-dejavu-core ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

RUN pip3 install --no-cache-dir --break-system-packages \
        "fastapi>=0.110" "uvicorn>=0.29" "pydantic>=2"

WORKDIR /opt/engine
COPY app.py pipeline.py entrypoint.sh ./
RUN chmod +x entrypoint.sh

# 8080 = control API, 9998/udp = SRT mezzanine output (listener)
EXPOSE 8080 9998/udp

ENTRYPOINT ["./entrypoint.sh"]
