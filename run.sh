#!/bin/sh
# Runs both bots in one container and restarts whichever one stops.
#   music bot      -> Go   (/usr/local/bin/app)
#   management bot -> Python (/home/app/management/main.py)
# Both use the SAME Telegram bot token.

# One token is enough: TOKEN (music) and BOT_TOKEN (management) fall back to each other.
if [ -z "$BOT_TOKEN" ] && [ -n "$TOKEN" ]; then export BOT_TOKEN="$TOKEN"; fi
if [ -z "$TOKEN" ] && [ -n "$BOT_TOKEN" ]; then export TOKEN="$BOT_TOKEN"; fi

# yt-dlp breaks whenever YouTube changes; keep it on the latest nightly build.
update_ytdlp() { timeout 120 yt-dlp --update-to nightly >/dev/null 2>&1 || true; }
update_ytdlp
( while true; do sleep 21600; update_ytdlp; done ) &

keep_running() {
  name="$1"; shift
  while true; do
    "$@"
    echo "[run.sh] $name exited with code $?, restarting in 5 seconds..."
    sleep 5
  done
}

if [ "${DISABLE_MANAGEMENT:-0}" != "1" ]; then
  ( cd /home/app/management && keep_running management python3 main.py ) &
fi
if [ "${DISABLE_MUSIC:-0}" != "1" ]; then
  ( cd /home/app && keep_running music app ) &
fi

trap 'kill $(jobs -p) 2>/dev/null; exit 0' TERM INT
wait
