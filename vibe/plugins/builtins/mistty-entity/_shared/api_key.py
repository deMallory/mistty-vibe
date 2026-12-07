"""The bearer key a hosted endpoint needs, from the environment or Vibe's keyring.

Vibe keeps a stored API key out of ``os.environ`` so shell tools cannot echo it,
which also keeps it out of every hook's environment. A hook that names
``api_key_env_var`` reads the variable first, then the entry Vibe stored under
that name in the OS keyring. Stdlib only: the keyring is read through the
platform's own command, with a short timeout so a locked keyring never stalls a
hook. The key is never logged or written anywhere.

Copied from the mistty-ledger plugin rather than shared: the hub's shared tree
holds hook helpers, not plugin libraries.
"""

from __future__ import annotations

from functools import cache
import os
import shutil
import subprocess
import sys

# The keyring service Vibe stores API keys under (vibe/utils/keyring.py).
KEYRING_SERVICE = "ai.mistral.vibe"
KEYRING_TIMEOUT_S = 5.0


def api_key(env_var: str | None) -> str | None:
    """The key for ``env_var``: the environment wins, then the keyring."""
    if not env_var:
        return None
    value = os.environ.get(env_var)
    if value:
        return value
    return _keyring_value(env_var)


# A hook reads the key at most once per process: one keyring read is enough.
@cache
def _keyring_value(account: str) -> str | None:
    if os.environ.get("VIBE_TEST_DISABLE_KEYRING"):
        return None
    if sys.platform == "darwin":
        command = [
            "/usr/bin/security",
            "find-generic-password",
            "-s",
            KEYRING_SERVICE,
            "-a",
            account,
            "-w",
        ]
    else:
        tool = shutil.which("secret-tool")
        if tool is None:
            return None
        command = [tool, "lookup", "service", KEYRING_SERVICE, "username", account]
    try:
        done = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=KEYRING_TIMEOUT_S,
            check=False,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    value = done.stdout.strip() if done.returncode == 0 else ""
    return value or None
