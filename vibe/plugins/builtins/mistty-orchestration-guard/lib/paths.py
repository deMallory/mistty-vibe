"""The one home every surface of the guard resolves state from.

Fork-side: the store root comes from _shared/store_root.py (VIBE_HOME, else
the home recovered from PLUGIN_DATA, else ~/.vibe), the same order every
bundled plugin uses, so the m launcher's VIBE_HOME=~/.mistty puts the store
at ~/.mistty/mistty-hub/mistty-orchestration-guard. MISTTY_GUARD_HOME overrides
it for tests. The hub plugin's lib/paths.py resolves the same path on its own,
which keeps the two copies in sync in behaviour.
"""

from __future__ import annotations

import os
from pathlib import Path

from store_root import store_root

STORE_NAME = "mistty-orchestration-guard"
STATE_NAME = "state.json"
ROLES_NAME = "roles.json"
AUDIT_NAME = "audit.jsonl"
CONFIG_NAME = "config.json"
DIR_MODE = 0o700
HOME_ENV = "MISTTY_GUARD_HOME"


def home_dir() -> Path:
    """The Vibe home this run belongs to."""
    return store_root(STORE_NAME).parent.parent


def state_dir() -> Path:
    """The guard's state directory: MISTTY_GUARD_HOME, else the hub store."""
    override = os.environ.get(HOME_ENV)
    if override:
        return Path(override).expanduser()
    return store_root(STORE_NAME)


def state_path() -> Path:
    return state_dir() / STATE_NAME


def roles_path() -> Path:
    return state_dir() / ROLES_NAME


def audit_path() -> Path:
    return state_dir() / AUDIT_NAME


def rules_path() -> Path:
    """The rule source ships with the plugin, next to hooks/ and lib/."""
    return Path(__file__).resolve().parent.parent / "rules" / "rules.json"
