#!/usr/bin/env python3
"""Build the public tree from mistty-3.x and refuse any leak.

One command for a scrubbed export of the branch (never the working tree): it
keeps only the paths publish/export-allowlist.txt names, applies the scrub
rules, scans what is left with the denylist patterns publish/leak_guard.py
governs commits with, then runs gitleaks with the config at the repo root.
One hit fails the export; the report names where.

    python3 publish/export.py [--out tmp/export] [--ref mistty-3.x]

--out defaults to the repo's tmp/export/. A relative --out resolves against
the caller's cwd, so a session in another checkout keeps its own copy with
--out tmp/export. The run writes only <out>/tree and <out>/report.md.

The denylist and the scrub rules are never read from inside the repo: they
name the strings they guard, so committing them would publish those strings.
They come from $MISTTY_DENYLIST and $MISTTY_SCRUB (defaults under the mistty3 home/)
and the export refuses to run without them.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib

PUBLISH = Path(__file__).resolve().parent
REPO = PUBLISH.parent
ALLOWLIST = PUBLISH / "export-allowlist.txt"
DEFAULT_REF = "mistty-3.x"
DEFAULT_OUT = REPO / "tmp" / "export"

sys.path.insert(0, str(PUBLISH))
import leak_guard

SCRUB = leak_guard.external_path("MISTTY_SCRUB", "scrub.toml")


def parse_allowlist(text: str) -> tuple[list[str], list[str]]:
    keeps: list[str] = []
    removes: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("!"):
            removes.append(line[1:].strip())
        else:
            keeps.append(line)
    return keeps, removes


def spec_match(spec: str, path: str) -> bool:
    if spec.endswith("/"):
        return path.startswith(spec)
    if any(c in spec for c in "*?["):
        return fnmatch.fnmatch(path, spec)
    return spec == path


def allowed(path: str, keeps: list[str], removes: list[str]) -> bool:
    return any(spec_match(s, path) for s in keeps) and not any(
        spec_match(s, path) for s in removes
    )


def ref_sha(ref: str) -> str:
    return subprocess.run(
        ["git", "rev-parse", ref], cwd=REPO, check=True, capture_output=True, text=True
    ).stdout.strip()


def export_tree(
    ref: str, dest: Path, keeps: list[str], removes: list[str]
) -> tuple[int, int]:
    """Write the kept files of `git archive ref` under dest; return (kept, dropped)."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    proc = subprocess.Popen(
        ["git", "archive", ref],
        cwd=REPO,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.stdout is None:  # pragma: no cover - piped above
        raise SystemExit("export: git archive produced no output")
    kept = 0
    dropped = 0
    with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
        for member in tar:
            name = member.name
            if name.startswith("./"):
                name = name[2:]
            pure = PurePosixPath(name)
            if pure.is_absolute() or ".." in pure.parts:
                raise SystemExit(f"export: bad archive member {name!r}")
            if not allowed(name, keeps, removes):
                dropped += 1
                continue
            out_path = dest.joinpath(*pure.parts)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            if member.issym():
                out_path.symlink_to(member.linkname)
            elif member.isfile():
                extracted = tar.extractfile(member)
                if extracted is None:
                    continue
                out_path.write_bytes(extracted.read())
                if member.mode & 0o111:
                    out_path.chmod(out_path.stat().st_mode | 0o111)
            else:
                continue
            kept += 1
    stderr = proc.stderr.read().decode() if proc.stderr else ""
    if proc.wait() != 0:
        raise SystemExit(f"export: git archive failed: {stderr.strip()}")
    return kept, dropped


def load_rules() -> list[tuple[str, re.Pattern[str], str]]:
    data = tomllib.loads(SCRUB.read_text())
    return [
        (rule["name"], re.compile(rule["pattern"]), rule.get("replacement", ""))
        for rule in data["rule"]
    ]


def check_python(path: Path, text: str) -> None:
    """Byte-compile a rewritten Python file; refuse the export if the scrub
    broke it. The error names the file and line, never the source text.
    """
    if path.suffix != ".py":
        return
    try:
        compile(text, str(path), "exec")
    except SyntaxError as err:
        loc = f" line {err.lineno}" if err.lineno is not None else ""
        raise SystemExit(f"export: scrub broke Python syntax at {path}{loc}")
    except ValueError:
        raise SystemExit(f"export: scrub made {path} unparseable")


