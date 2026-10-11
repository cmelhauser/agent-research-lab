"""Exceptions the CLI reports as user-facing errors."""


class LabError(Exception):
    """An expected failure with a message fit to show the user (CLI exit code 2)."""


class IntegrityError(LabError):
    """The eval suite changed since it was locked, or was never locked."""
