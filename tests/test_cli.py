from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from cli.cli import app

runner = CliRunner()


def output_of(result: object) -> str:
    stdout = getattr(result, "stdout", "") or ""
    stderr = getattr(result, "stderr", "") or ""
    return stdout + stderr


def test_help_lists_command_groups() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    text = output_of(result)
    assert "apartment" in text
    assert "booking" in text


def test_apartment_help_lists_all_commands() -> None:
    result = runner.invoke(app, ["apartment", "--help"])
    assert result.exit_code == 0
    text = output_of(result)
    for command in ["list", "add", "update", "remove", "search"]:
        assert command in text


def test_booking_help_lists_all_commands() -> None:
    result = runner.invoke(app, ["booking", "--help"])
    assert result.exit_code == 0
    text = output_of(result)
    for command in ["list", "create", "change", "cancel"]:
        assert command in text


def test_add_list_and_update_apartment(cli_database: Path) -> None:
    result = runner.invoke(
        app,
        [
            "apartment",
            "add",
            "--name",
            "Sunny Loft",
            "--address",
            "Via Roma 1, Bolzano",
        ],
    )
    assert result.exit_code == 0
    assert "Added apartment 1" in output_of(result)

    result = runner.invoke(app, ["apartment", "list"])
    assert result.exit_code == 0
    text = output_of(result)
    assert "Sunny Loft" in text
    assert "Via Roma 1, Bolzano" in text

    result = runner.invoke(
        app, ["apartment", "update", "1", "--name", "Sunny Studio"]
    )
    assert result.exit_code == 0
    assert "Updated apartment 1" in output_of(result)

    result = runner.invoke(app, ["apartment", "list"])
    assert "Sunny Studio" in output_of(result)


def test_empty_apartment_list(cli_database: Path) -> None:
    result = runner.invoke(app, ["apartment", "list"])
    assert result.exit_code == 0
    assert "No apartments found." in output_of(result)


def test_blank_apartment_name_exits_nonzero(cli_database: Path) -> None:
    result = runner.invoke(
        app, ["apartment", "add", "--name", "   ", "--address", "Via Roma 1"]
    )
    assert result.exit_code == 1
    assert "must not be empty" in output_of(result)


def test_create_and_list_booking(cli_database: Path) -> None:
    runner.invoke(
        app, ["apartment", "add", "--name", "Sunny Loft", "--address", "Via Roma 1"]
    )
    result = runner.invoke(
        app,
        [
            "booking",
            "create",
            "--apartment",
            "1",
            "--from",
            "2026-07-01",
            "--to",
            "2026-07-10",
        ],
    )
    assert result.exit_code == 0
    assert "Created booking 1" in output_of(result)

    result = runner.invoke(app, ["booking", "list"])
    assert result.exit_code == 0
    text = output_of(result)
    assert "Sunny Loft" in text
    assert "2026-07-01" in text
    assert "active" in text


def test_overlapping_booking_exits_nonzero(cli_database: Path) -> None:
    runner.invoke(
        app, ["apartment", "add", "--name", "Sunny Loft", "--address", "Via Roma 1"]
    )
    runner.invoke(
        app,
        [
            "booking",
            "create",
            "--apartment",
            "1",
            "--from",
            "2026-07-01",
            "--to",
            "2026-07-10",
        ],
    )
    result = runner.invoke(
        app,
        [
            "booking",
            "create",
            "--apartment",
            "1",
            "--from",
            "2026-07-09",
            "--to",
            "2026-07-12",
        ],
    )
    assert result.exit_code == 1
    assert "already booked" in output_of(result)


def test_invalid_date_exits_nonzero(cli_database: Path) -> None:
    result = runner.invoke(
        app,
        [
            "apartment",
            "search",
            "--from",
            "01.07.2026",
            "--to",
            "2026-07-10",
        ],
    )
    assert result.exit_code == 1
    assert "Invalid --from" in output_of(result)


def test_search_filters_booked_apartment(cli_database: Path) -> None:
    runner.invoke(
        app, ["apartment", "add", "--name", "Sunny Loft", "--address", "Via Roma 1"]
    )
    runner.invoke(
        app, ["apartment", "add", "--name", "Mountain View", "--address", "Via Dolomiti 7"]
    )
    runner.invoke(
        app,
        [
            "booking",
            "create",
            "--apartment",
            "1",
            "--from",
            "2026-07-01",
            "--to",
            "2026-07-10",
        ],
    )

    result = runner.invoke(
        app,
        ["apartment", "search", "--from", "2026-07-05", "--to", "2026-07-08"],
    )
    assert result.exit_code == 0
    text = output_of(result)
    assert "Mountain View" in text
    assert "Sunny Loft" not in text


def test_search_without_results(cli_database: Path) -> None:
    result = runner.invoke(
        app,
        ["apartment", "search", "--from", "2026-07-05", "--to", "2026-07-08"],
    )
    assert result.exit_code == 0
    assert "No apartments available" in output_of(result)


def test_change_and_cancel_booking(cli_database: Path) -> None:
    runner.invoke(
        app, ["apartment", "add", "--name", "Sunny Loft", "--address", "Via Roma 1"]
    )
    runner.invoke(
        app,
        [
            "booking",
            "create",
            "--apartment",
            "1",
            "--from",
            "2026-07-01",
            "--to",
            "2026-07-10",
        ],
    )

    result = runner.invoke(
        app, ["booking", "change", "1", "--to", "2026-07-12"]
    )
    assert result.exit_code == 0
    assert "2026-07-12" in output_of(result)

    result = runner.invoke(app, ["booking", "cancel", "1"])
    assert result.exit_code == 0
    assert "Cancelled booking 1" in output_of(result)

    result = runner.invoke(app, ["booking", "list", "--status", "cancelled"])
    assert result.exit_code == 0
    assert "cancelled" in output_of(result)


def test_remove_apartment_with_active_booking_exits_nonzero(
    cli_database: Path,
) -> None:
    runner.invoke(
        app, ["apartment", "add", "--name", "Sunny Loft", "--address", "Via Roma 1"]
    )
    runner.invoke(
        app,
        [
            "booking",
            "create",
            "--apartment",
            "1",
            "--from",
            "2026-07-01",
            "--to",
            "2026-07-10",
        ],
    )
    result = runner.invoke(app, ["apartment", "remove", "1"])
    assert result.exit_code == 1
    assert "active bookings" in output_of(result)


def test_unknown_apartment_exits_nonzero(cli_database: Path) -> None:
    result = runner.invoke(
        app,
        [
            "booking",
            "create",
            "--apartment",
            "42",
            "--from",
            "2026-07-01",
            "--to",
            "2026-07-10",
        ],
    )
    assert result.exit_code == 1
    assert "not found" in output_of(result)


def test_module_entrypoint_runs_typer_app(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import runpy

    from cli import cli as cli_module

    calls: list[bool] = []
    monkeypatch.setattr(cli_module, "app", lambda: calls.append(True))

    runpy.run_module("cli", run_name="__main__")

    assert calls == [True]
