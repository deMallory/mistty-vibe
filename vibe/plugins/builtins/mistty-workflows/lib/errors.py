from __future__ import annotations


class WorkflowStateError(Exception):
    """Caller used the runner in a state it refuses."""
