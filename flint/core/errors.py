class FlintError(Exception):
    pass


class FlintHWUnavailableError(FlintError):
    pass


class FlintHWLimitationError(FlintError):
    """Hardware present but feature unsupported (e.g. monitor mode on CYW43438)."""
    pass


class FlintBusyError(FlintError):
    pass


class FlintTimeoutError(FlintError):
    pass


class FlintStorageError(FlintError):
    pass
