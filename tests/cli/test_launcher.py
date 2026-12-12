from __future__ import annotations

import os
from pathlib import Path
import shlex
import subprocess

import pytest

import vibe.cli.launcher as launcher


def _capture_execvpe(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    """Replace os.execvpe (which never returns) with a recorder."""
    calls: list[dict[str, object]] = []

    def _record(file: str, argv: list[str], env: dict[str, str]) -> None:
        calls.append({"file": file, "argv": argv, "env": env})

    monkeypatch.setattr(launcher.os, "execvpe", _record)
    return calls


def _forbid_execvpe(monkeypatch: pytest.MonkeyPatch) -> None:
    def _fail(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("os.execvpe called on the Windows branch")

    monkeypatch.setattr(launcher.os, "execvpe", _fail)


def test_bundled_binary_execs_with_app_server_bin(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bundled = tmp_path / "_bin" / "vibe-rs"
    bundled.parent.mkdir(parents=True)
    bundled.touch()
    console_script = tmp_path / "venv" / "bin" / "vibe"
    console_script.parent.mkdir(parents=True)

    monkeypatch.setattr(launcher, "_BUNDLED_BIN", bundled)
    monkeypatch.setattr("sys.argv", [str(console_script)])
    monkeypatch.setattr("sys.platform", "linux")
    # Present in the parent env; the bundled path must drop both.
    monkeypatch.setenv("VIBE_APP_SERVER_CWD", "/stale")
    monkeypatch.setenv("VIBE_APP_SERVER_CMD", "uv run vibe-app-server")
    calls = _capture_execvpe(monkeypatch)

    launcher.exec_rust_cli(["--version"])

    assert len(calls) == 1
    (call,) = calls
    assert call["file"] == str(bundled)
    assert call["argv"] == [str(console_script), "--version"]
    env = call["env"]
    assert isinstance(env, dict)
    assert env["VIBE_APP_SERVER_BIN"] == str(
        console_script.resolve().parent / launcher._APP_SERVER_SCRIPT
    )
    assert env["VIBE_INVOCATION_BIN"] == str(console_script)
    assert "VIBE_APP_SERVER_CWD" not in env
    assert "VIBE_APP_SERVER_CMD" not in env


def test_app_server_cmd_runs_the_bundled_binary_against_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bundled = tmp_path / "_internal" / "vibe" / "_bin" / "vibe-rs"
    bundled.parent.mkdir(parents=True)
    bundled.touch()
    app_server_cmd = [str(tmp_path / "dir with space" / "vibe-acp"), "--serve"]

    monkeypatch.setattr(launcher, "_BUNDLED_BIN", bundled)
    monkeypatch.setattr("sys.argv", [])
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setenv("VIBE_APP_SERVER_BIN", "/stale/vibe-app-server")
    monkeypatch.setenv("VIBE_APP_SERVER_CWD", "/stale")
    calls = _capture_execvpe(monkeypatch)

    launcher.exec_rust_cli(
        ["--setup"], extra_env={"EXTRA": "1"}, app_server_cmd=app_server_cmd
    )

    (call,) = calls
    assert call["argv"] == [str(bundled), "--setup"]
    env = call["env"]
    assert isinstance(env, dict)
    assert shlex.split(env["VIBE_APP_SERVER_CMD"]) == app_server_cmd
    assert env["EXTRA"] == "1"
    assert "VIBE_APP_SERVER_BIN" not in env
    assert "VIBE_APP_SERVER_CWD" not in env


def test_app_server_cmd_without_bundled_rust_cli_exits(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    missing = tmp_path / "_bin" / "vibe-rs"
    monkeypatch.setattr(launcher, "_BUNDLED_BIN", missing)
    monkeypatch.setattr(launcher, "_RELEASE_BIN", tmp_path / "release" / "vibe-rs")
    monkeypatch.setattr(launcher, "_MANIFEST", tmp_path / "cli-rust" / "Cargo.toml")
    _forbid_execvpe(monkeypatch)

    with pytest.raises(SystemExit) as excinfo:
        launcher.exec_rust_cli(["--setup"], app_server_cmd=["vibe-acp"])

    assert str(missing) in str(excinfo.value)


def test_source_checkout_execs_release_binary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    manifest = tmp_path / "cli-rust" / "Cargo.toml"
    manifest.parent.mkdir(parents=True)
    manifest.touch()
    release_bin = tmp_path / "cli-rust" / "target" / "release" / "vibe-rs"
    release_bin.parent.mkdir(parents=True)
    release_bin.touch()
    project_root = tmp_path / "project"
    project_root.mkdir()

    monkeypatch.setattr(launcher, "_BUNDLED_BIN", tmp_path / "_bin" / "missing")
    monkeypatch.setattr(launcher, "_MANIFEST", manifest)
    monkeypatch.setattr(launcher, "_RELEASE_BIN", release_bin)
    monkeypatch.setattr(launcher, "_PROJECT_ROOT", project_root)
    monkeypatch.setattr("sys.argv", [])
    monkeypatch.setattr("sys.platform", "linux")
    # Present in the parent env; the source path must drop it.
    monkeypatch.setenv("VIBE_APP_SERVER_BIN", "/stale/vibe-app-server")
    # The Makefile owns this on the source path; it must survive so `make run` works.
    monkeypatch.setenv("VIBE_APP_SERVER_CMD", "uv run vibe-app-server")
    calls = _capture_execvpe(monkeypatch)

    launcher.exec_rust_cli(["some", "arg"])

    (call,) = calls
    assert call["file"] == str(release_bin)
    assert call["argv"] == [str(release_bin), "some", "arg"]
    env = call["env"]
    assert isinstance(env, dict)
    assert env["VIBE_APP_SERVER_CWD"] == str(project_root)
    assert "VIBE_APP_SERVER_BIN" not in env
    assert env["VIBE_APP_SERVER_CMD"] == "uv run vibe-app-server"


def test_source_checkout_builds_when_release_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    manifest = tmp_path / "cli-rust" / "Cargo.toml"
    manifest.parent.mkdir(parents=True)
    manifest.touch()
    release_bin = tmp_path / "cli-rust" / "target" / "release" / "vibe-rs"
    release_bin.parent.mkdir(parents=True)  # binary intentionally absent

    monkeypatch.setattr(launcher, "_BUNDLED_BIN", tmp_path / "_bin" / "missing")
    monkeypatch.setattr(launcher, "_MANIFEST", manifest)
    monkeypatch.setattr(launcher, "_RELEASE_BIN", release_bin)
    monkeypatch.setattr(launcher, "_PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("sys.platform", "linux")

    built: list[bool] = []

    def _fake_build() -> None:
        built.append(True)
        release_bin.touch()

    monkeypatch.setattr(launcher, "_build_release", _fake_build)
    calls = _capture_execvpe(monkeypatch)

    launcher.exec_rust_cli([])

    assert built == [True]
    (call,) = calls
    assert call["file"] == str(release_bin)


def _checkout_paths(
    tmp_path: Path, bundled_mtime: int, release_mtime: int
) -> tuple[Path, Path, Path]:
    manifest = tmp_path / "cli-rust" / "Cargo.toml"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.touch()
    bundled = tmp_path / "_bin" / "vibe-rs"
    bundled.parent.mkdir(parents=True, exist_ok=True)
    bundled.touch()
    os.utime(bundled, (bundled_mtime, bundled_mtime))
    release_bin = tmp_path / "cli-rust" / "target" / "release" / "vibe-rs"
    release_bin.parent.mkdir(parents=True, exist_ok=True)
    release_bin.touch()
    os.utime(release_bin, (release_mtime, release_mtime))
    return manifest, bundled, release_bin


def test_checkout_prefers_a_newer_release_build_over_a_stale_bundled_binary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest, bundled, release_bin = _checkout_paths(tmp_path, 1_000, 2_000)
    monkeypatch.setattr(launcher, "_BUNDLED_BIN", bundled)
    monkeypatch.setattr(launcher, "_MANIFEST", manifest)
    monkeypatch.setattr(launcher, "_RELEASE_BIN", release_bin)
    monkeypatch.setattr(launcher, "_PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("sys.platform", "linux")
    calls = _capture_execvpe(monkeypatch)

    launcher.exec_rust_cli([])

    (call,) = calls
    assert call["file"] == str(release_bin)
    assert str(release_bin) in capsys.readouterr().err


def test_checkout_keeps_a_newer_bundled_binary_over_an_older_release_build(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    manifest, bundled, release_bin = _checkout_paths(tmp_path, 2_000, 1_000)
    monkeypatch.setattr(launcher, "_BUNDLED_BIN", bundled)
    monkeypatch.setattr(launcher, "_MANIFEST", manifest)
    monkeypatch.setattr(launcher, "_RELEASE_BIN", release_bin)
    monkeypatch.setattr(launcher, "_PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("sys.platform", "linux")
    calls = _capture_execvpe(monkeypatch)

    launcher.exec_rust_cli([])

    (call,) = calls
    assert call["file"] == str(bundled)


def test_wheel_install_runs_the_bundled_binary_even_with_a_newer_release_build(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    manifest, bundled, release_bin = _checkout_paths(tmp_path, 1_000, 2_000)
    monkeypatch.setattr(launcher, "_BUNDLED_BIN", bundled)
    monkeypatch.setattr(launcher, "_MANIFEST", tmp_path / "cli-rust" / "missing.toml")
    monkeypatch.setattr(launcher, "_RELEASE_BIN", release_bin)
    monkeypatch.setattr(launcher, "_PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("sys.argv", [str(tmp_path / "venv" / "bin" / "vibe")])
    monkeypatch.setattr("sys.platform", "linux")
    calls = _capture_execvpe(monkeypatch)

    launcher.exec_rust_cli([])

    (call,) = calls
    assert call["file"] == str(bundled)


def test_checkout_follows_a_bundled_symlink_to_an_older_target(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    manifest, bundled, release_bin = _checkout_paths(tmp_path, 2_000, 2_000)
    # The bundled path is a symlink whose target is old: stat() follows the
    # link, so the release build must still win.
    target = tmp_path / "elsewhere" / "vibe-rs-old"
    target.parent.mkdir(parents=True)
    target.touch()
    os.utime(target, (1_000, 1_000))
    bundled.unlink()
    bundled.symlink_to(target)
    monkeypatch.setattr(launcher, "_BUNDLED_BIN", bundled)
    monkeypatch.setattr(launcher, "_MANIFEST", manifest)
    monkeypatch.setattr(launcher, "_RELEASE_BIN", release_bin)
    monkeypatch.setattr(launcher, "_PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("sys.platform", "linux")
    calls = _capture_execvpe(monkeypatch)

    launcher.exec_rust_cli([])

    (call,) = calls
    assert call["file"] == str(release_bin)


def test_build_release_forwards_cargo_build_flags(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    release_bin = tmp_path / "vibe-rs"
    monkeypatch.setattr(launcher, "_MANIFEST", tmp_path / "Cargo.toml")
    monkeypatch.setattr(launcher, "_RELEASE_BIN", release_bin)
    monkeypatch.setattr(launcher, "_PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("CARGO_BUILD_FLAGS", "--no-default-features")
    monkeypatch.delenv("CARGO_HOME", raising=False)
    monkeypatch.setenv("VIBE_HOME", str(tmp_path))

    recorded: list[list[str]] = []
    envs: list[dict[str, str]] = []

    def _fake_run(
        cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess:
        recorded.append(cmd)
        envs.append(env or {})
        release_bin.touch()
        return subprocess.CompletedProcess(cmd, returncode=0)

    monkeypatch.setattr(subprocess, "run", _fake_run)
    launcher._build_release()

    assert recorded
    assert "--no-default-features" in recorded[0]
    assert envs[0]["CARGO_HOME"]  # always set for the fallback build


def test_build_release_uses_vibe_home_cargo_home_and_announces_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    home = tmp_path / "mistty-home"
    monkeypatch.delenv("CARGO_HOME", raising=False)
    # Isolate Path.home(): outside a sandbox ~/.cargo is writable and would win.
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("VIBE_HOME", str(home))
    manifest = tmp_path / "cli-rust" / "Cargo.toml"
    release_bin = tmp_path / "cli-rust" / "target" / "release" / "vibe-rs"
    release_bin.parent.mkdir(parents=True)
    monkeypatch.setattr(launcher, "_MANIFEST", manifest)
    monkeypatch.setattr(launcher, "_RELEASE_BIN", release_bin)
    monkeypatch.setattr(launcher, "_PROJECT_ROOT", tmp_path)

    envs: list[dict[str, str]] = []

    def _fake_run(
        cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess:
        envs.append(env or {})
        release_bin.touch()
        return subprocess.CompletedProcess(cmd, returncode=0)

    monkeypatch.setattr(subprocess, "run", _fake_run)
    launcher._build_release()

    expected = home / "cargo-home"
    assert envs[0]["CARGO_HOME"] == str(expected)
    assert expected.is_dir()
    announced = capsys.readouterr().err
    assert str(expected) in announced
    assert str(manifest) in announced
    assert str(release_bin.parent) in announced


def test_build_release_honors_env_cargo_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    custom = tmp_path / "custom-cargo"
    monkeypatch.setenv("CARGO_HOME", str(custom))
    monkeypatch.delenv("VIBE_HOME", raising=False)
    release_bin = tmp_path / "vibe-rs"
    monkeypatch.setattr(launcher, "_MANIFEST", tmp_path / "Cargo.toml")
    monkeypatch.setattr(launcher, "_RELEASE_BIN", release_bin)
    monkeypatch.setattr(launcher, "_PROJECT_ROOT", tmp_path)

    envs: list[dict[str, str]] = []

    def _fake_run(
        cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess:
        envs.append(env or {})
        release_bin.touch()
        return subprocess.CompletedProcess(cmd, returncode=0)

    monkeypatch.setattr(subprocess, "run", _fake_run)
    launcher._build_release()

    assert envs[0]["CARGO_HOME"] == str(custom)


def test_cargo_home_prefers_a_writable_default_cargo(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cargo = tmp_path / ".cargo"
    cargo.mkdir()
    monkeypatch.delenv("CARGO_HOME", raising=False)
    monkeypatch.delenv("VIBE_HOME", raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))

    assert launcher._cargo_home() == cargo

    # Not writable: falls through to <VIBE_HOME>/cargo-home.
    cargo.chmod(0o500)
    monkeypatch.setenv("VIBE_HOME", str(tmp_path / "mistty-home"))
    assert launcher._cargo_home() == tmp_path / "mistty-home" / "cargo-home"


def test_missing_bundle_and_source_exits(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    missing_manifest = tmp_path / "cli-rust" / "Cargo.toml"

    monkeypatch.setattr(launcher, "_BUNDLED_BIN", tmp_path / "_bin" / "missing")
    monkeypatch.setattr(launcher, "_RELEASE_BIN", tmp_path / "release" / "vibe-rs")
    monkeypatch.setattr(launcher, "_MANIFEST", missing_manifest)
    _forbid_execvpe(monkeypatch)

    with pytest.raises(SystemExit) as excinfo:
        launcher.exec_rust_cli([])

    assert str(missing_manifest) in str(excinfo.value)


def test_windows_uses_subprocess_and_forwards_returncode(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bundled = tmp_path / "_bin" / "vibe-rs.exe"
    bundled.parent.mkdir(parents=True)
    bundled.touch()
    console_script = tmp_path / "venv" / "Scripts" / "vibe.exe"
    console_script.parent.mkdir(parents=True)

    monkeypatch.setattr(launcher, "_BUNDLED_BIN", bundled)
    monkeypatch.setattr("sys.argv", [str(console_script)])
    monkeypatch.setattr("sys.platform", "win32")
    _forbid_execvpe(monkeypatch)

    recorded: list[list[str]] = []

    def _fake_run(argv: list[str], env: dict[str, str]) -> subprocess.CompletedProcess:
        recorded.append(argv)
        return subprocess.CompletedProcess(argv, returncode=7)

    monkeypatch.setattr(subprocess, "run", _fake_run)

    with pytest.raises(SystemExit) as excinfo:
        launcher.exec_rust_cli(["--version"])

    assert excinfo.value.code == 7
    assert recorded == [[str(bundled), "--version"]]


@pytest.mark.parametrize("returncode", [0xC0000135, -0x3FFFFECB])
def test_windows_explains_a_missing_dll(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    returncode: int,
) -> None:
    bundled = tmp_path / "_bin" / "vibe-rs.exe"
    bundled.parent.mkdir(parents=True)
    bundled.touch()

    monkeypatch.setattr(launcher, "_BUNDLED_BIN", bundled)
    monkeypatch.setattr("sys.argv", [str(tmp_path / "vibe.exe")])
    monkeypatch.setattr("sys.platform", "win32")
    _forbid_execvpe(monkeypatch)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda argv, env: subprocess.CompletedProcess(argv, returncode=returncode),
    )

    with pytest.raises(SystemExit) as excinfo:
        launcher.exec_rust_cli([])

    assert excinfo.value.code == returncode
    assert f"{bundled} could not start" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args", [[], ["update"], ["--check-upgrade"], ["--", "update"], ["mcp", "list"]]
)
def test_main_passes_argv_to_rust_untouched(
    monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    monkeypatch.setattr("sys.argv", ["vibe", *args])
    called_with: list[list[str]] = []
    monkeypatch.setattr(launcher, "exec_rust_cli", called_with.append)

    launcher.main()

    assert called_with == [args]


def test_launcher_forwards_bare_invocation_name_and_respects_existing_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bundled = tmp_path / "_bin" / "vibe-rs"
    bundled.parent.mkdir(parents=True)
    bundled.touch()
    monkeypatch.setattr(launcher, "_BUNDLED_BIN", bundled)
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setattr("sys.argv", ["vibe"])
    monkeypatch.delenv("VIBE_INVOCATION_BIN", raising=False)
    calls = _capture_execvpe(monkeypatch)

    launcher.exec_rust_cli([])
    assert calls[-1]["env"]["VIBE_INVOCATION_BIN"] == "vibe"  # type: ignore[index]

    launcher.exec_rust_cli([], extra_env={"VIBE_INVOCATION_BIN": "/custom/vibe"})
    assert calls[-1]["env"]["VIBE_INVOCATION_BIN"] == "/custom/vibe"  # type: ignore[index]


def test_launcher_uses_bare_name_and_argv0_when_console_script_is_on_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bundled = tmp_path / "_bin" / "vibe-rs"
    bundled.parent.mkdir(parents=True)
    bundled.touch()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    console_script = bin_dir / "vibe"
    console_script.write_text("#!/bin/sh\n")
    console_script.chmod(0o755)

    monkeypatch.setattr(launcher, "_BUNDLED_BIN", bundled)
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setattr("sys.argv", [str(console_script)])
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.delenv("VIBE_INVOCATION_BIN", raising=False)
    calls = _capture_execvpe(monkeypatch)

    launcher.exec_rust_cli(["--trust"])
    (call,) = calls
    assert call["file"] == str(bundled)
    assert call["argv"] == ["vibe", "--trust"]
    assert call["env"]["VIBE_INVOCATION_BIN"] == "vibe"  # type: ignore[index]


def test_the_installed_binary_is_the_one_the_launcher_execs_without_a_build(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bundled = tmp_path / "_bin" / "vibe-rs"
    release = tmp_path / "target" / "release" / "vibe-rs"
    monkeypatch.setattr(launcher, "_BUNDLED_BIN", bundled)
    monkeypatch.setattr(launcher, "_RELEASE_BIN", release)
    monkeypatch.setattr(
        launcher, "_build_release", lambda: pytest.fail("must not build")
    )

    assert launcher.installed_rust_cli_binary() is None
    release.parent.mkdir(parents=True)
    release.write_bytes(b"")
    assert launcher.installed_rust_cli_binary() == release
    bundled.parent.mkdir(parents=True)
    bundled.write_bytes(b"")
    assert launcher.installed_rust_cli_binary() == bundled
