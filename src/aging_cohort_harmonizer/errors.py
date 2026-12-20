"""Public exception types shared by package modules."""


class ConfigError(ValueError):
    """Raised when a local or mapping configuration is invalid."""


class PendingReviewError(ConfigError):
    """Raised when a requested variable requires codebook review."""


class InputError(OSError):
    """Raised when an input file cannot be found or read as configured."""


class QualityError(ValueError):
    """Raised when input data violate a configured quality rule."""
