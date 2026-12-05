"""nacha-lint: validate ACH files in the 94-character fixed-width layout."""

__version__ = "0.1.0"

from nacha_lint.checks import Report, validate  # noqa: E402

__all__ = ["Report", "__version__", "validate"]
