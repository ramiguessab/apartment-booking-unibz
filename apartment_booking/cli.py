"""Typer command-line interface for the apartment booking backend."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from typing import Annotated, NoReturn, TypeVar

import typer

from .domain import BookingStatus, parse_iso_date
from .errors import DomainError, ValidationError
from .service import BookingService
from .store import Store, default_db_path

app = typer.Typer(
    help="Manage apartments and bookings from the command line.",
    no_args_is_help=True,
    add_completion=False,
)
apartment_app = typer.Typer(
    help="Add, update, remove, list, and search apartments.",
    no_args_is_help=True,
)
booking_app = typer.Typer(
    help="Create, change, cancel, and list bookings.",
    no_args_is_help=True,
)
app.add_typer(apartment_app, name="apartment")
app.add_typer(booking_app, name="booking")

T = TypeVar("T")


@contextmanager
def _service() -> Iterator[BookingService]:
    store = Store(default_db_path())
    try:
        yield BookingService(store)
    finally:
        store.close()


def _fail(error: DomainError) -> NoReturn:
    typer.secho(f"Error: {error}", fg=typer.colors.RED, err=True)
    raise typer.Exit(code=1)


def _run(operation: Callable[[BookingService], T]) -> T:
    """Open the database, run one use case, and map domain errors to exit 1."""
    try:
        with _service() as service:
            return operation(service)
    except DomainError as error:
        _fail(error)


def _parse_date(value: str, option: str) -> date:
    try:
        return parse_iso_date(value, option)
    except ValidationError as error:
        _fail(error)


def _print_table(headers: list[str], rows: list[tuple[object, ...]]) -> None:
    rendered = [[str(cell) for cell in row] for row in rows]
    widths = [
        max(len(header), *(len(row[index]) for row in rendered))
        for index, header in enumerate(headers)
    ]

    typer.echo(
        "  ".join(
            header.ljust(widths[index]) for index, header in enumerate(headers)
        ).rstrip()
    )
    typer.echo("  ".join("-" * width for width in widths))
    for row in rendered:
        typer.echo(
            "  ".join(
                cell.ljust(widths[index]) for index, cell in enumerate(row)
            ).rstrip()
        )


# ----------------------------------------------------------------------
# Apartment commands
# ----------------------------------------------------------------------
@apartment_app.command("list")
def apartment_list() -> None:
    """List all apartments."""
    apartments = _run(lambda service: service.list_apartments())
    if not apartments:
        typer.echo("No apartments found.")
        return
    _print_table(
        ["ID", "NAME", "ADDRESS"],
        [
            (apartment.id, apartment.name, apartment.address)
            for apartment in apartments
        ],
    )


@apartment_app.command("add")
def apartment_add(
    name: Annotated[str, typer.Option("--name", help="Apartment name.")],
    address: Annotated[str, typer.Option("--address", help="Street address.")],
) -> None:
    """Add an apartment."""
    apartment = _run(lambda service: service.add_apartment(name, address))
    typer.echo(
        f"Added apartment {apartment.id}: "
        f"{apartment.name} ({apartment.address})."
    )


@apartment_app.command("update")
def apartment_update(
    apartment_id: Annotated[int, typer.Argument(help="Apartment ID.")],
    name: Annotated[
        str | None, typer.Option("--name", help="New apartment name.")
    ] = None,
    address: Annotated[
        str | None, typer.Option("--address", help="New street address.")
    ] = None,
) -> None:
    """Update an apartment's name and/or address."""
    apartment = _run(
        lambda service: service.update_apartment(
            apartment_id, name=name, address=address
        )
    )
    typer.echo(
        f"Updated apartment {apartment.id}: "
        f"{apartment.name} ({apartment.address})."
    )


@apartment_app.command("remove")
def apartment_remove(
    apartment_id: Annotated[int, typer.Argument(help="Apartment ID.")],
) -> None:
    """Remove an apartment."""
    _run(lambda service: service.remove_apartment(apartment_id))
    typer.echo(f"Removed apartment {apartment_id}.")


