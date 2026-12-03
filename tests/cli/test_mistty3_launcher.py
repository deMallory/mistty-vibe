from __future__ import annotations

from pathlib import Path
import tomllib

import pytest

import vibe.cli.launcher as launcher
import vibe.cli.mistty3_launcher as mistty3_launcher
from vibe.core.tools.base import ToolPermission
from vibe.core.tools.permissions import PermissionScope
from vibe.core.tools.utils import resolve_file_tool_permission
from vibe.core.workspace import Workspace


def _capture_execvpe(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    calls: list[dict[str, object]] = []

    def _record(file: str, argv: list[str], env: dict[str, str]) -> None:
        calls.append({"file": file, "argv": argv, "env": env})

    monkeypatch.setattr(launcher.os, "execvpe", _record)
    return calls


def _fake_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    home = tmp_path / ".mistty3"
    monkeypatch.setattr(mistty3_launcher, "MISTTY3_HOME", home)
    return home


def _prepare_exec(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[dict[str, object]]:
    bundled = tmp_path / "_bin" / "vibe-rs"
    bundled.parent.mkdir(parents=True)
    bundled.touch()

    monkeypatch.setattr(launcher, "_BUNDLED_BIN", bundled)
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setattr("sys.argv", ["mistty3", "--version"])
    return _capture_execvpe(monkeypatch)


def test_mistty3_sets_its_own_home_before_exec(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = _prepare_exec(monkeypatch, tmp_path)
    _fake_home(monkeypatch, tmp_path)
    # A home inherited from the parent env must not redirect a 3.x session.
    monkeypatch.setenv("VIBE_HOME", "/inherited/.vibe")

    mistty3_launcher.main()

    (call,) = calls
    assert call["file"] == str(launcher._BUNDLED_BIN)
    assert call["argv"] == [str(launcher._BUNDLED_BIN), "--version"]
    env = call["env"]
    assert isinstance(env, dict)
    assert env["VIBE_HOME"] == str(mistty3_launcher.MISTTY3_HOME)
    assert env["VIBE_HOME"].endswith("/.mistty3")


def test_mistty3_seeds_the_plugin_data_grant_into_a_fresh_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = _prepare_exec(monkeypatch, tmp_path)
    home = _fake_home(monkeypatch, tmp_path)

    mistty3_launcher.main()

    assert len(calls) == 1
    grant = mistty3_launcher._plugin_data_grant()
    assert grant.startswith("vibe-path:directory_recursive:")
    assert grant.endswith("/.mistty3/logs/session/plugins/data")
    config = tomllib.loads((home / "config.toml").read_text(encoding="utf-8"))
    assert config["tools"]["read_file"]["allowlist"] == [grant]


def test_mistty3_seeding_keeps_entries_and_is_idempotent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = _prepare_exec(monkeypatch, tmp_path)
    home = _fake_home(monkeypatch, tmp_path)
    home.mkdir(parents=True)
    (home / "config.toml").write_text(
        '[model]\nname = "mistral-large-4"\n\n[tools.read_file]\n'
        'allowlist = ["vibe-path:exact:/kept"]\n',
        encoding="utf-8",
    )

    mistty3_launcher.main()
    mistty3_launcher.main()

    assert len(calls) == 2
    config = tomllib.loads((home / "config.toml").read_text(encoding="utf-8"))
    assert config["model"]["name"] == "mistral-large-4"
    assert config["tools"]["read_file"]["allowlist"] == [
        "vibe-path:exact:/kept",
        mistty3_launcher._plugin_data_grant(),
    ]


def test_mistty3_leaves_a_malformed_config_alone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = _prepare_exec(monkeypatch, tmp_path)
    home = _fake_home(monkeypatch, tmp_path)
    home.mkdir(parents=True)
    broken = "not toml at all ["
    (home / "config.toml").write_text(broken, encoding="utf-8")

    mistty3_launcher.main()

    assert len(calls) == 1
    assert (home / "config.toml").read_text(encoding="utf-8") == broken


def _read_permission(path: Path, allowlist: list[str]):
    return resolve_file_tool_permission(
        str(path),
        tool_name="read_file",
        allowlist=allowlist,
        denylist=[],
        config_permission=None,  # type: ignore[arg-type]
        sensitive_patterns=[],
        workspace=Workspace.for_session(Path("/an/unrelated/workdir")),
        scratchpad_dir=None,
    )


def test_the_seeded_grant_pre_approves_plugin_data_and_nothing_else(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _prepare_exec(monkeypatch, tmp_path)
    home = _fake_home(monkeypatch, tmp_path)

    mistty3_launcher.main()

    config = tomllib.loads((home / "config.toml").read_text(encoding="utf-8"))
    allowlist = config["tools"]["read_file"]["allowlist"]

    inside = _read_permission(
        home
        / "logs/session/plugins/data/some-session/mistty-style/knowledge/voice/KNOWLEDGE.md",
        allowlist,
    )
    assert inside is not None
    assert inside.permission is ToolPermission.ALWAYS
    assert inside.required_permissions == []

    outside = _read_permission(
        home / "logs/session/unified/other-session/meta.json", allowlist
    )
    assert outside is not None
    assert outside.permission is ToolPermission.ASK
    assert [rp.scope for rp in outside.required_permissions] == [
        PermissionScope.OUTSIDE_DIRECTORY
    ]
