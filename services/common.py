"""Shared constants and the service-layer exception type."""

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
BACKUP_STATUSES = ["Pending Training", "Active", "Inactive"]
REQUEST_STATUSES = ["Pending", "Approved", "Rejected"]
ROLES = ["employee", "admin"]   # only two roles exist: Admin and Employee


class ServiceError(Exception):
    """Business-rule violation; ``status`` maps to the HTTP status in the API."""

    def __init__(self, message, status=400, details=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.details = details or []


class NotFound(ServiceError):
    def __init__(self, what, ident=None):
        super().__init__(f"{what} not found" + (f" (id={ident})" if ident is not None else ""), 404)


class Conflict(ServiceError):
    def __init__(self, message, details=None):
        super().__init__(message, 409, details)


class PermissionDenied(ServiceError):
    def __init__(self, message="You do not have permission to perform this action."):
        super().__init__(message, 403)


class Unauthorized(ServiceError):
    def __init__(self, message="Authentication required.", details=None):
        super().__init__(message, 401, details)
