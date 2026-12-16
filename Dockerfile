# syntax=docker/dockerfile:1

FROM python:3.14-slim

# Use the uv binary from the official image to install the locked dependencies.
COPY --from=ghcr.io/astral-sh/uv:0.11.0 /uv /uvx /bin/

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH" \
    APARTMENT_BOOKING_DB=/data/booking.db

WORKDIR /app

# Install dependencies in a separate layer so source edits do not invalidate it.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY booking.py ./
COPY apartment_booking ./apartment_booking
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

# Run as UID/GID 10001. The entrypoint starts as root only to make a freshly
# created /data volume writable, then drops privileges.
RUN chmod 755 /usr/local/bin/docker-entrypoint.sh \
    && mkdir -p /data \
    && chown -Rh 10001:10001 /app /data

EXPOSE 8000

# API-only image; the static frontend is served by the nginx image in frontend/.
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uvicorn", "apartment_booking.web:app", "--host", "0.0.0.0", "--port", "8000"]
