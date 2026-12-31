#!/bin/bash
APP_DIR="/home/edgeai/Downloads/AIPA/session_01"
PYTHON="$APP_DIR/.venv/bin/python"
URL="http://127.0.0.1:8101/dashboard/"

APP_PIDS=()
while IFS= read -r pid; do
    [ -n "$pid" ] && APP_PIDS+=("$pid")
done < <(pgrep -f "$APP_DIR/app.py" || true)

if [ "${#APP_PIDS[@]}" -gt 0 ]; then
    kill "${APP_PIDS[@]}" 2>/dev/null || true
    for attempt in {1..10}; do
        running=0
        for pid in "${APP_PIDS[@]}"; do
            if kill -0 "$pid" 2>/dev/null; then
                running=1
                break
            fi
        done
        [ "$running" -eq 0 ] && break
        sleep 1
    done
    if [ "$running" -ne 0 ]; then
        kill -KILL "${APP_PIDS[@]}" 2>/dev/null || true
    fi
fi

# Clear any older Flask process on this app's port, including one started
# manually with a relative app.py path that pgrep above cannot identify.
if command -v fuser >/dev/null 2>&1; then
    fuser -k 8101/tcp >/dev/null 2>&1 || true
fi

nohup "$PYTHON" "$APP_DIR/app.py" >> "$APP_DIR/flask.log" 2>&1 &
for attempt in {1..30}; do
    if "$PYTHON" -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8101/dashboard/", timeout=1); urllib.request.urlopen("http://127.0.0.1:8101/session/2", timeout=1); urllib.request.urlopen("http://127.0.0.1:8101/session/3", timeout=1); urllib.request.urlopen("http://127.0.0.1:8101/session/6", timeout=1)' >/dev/null 2>&1; then
        break
    fi
    sleep 1
done

if ! "$PYTHON" -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8101/dashboard/", timeout=1); urllib.request.urlopen("http://127.0.0.1:8101/session/2", timeout=1); urllib.request.urlopen("http://127.0.0.1:8101/session/3", timeout=1); urllib.request.urlopen("http://127.0.0.1:8101/session/6", timeout=1)' >/dev/null 2>&1; then
    echo "Flask did not start with the Session 02, Session 03 and Session 06 routes. Check $APP_DIR/flask.log" >&2
    exit 1
fi

chromium --kiosk "$URL"
