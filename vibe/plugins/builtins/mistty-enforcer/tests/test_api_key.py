"""The shared key reader: the environment first, then Vibe's keyring entry.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-enforcer
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "_shared"))

import api_key  # noqa: E402

COPIES = [
    PLUGIN.parent / name / "_shared" / "api_key.py"
    for name in ("mistty-enforcer", "mistty-advisor", "mistty-ledger")
]


@pytest.fixture(autouse=True)
def fresh_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    api_key._keyring_value.cache_clear()
    monkeypatch.delenv("VIBE_TEST_DISABLE_KEYRING", raising=False)
    monkeypatch.delenv("PLUGIN_TEST_KEY", raising=False)


def _keyring(
    monkeypatch: pytest.MonkeyPatch, *, stdout: str = "", returncode: int = 0
) -> list[list[str]]:
    calls: list[list[str]] = []

    def run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(command, returncode, stdout, "")

    monkeypatch.setattr(api_key.subprocess, "run", run)
    return calls


def test_the_environment_wins_over_the_keyring(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLUGIN_TEST_KEY", "from-env")
    calls = _keyring(monkeypatch, stdout="from-keyring\n")

    assert api_key.api_key("PLUGIN_TEST_KEY") == "from-env"
    assert calls == []


def test_the_macos_keychain_entry_vibe_stored_is_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(api_key.sys, "platform", "darwin")
    calls = _keyring(monkeypatch, stdout="from-keyring\n")

    assert api_key.api_key("PLUGIN_TEST_KEY") == "from-keyring"
    assert calls == [
        [
            "/usr/bin/security",
            "find-generic-password",
            "-s",
            "ai.mistral.vibe",
            "-a",
            "PLUGIN_TEST_KEY",
            "-w",
        ]
    ]


def test_the_secret_service_entry_is_read_elsewhere(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(api_key.sys, "platform", "linux")
    monkeypatch.setattr(api_key.shutil, "which", lambda _name: "/bin/secret-tool")
    calls = _keyring(monkeypatch, stdout="from-keyring")

    assert api_key.api_key("PLUGIN_TEST_KEY") == "from-keyring"
    assert calls == [
        [
            "/bin/secret-tool",
            "lookup",
            "service",
            "ai.mistral.vibe",
            "username",
            "PLUGIN_TEST_KEY",
        ]
    ]


@pytest.mark.parametrize(
    ("stdout", "returncode"), [("", 0), ("leftover", 44)], ids=["empty", "missing"]
)
def test_no_entry_is_no_key(
    monkeypatch: pytest.MonkeyPatch, stdout: str, returncode: int
) -> None:
    monkeypatch.setattr(api_key.sys, "platform", "darwin")
    _keyring(monkeypatch, stdout=stdout, returncode=returncode)

    assert api_key.api_key("PLUGIN_TEST_KEY") is None


def test_a_keyring_that_does_not_answer_is_no_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(command, api_key.KEYRING_TIMEOUT_S)

    monkeypatch.setattr(api_key.sys, "platform", "darwin")
    monkeypatch.setattr(api_key.subprocess, "run", run)

    assert api_key.api_key("PLUGIN_TEST_KEY") is None


def test_no_variable_or_a_disabled_keyring_reads_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _keyring(monkeypatch, stdout="from-keyring")

    assert api_key.api_key(None) is None
    monkeypatch.setenv("VIBE_TEST_DISABLE_KEYRING", "1")
    assert api_key.api_key("PLUGIN_TEST_KEY") is None
    assert calls == []


def test_every_plugin_carries_the_same_reader() -> None:
    texts = {path.read_text(encoding="utf-8") for path in COPIES}
    assert len(texts) == 1
