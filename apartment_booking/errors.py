"""Domain-level exceptions shared by the service and CLI layers."""

from __future__ import annotations


class DomainError(Exception):
    """Base class for expected, user-facing application errors."""


class ValidationError(DomainError):
    """The supplied input is not valid."""


class NotFoundError(DomainError):
    """The requested entity does not exist."""


class ConflictError(DomainError):
    """The requested operation conflicts with the current state."""
