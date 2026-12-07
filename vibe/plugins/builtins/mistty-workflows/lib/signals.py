from __future__ import annotations

from starlark import EvalError


class WorkflowScriptError(EvalError):
    pass


class PauseSignal(EvalError):
    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.pause_message = message


class AwaitUserSignal(EvalError):
    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.pause_message = message


class CompleteSignal(EvalError):
    def __init__(self, value: object) -> None:
        super().__init__("complete")
        self.value = value


class BudgetSignal(EvalError):
    pass


class ChildFailureSignal(EvalError):
    pass


class ChildBindingChangedSignal(EvalError):
    """A port raises it when a stored child's binding no longer matches its parent.

    The parent's ceiling changed between the child's start and this resume. The
    runner journals the attempt abandoned and starts a new one under the
    current ceiling, as for any unfinished child (MTY-1084).
    """

    def __init__(self, message: str, child_session_id: str) -> None:
        super().__init__(message)
        self.child_session_id = child_session_id


class ChildCutShortSignal(EvalError):
    """A port raises it when a host stop, not the child, ended the child's turn.

    The runner journals the attempt abandoned instead of committing it, so
    resume starts the child again under a new invocation (MTY-1078).
    """
