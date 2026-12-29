"""Domain errors. Each carries the code and HTTP status of the PRD's error contract."""


class DomainError(Exception):
    code = "DOMAIN_ERROR"
    http_status = 400
    retryable = False


class NotFoundError(DomainError):
    code = "DOMAIN_NOT_FOUND"
    http_status = 404


class ArityViolationError(DomainError):
    code = "DOMAIN_ARITY_VIOLATION"
    http_status = 422


class CiTypeMismatchError(DomainError):
    code = "DOMAIN_CI_TYPE_MISMATCH"
    http_status = 409


class TemporalOverlapError(DomainError):
    code = "DOMAIN_TEMPORAL_OVERLAP"
    http_status = 409


class DagCycleDetectedError(DomainError):
    code = "DOMAIN_DAG_CYCLE_DETECTED"
    http_status = 409


class DuplicateKeyError(DomainError):
    code = "DOMAIN_DUPLICATE_KEY"
    http_status = 409


class IdempotencyKeyReusedError(DomainError):
    code = "IDEMPOTENCY_KEY_REUSED"
    http_status = 409


class ConcurrencyDeadlockError(DomainError):
    code = "CONCURRENCY_DEADLOCK"
    http_status = 503
    retryable = True


class UnauthenticatedError(DomainError):
    code = "UNAUTHENTICATED"
    http_status = 401


class ForbiddenError(DomainError):
    code = "FORBIDDEN"
    http_status = 403


class AuthUnavailableError(DomainError):
    code = "AUTH_UNAVAILABLE"
    http_status = 503
    retryable = True
