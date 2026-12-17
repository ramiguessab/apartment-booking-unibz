from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.apartments import app as apartments_app
from services.bookings import app as bookings_app


@pytest.mark.parametrize(
    ("module", "filename"),
    [
        (apartments_app, "apartments.db"),
        (bookings_app, "bookings.db"),
    ],
)
def test_app_lifespan_starts_and_stops_runtime(
    module, filename: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = type(
        "FakeRuntime",
        (),
        {
            "started": False,
            "stopped": False,
            "start": lambda self: setattr(self, "started", True),
            "stop": lambda self: setattr(self, "stopped", True),
            "on_change": lambda self: None,
        },
    )()

    monkeypatch.setattr(
        module, "_make_runtime", lambda path, bus: runtime
    )
    app = module.create_app(tmp_path / filename)
    assert app.state.runtime is None
    with TestClient(app) as client:
        assert app.state.runtime is runtime
        assert runtime.started
        assert client.get("/health").json() == {"status": "ok"}
    assert runtime.stopped
