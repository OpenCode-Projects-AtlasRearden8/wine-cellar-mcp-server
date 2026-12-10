"""Exceptions raised by the wine cellar domain and storage layers."""

from __future__ import annotations


class CellarError(Exception):
    """Base class for expected, user-facing wine cellar errors."""


class ValidationError(CellarError):
    """Input did not match the expected shape or range."""


class NotFoundError(CellarError):
    """A requested wine could not be found in the local cellar."""
