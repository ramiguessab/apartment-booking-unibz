#!/bin/sh
# Prepare the SQLite data directory, then run the CLI as an unprivileged user.
set -eu

APP_DIR=/app
PYTHON=python
APP_USER=10001
APP_GROUP=10001

if [ "$(id -u)" -eq 0 ]; then
    if [ -n "${APARTMENT_BOOKING_DB:-}" ]; then
        data_dir=$(dirname "$APARTMENT_BOOKING_DB")
        mkdir -p "$data_dir"
        chown -R "$APP_USER:$APP_GROUP" "$data_dir"
    fi

    if command -v setpriv >/dev/null 2>&1; then
        exec setpriv --reuid="$APP_USER" --regid="$APP_GROUP" --clear-groups \
            "$PYTHON" "$APP_DIR/booking.py" "$@"
    fi
fi

exec "$PYTHON" "$APP_DIR/booking.py" "$@"
