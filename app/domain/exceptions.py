class DomainError(Exception):
    pass


class RelNotFoundError(DomainError):
    pass


class CiTypeMismatchError(DomainError):
    pass


class TemporalOverlapError(DomainError):
    pass


class ConcurrencyDeadlockError(DomainError):
    pass


class DagCycleDetectedError(DomainError):
    pass
