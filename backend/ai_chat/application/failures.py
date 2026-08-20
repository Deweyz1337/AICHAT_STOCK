from __future__ import annotations


class ApplicationFailure(Exception):
    code = "INTERNAL_ERROR"
    retryable = False

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class InvalidRequestFailure(ApplicationFailure):
    code = "INVALID_REQUEST"


class SourceUnavailableFailure(ApplicationFailure):
    code = "SOURCE_UNAVAILABLE"
    retryable = True


class VerificationFailure(ApplicationFailure):
    code = "INTERNAL_ERROR"


class PolicyBlockedFailure(ApplicationFailure):
    code = "POLICY_BLOCKED"

