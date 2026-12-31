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


class InvalidTransitionError(DomainError):
    code = "DOMAIN_INVALID_TRANSITION"
    http_status = 409


class OwnerRequiredError(DomainError):
    code = "DOMAIN_OWNER_REQUIRED"
    http_status = 409


class NotAServiceError(DomainError):
    code = "DOMAIN_NOT_A_SERVICE"
    http_status = 409


class PartyInUseError(DomainError):
    code = "DOMAIN_PARTY_IN_USE"
    http_status = 409


class PartyKindError(DomainError):
    code = "DOMAIN_PARTY_KIND"
    http_status = 409


class PartyInactiveError(DomainError):
    code = "DOMAIN_PARTY_INACTIVE"
    http_status = 409


class HistoryUnavailableError(DomainError):
    code = "DOMAIN_HISTORY_UNAVAILABLE"
    http_status = 409


class ChangeRefRequiredError(DomainError):
    code = "DOMAIN_CHANGE_REF_REQUIRED"
    http_status = 422


class AlreadyResolvedError(DomainError):
    code = "DOMAIN_ALREADY_RESOLVED"
    http_status = 409


class NotAnAttributeError(DomainError):
    code = "DOMAIN_NOT_AN_ATTRIBUTE"
    http_status = 409


class NothingDiffersError(DomainError):
    code = "DOMAIN_NOTHING_DIFFERS"
    http_status = 409


class LoadRejectedError(DomainError):
    code = "DOMAIN_LOAD_REJECTED"
    http_status = 422


class TooLargeError(DomainError):
    code = "DOMAIN_TOO_LARGE"
    http_status = 422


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