def scrub_tree(dest: Path, rules: list[tuple[str, re.Pattern[str], str]]) -> int:
    """Apply every rule to each kept UTF-8 file; return the files changed."""
    changed = 0
    for path in sorted(dest.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue
        scrubbed = text
        for _name, pattern, replacement in rules:
            scrubbed = pattern.sub(replacement, scrubbed)
        if scrubbed != text:
            path.write_bytes(scrubbed.encode("utf-8"))
            check_python(path, scrubbed)
            changed += 1
    return changed


def denylist_patterns() -> list[tuple[str, re.Pattern[str]]]:
    """leak_guard's denylist, each pattern named by its denylist line."""
    out: list[tuple[str, re.Pattern[str]]] = []
    lines = leak_guard.DENYLIST.read_text().splitlines()
    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            out.append((f"denylist.txt:{number}", re.compile(stripped, re.IGNORECASE)))
    return out


def scan_tree(
    dest: Path, patterns: list[tuple[str, re.Pattern[str]]]
) -> list[tuple[str, str, int]]:
    """One hit per (source, path, line). Path names count too.

    Never returns the matched text, only the pattern name.
    """
    hits: list[tuple[str, str, int]] = []
    for path in sorted(dest.rglob("*")):
        rel = path.relative_to(dest).as_posix()
        for name, pattern in patterns:
            if pattern.search(rel):
                hits.append((name, rel, 0))
        if not path.is_file():
            continue
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            for name, pattern in patterns:
                if pattern.search(line):
                    hits.append((name, rel, number))
    return hits


def gitleaks_hits(dest: Path, out: Path) -> list[tuple[str, str, int]]:
    """Default gitleaks rules, redacted. The findings are read from a JSON
    report file and deleted after parsing: gitleaks 8.18 writes no JSON to
    stdout without --report-path, and parsing stdout reported false zeros.
    """
    if shutil.which("gitleaks") is None:
        raise SystemExit("export: gitleaks not installed, refusing")
    report = out / ".gitleaks-report.json"
    result = subprocess.run(
        [
            "gitleaks",
            "detect",
            "--no-git",
            "--source",
            str(dest),
            "--config",
            str(leak_guard.GITLEAKS_CONFIG),
            "--report-format",
            "json",
            "--report-path",
            str(report),
            "--redact",
            "--no-banner",
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode not in {0, 1}:
        report.unlink(missing_ok=True)
        raise SystemExit(
            f"export: gitleaks failed ({result.returncode}): {result.stderr.strip()}"
        )
    findings: list[dict[str, object]] = json.loads(report.read_text() or "[]")
    report.unlink()
    hits: list[tuple[str, str, int]] = []
    for finding in findings:
        rule = str(finding.get("RuleID", "?"))
        raw_path = str(finding.get("File", "?"))
        try:
            path = Path(raw_path).relative_to(dest).as_posix()
        except ValueError:
            path = raw_path
        line = int(finding.get("StartLine") or 0)
        hits.append((f"gitleaks:{rule}", path, line))

    return hits


def write_report(
    report: Path,
    ref: str,
    sha: str,
    kept: int,
    dropped: int,
    scrubbed: int,
    hits: list[tuple[str, str, int]],
) -> None:
    total = len(hits)
    golden = len([h for h in hits if h[1].startswith("client-e2e/goldens/")])
    outside = total - golden
    lines = [
        "# Export report",
        "",
        f"Ref: {ref} ({sha})",
        f"Kept {kept} archive paths, dropped {dropped} outside the allowlist.",
        f"Scrubbed {scrubbed} files.",
        f"Hits: {total} (outside client-e2e goldens: {outside})",
        "",
        "| Path | Line | Matched |",
        "| --- | --- | --- |",
    ]
    for source, path, line in sorted(hits):
        lines.append(f"| {path} | {line if line else ''} | {source} |")
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    state = "leaks found" if hits else "clean"
    print(
        f"export: {state}, {total} hit(s), {kept} file(s) in the tree, "
        f"tree at {report.parent / 'tree'}, report at {report}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", help="output dir; defaults to the repo tmp/export")
    parser.add_argument(
        "--ref", default=DEFAULT_REF, help=f"ref to archive; default {DEFAULT_REF}"
    )
    args = parser.parse_args(argv)

    out = Path(args.out) if args.out else DEFAULT_OUT
    if not out.is_absolute():
        out = Path.cwd() / out
    for config in (leak_guard.DENYLIST, SCRUB):
        if not config.is_file():
            raise SystemExit(f"export: {config} not found, refusing")
    out.mkdir(parents=True, exist_ok=True)
    tree = out / "tree"
    report = out / "report.md"

    keeps, removes = parse_allowlist(ALLOWLIST.read_text())
    sha = ref_sha(args.ref)
    kept, dropped = export_tree(args.ref, tree, keeps, removes)

    rules = load_rules()
    scrubbed = scrub_tree(tree, rules)

    patterns = denylist_patterns()
    hits = scan_tree(tree, patterns) + gitleaks_hits(tree, out)
    write_report(report, args.ref, sha, kept, dropped, scrubbed, hits)
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
