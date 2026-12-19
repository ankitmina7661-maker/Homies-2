FROM golang:1.26-alpine3.23 AS builder

WORKDIR /app

RUN apk add --no-cache build-base zlib-dev

COPY go.mod go.sum ./
RUN go mod download

COPY . .

RUN go generate .
RUN go run setup_ntgcalls.go

RUN CGO_ENABLED=1 GOOS=linux go build -ldflags="-w -s" -o main .

FROM alpine:3.23 AS runtime

# Music bot (Go) + management bot (Python) run together in this one image.
RUN apk add --no-cache \
    ca-certificates \
    deno \
    ffmpeg \
    libstdc++ \
    openssl \
    wget \
    zlib \
    su-exec \
    python3 \
    py3-pip \
    py3-pillow \
    font-dejavu \
    fontconfig

RUN case "$(apk --print-arch)" in \
      x86_64) yt_dlp_asset=yt-dlp_musllinux ;; \
      aarch64) yt_dlp_asset=yt-dlp_musllinux_aarch64 ;; \
      *) echo "Unsupported architecture" >&2; exit 1 ;; \
    esac && \
    mkdir -p /home/app/bin && \
    wget -q -O /home/app/bin/yt-dlp \
      "https://github.com/yt-dlp/yt-dlp-nightly-builds/releases/latest/download/$yt_dlp_asset" && \
    chmod +x /home/app/bin/yt-dlp

# Python virtualenv for the management bot (Pillow comes from apk).
COPY management/requirements.txt /tmp/management-requirements.txt
RUN python3 -m venv --system-site-packages /opt/venv && \
    /opt/venv/bin/pip install --no-cache-dir -r /tmp/management-requirements.txt && \
    rm /tmp/management-requirements.txt

RUN addgroup -S app && adduser -S -G app -h /home/app app && \
    mkdir -p /home/app/data && chown -R app:app /home/app

ENV HOME="/home/app" \
    DB_FILE="/home/app/data/homies_data.db" \
    PATH="/home/app/bin:/opt/venv/bin:$PATH"

COPY --from=builder --chown=app:app /app/main /usr/local/bin/app
COPY --from=builder --chown=app:app /app/libtdjson.so.* /home/app/
COPY --chown=app:app management /home/app/management
COPY entrypoint.sh run.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/entrypoint.sh /usr/local/bin/run.sh

WORKDIR /home/app
# Starts as root only to fix permissions of the data volume, then drops to "app".
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
