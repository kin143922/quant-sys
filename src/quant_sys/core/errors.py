class QuantSysError(Exception):
    """Base project exception."""


class ConfigurationError(QuantSysError):
    """Raised when configuration is invalid."""


class DependencyNotAvailableError(QuantSysError):
    """Raised when an optional dependency is required but not installed."""


class DataNotFoundError(QuantSysError):
    """Raised when required local data artifacts do not exist."""
