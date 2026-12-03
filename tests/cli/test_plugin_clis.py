from __future__ import annotations

from pathlib import Path

import pytest

from vibe.cli.mistty3_launcher import MISTTY3_HOME
import vibe.cli.plugin_clis as plugin_clis

_ENTRIES = (
    (plugin_clis.mistty_gov, "mistty-gates", "mistty-gov.py"),
    (plugin_clis.mistty_decisions, "mistty-decisions", "decisions.py"),
    (plugin_clis.mistty_memory, "mistty-memory", "mistty-memory.py"),
)


@pytest.mark.parametrize(
    "entry, plugin, script", _ENTRIES, ids=["gov", "decisions", "memory"]
)
def test_every_entry_runs_a_vendored_cli_that_exists(
    entry, plugin: str, script: str
) -> None:
    assert callable(entry)
    cli = plugin_clis._BUILTIN_PLUGINS / plugin / "bin" / script
    assert cli.is_file(), cli


def test_the_home_defaults_to_mistty3_when_vibe_home_is_unset(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    home = tmp_path / ".mistty3"
    monkeypatch.setattr(plugin_clis, "MISTTY3_HOME", home)
    monkeypatch.delenv("VIBE_HOME", raising=False)

    plugin_clis.default_home()

    import os

    assert os.environ["VIBE_HOME"] == str(home)


def test_an_explicit_vibe_home_wins(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(plugin_clis, "MISTTY3_HOME", tmp_path / ".mistty3")
    monkeypatch.setenv("VIBE_HOME", str(tmp_path / "scratch-home"))

    plugin_clis.default_home()

    import os

    assert os.environ["VIBE_HOME"] == str(tmp_path / "scratch-home")


def test_the_home_constant_is_shared_with_the_launcher() -> None:
    assert plugin_clis.MISTTY3_HOME is MISTTY3_HOME


def test_mistty_gov_writes_the_store_under_the_scratch_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VIBE_HOME", str(tmp_path))
    monkeypatch.setattr("sys.argv", ["mistty-gov", "mode", "debug"])

    with pytest.raises(SystemExit) as done:
        plugin_clis.mistty_gov()

    assert done.value.code == 0
    assert tmp_path.joinpath("mistty-hub", "gates").is_dir()


def test_decisions_list_reports_no_log_under_the_scratch_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setenv("VIBE_HOME", str(tmp_path))
    monkeypatch.setattr("sys.argv", ["mistty-decisions", "list"])

    with pytest.raises(SystemExit) as done:
        plugin_clis.mistty_decisions()

    assert done.value.code == 1
    assert "No decision log yet." in capsys.readouterr().out


def test_memory_list_runs_against_the_scratch_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setenv("VIBE_HOME", str(tmp_path))
    monkeypatch.setattr("sys.argv", ["mistty-memory", "list"])

    with pytest.raises(SystemExit) as done:
        plugin_clis.mistty_memory()

    assert done.value.code == 0
    assert "no records" in capsys.readouterr().out
