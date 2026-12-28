class ActionError(Exception):
    """An action failed in a way the client should be told about (PROTOCOL.md section 5)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class ApiError(Exception):
    """A REST call failed. Rendered as {"error", "message", ...extra}."""

    def __init__(self, status: int, code: str, message: str, **extra):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.extra = extra


def unavailable(message: str) -> ActionError:
    return ActionError("unavailable", message)
