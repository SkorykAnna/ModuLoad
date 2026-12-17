from dataclasses import dataclass


@dataclass
class ApiError(Exception):
    status: int
    code: str
    message: str


@dataclass
class ApprovalRequested(ApiError):
    """Not a failure: the change waits in the approval queue (202, ADR 0022)."""

    change_request_id: str = ""
