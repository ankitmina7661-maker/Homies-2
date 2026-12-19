#!/bin/sh
# Runs as root: make the data folder (volume / Render disk) writable, then drop privileges.
mkdir -p /home/app/data
chown -R app:app /home/app/data 2>/dev/null || true
exec su-exec app:app /usr/local/bin/run.sh
