"""Errors raised by the CRAP collector."""


class MeasurementError(Exception):
    """The measurement is invalid or incomplete and must not be scored."""
