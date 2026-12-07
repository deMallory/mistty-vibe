"""Every bundled governor plugin carries one off switch (ADR 0023).

The steer, checks and watcher cases run the hook itself with `enabled: false`
in a temporary VIBE_HOME, and assert it prints nothing and writes nothing,
beside a twin run with the switch on that does act. The reader, entity, gates
and pilot cases prove the setting each one owns. The gates case names the
`config.toml` key, so a rename fails here.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
BUILTINS = ROOT / "vibe" / "plugins" / "builtins"

STEER_EVENT = {
    "hook_event_name": "pre_tool",
    "session_id": "sess-a",
    "cwd": "/tmp",
    "tool_name": "send_to_session",
    "tool_input": {"session_id": "sess-b", "delivery": "queue", "message": "hi"},
}
AGENT_EVENT = {"hook_event_name": "pre_agent", "session_id": "sess-a", "cwd": "/tmp"}


def _load(name: str, relative: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, BUILTINS / relative)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _text(relative: str) -> str:
    return (BUILTINS / relative).read_text(encoding="utf-8")


def _store(base: Path, plugin: str, config: dict[str, object]) -> Path:
    """The plugin's store under a temporary home, with its config written."""
    store = base / "mistty-hub" / plugin
    store.mkdir(parents=True, exist_ok=True)
    (store / "config.json").write_text(json.dumps(config), encoding="utf-8")
    return store


def _run(
    hook: str, event: dict[str, object], store: Path
) -> subprocess.CompletedProcess:
    env = {**os.environ, "VIBE_HOME": str(store.parents[1])}
    env.pop("PLUGIN_DATA", None)
    return subprocess.run(
        [sys.executable, str(BUILTINS / hook)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def _files(store: Path) -> list[str]:
    return sorted(path.name for path in store.glob("*") if path.name != "config.json")


def test_the_steer_hook_is_inert_when_off(tmp_path: Path) -> None:
    off = _store(tmp_path / "off", "mistty-steer", {"enabled": False})
    refused = _run("mistty-steer/hooks/steer.py", STEER_EVENT, off)
    assert refused.returncode == 0
    assert refused.stdout == ""
    assert _files(off) == []

    on = _store(tmp_path / "on", "mistty-steer", {"enabled": True})
    denied = _run("mistty-steer/hooks/steer.py", STEER_EVENT, on)
    assert '"decision": "deny"' in denied.stdout
    assert "steers.jsonl" in _files(on)


def test_the_checks_hook_is_inert_when_off(tmp_path: Path) -> None:
    off = _store(tmp_path / "off", "checks", {"enabled": False})
    quiet = _run("mistty-checks/hooks/turn_checks.py", AGENT_EVENT, off)
    assert quiet.returncode == 0
    assert quiet.stdout == "" and quiet.stderr == ""
    assert _files(off) == []

    on = _store(tmp_path / "on", "checks", {"enabled": True})
    _run("mistty-checks/hooks/turn_checks.py", AGENT_EVENT, on)
    assert _files(on) == ["sess-a.json"]


def test_the_watcher_hook_is_inert_when_off(tmp_path: Path) -> None:
    off = _store(tmp_path / "off", "mistty-watcher", {"enabled": False})
    quiet = _run("mistty-watcher/hooks/watcher.py", AGENT_EVENT, off)
    assert quiet.returncode == 0
    assert quiet.stdout == "" and quiet.stderr == ""
    assert _files(off) == []

    on = _store(tmp_path / "on", "mistty-watcher", {"enabled": True})
    card = _run("mistty-watcher/hooks/watcher.py", AGENT_EVENT, on)
    assert "hook_specific_output" in card.stdout


def test_the_steer_switch_reads_only_a_real_false(tmp_path: Path) -> None:
    module = _load("mistty_steer_config", "mistty-steer/lib/config.py")
    assert module.enabled(tmp_path) is True
    store = _store(tmp_path, "mistty-steer", {"enabled": False})
    assert module.enabled(store) is False
    (store / "config.json").write_text(json.dumps({"enabled": "no"}), encoding="utf-8")
    assert module.enabled(store) is True


def test_the_checks_switch_reads_only_a_real_false(tmp_path: Path) -> None:
    module = _load("mistty_checks_config", "mistty-checks/lib/config.py")
    assert module.STORE_NAME == "checks"
    assert module.enabled(tmp_path) is True
    assert module.enabled(_store(tmp_path, "checks", {"enabled": False})) is False


def test_the_watcher_switch_reads_only_a_real_false(tmp_path: Path) -> None:
    module = _load("mistty_watcher_config", "mistty-watcher/lib/config.py")
    assert module.load_config(tmp_path).enabled is True
    off = _store(tmp_path, "mistty-watcher", {"enabled": False})
    assert module.load_config(off).enabled is False
    zero = _store(tmp_path / "zero", "mistty-watcher", {"enabled": 0})
    assert module.load_config(zero).enabled is True


def test_the_reader_switch_is_an_empty_url(tmp_path: Path) -> None:
    module = _load("mistty_reader_config", "mistty-reader/lib/config.py")
    assert module.load_config(tmp_path) is None
    assert module.load_config(_store(tmp_path, "mistty-reader", {"url": ""})) is None
    on = _store(tmp_path, "mistty-reader", {"url": "https://reader.test/v1"})
    configured = module.load_config(on)
    assert configured is not None and configured.url == "https://reader.test/v1"


def test_the_entity_switch_is_an_empty_url(tmp_path: Path) -> None:
    module = _load("mistty_entity_config", "mistty-entity/lib/entity_config.py")
    assert module.load_config(tmp_path) is None
    assert module.load_config(_store(tmp_path, "mistty-entity", {"url": ""})) is None
    on = _store(tmp_path, "mistty-entity", {"url": "https://entity.test/v1"})
    configured = module.load_config(on)
    assert configured is not None and configured.url == "https://entity.test/v1"


def test_the_gates_name_their_config_toml_key() -> None:
    gates = _text("mistty-gates/hooks/gates.py")
    assert 'GOVERNANCE_ENABLED = "native_governance_enabled"' in gates
    assert 'GOVERNANCE_DEFAULT_MODE = "governance_default_mode"' in gates
    assert "test_no_mode_file_means_the_gate_is_off" in _text(
        "mistty-gates/tests/test_gate.py"
    )


def test_the_pilot_binds_no_hook() -> None:
    manifest = BUILTINS / "mistty-pilot" / "ai.mistral.vibe" / "hooks.toml"
    assert not manifest.exists() or "[[hooks]]" not in manifest.read_text(
        encoding="utf-8"
    )
    assert "mistty_pilot" in _text("mistty-pilot/plugin.json")
