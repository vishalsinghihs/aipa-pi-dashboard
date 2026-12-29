#!/bin/bash
APP_DIR="/home/edgeai/Downloads/AIPA/session_01"
PYTHON="$APP_DIR/.venv/bin/python"
URL="http://127.0.0.1:8101/dashboard/"

if ! "$PYTHON" -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8101/dashboard/", timeout=1)' >/dev/null 2>&1; then
    nohup "$PYTHON" "$APP_DIR/app.py" >> "$APP_DIR/flask.log" 2>&1 &
    for attempt in {1..30}; do
        if "$PYTHON" -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8101/dashboard/", timeout=1)' >/dev/null 2>&1; then
            break
        fi
        sleep 1
    done
fi

chromium --kiosk "$URL"