@apartment_app.command("search")
def apartment_search(
    date_from: Annotated[
        str,
        typer.Option("--from", help="Check-in date (YYYY-MM-DD)."),
    ],
    date_to: Annotated[
        str,
        typer.Option("--to", help="Check-out date (YYYY-MM-DD)."),
    ],
) -> None:
    """Search for apartments available during a date range."""
    start = _parse_date(date_from, "--from")
    end = _parse_date(date_to, "--to")
    apartments = _run(lambda service: service.search_apartments(start, end))
    if not apartments:
        typer.echo(
            f"No apartments available from {start.isoformat()} "
            f"to {end.isoformat()}."
        )
        return
    _print_table(
        ["ID", "NAME", "ADDRESS"],
        [
            (apartment.id, apartment.name, apartment.address)
            for apartment in apartments
        ],
    )


# ----------------------------------------------------------------------
# Booking commands
# ----------------------------------------------------------------------
@booking_app.command("list")
def booking_list(
    apartment_id: Annotated[
        int | None,
        typer.Option("--apartment", help="Only show bookings for this apartment."),
    ] = None,
    status: Annotated[
        str,
        typer.Option("--status", help="active, cancelled, or all."),
    ] = "all",
) -> None:
    """List bookings, optionally filtered by apartment and status."""
    bookings = _run(
        lambda service: service.list_bookings(
            apartment_id=apartment_id, status=status
        )
    )
    if not bookings:
        typer.echo("No bookings found.")
        return
    _print_table(
        ["ID", "APARTMENT", "FROM", "TO", "STATUS"],
        [
            (
                booking.id,
                f"{booking.apartment_id} ({booking.apartment_name})",
                booking.start_date.isoformat(),
                booking.end_date.isoformat(),
                booking.status.value,
            )
            for booking in bookings
        ],
    )


@booking_app.command("create")
def booking_create(
    apartment_id: Annotated[
        int, typer.Option("--apartment", help="Apartment ID.")
    ],
    date_from: Annotated[
        str,
        typer.Option("--from", help="Check-in date (YYYY-MM-DD)."),
    ],
    date_to: Annotated[
        str,
        typer.Option("--to", help="Check-out date (YYYY-MM-DD)."),
    ],
) -> None:
    """Create a booking for an apartment."""
    start = _parse_date(date_from, "--from")
    end = _parse_date(date_to, "--to")
    booking = _run(
        lambda service: service.create_booking(apartment_id, start, end)
    )
    typer.echo(
        f"Created booking {booking.id}: apartment {booking.apartment_id}, "
        f"{booking.start_date.isoformat()} to {booking.end_date.isoformat()}."
    )


@booking_app.command("change")
def booking_change(
    booking_id: Annotated[int, typer.Argument(help="Booking ID.")],
    date_from: Annotated[
        str | None,
        typer.Option("--from", help="New check-in date (YYYY-MM-DD)."),
    ] = None,
    date_to: Annotated[
        str | None,
        typer.Option("--to", help="New check-out date (YYYY-MM-DD)."),
    ] = None,
) -> None:
    """Change a booking's dates."""
    start = _parse_date(date_from, "--from") if date_from is not None else None
    end = _parse_date(date_to, "--to") if date_to is not None else None
    booking = _run(
        lambda service: service.change_booking(
            booking_id, start=start, end=end
        )
    )
    typer.echo(
        f"Updated booking {booking.id}: apartment {booking.apartment_id}, "
        f"{booking.start_date.isoformat()} to {booking.end_date.isoformat()}."
    )


@booking_app.command("cancel")
def booking_cancel(
    booking_id: Annotated[int, typer.Argument(help="Booking ID.")],
) -> None:
    """Cancel a booking."""
    booking = _run(lambda service: service.cancel_booking(booking_id))
    typer.echo(f"Cancelled booking {booking.id}.")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
