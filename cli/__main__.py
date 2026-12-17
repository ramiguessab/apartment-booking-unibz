"""Allow ``python -m cli`` inside the CLI image."""

from .cli import app

if __name__ == "__main__":
    app()
