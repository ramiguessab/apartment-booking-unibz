# syntax=docker/dockerfile:1

# Retained CLI image: Python 3.14, locked dependencies, shared common code, and
# both service packages because the CLI wires them together in one process.
FROM python:3.14-slim

# Use the uv binary from the official image to install the locked dependencies.
COPY --from=ghcr.io/astral-sh/uv:0.11.0 /uv /uvx /bin/

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH=/app \
    APARTMENT_BOOKING_DB=/data/booking.db

WORKDIR /app

# Install dependencies in a separate layer so source edits do not invalidate it.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY common/*.py ./common/
COPY services/__init__.py ./services/__init__.py
COPY services/apartments/*.py ./services/apartments/
COPY services/bookings/*.py ./services/bookings/
COPY cli/*.py ./cli/
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

# Run as UID/GID 10001. The entrypoint starts as root only to make a freshly
# created /data volume writable, then drops privileges.
RUN chmod 755 /usr/local/bin/docker-entrypoint.sh \
    && mkdir -p /data \
    && chown -Rh 10001:10001 /app /data

ENTRYPOINT ["docker-entrypoint.sh", "python", "-m", "cli"]
CMD ["--help"]
