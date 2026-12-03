from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
from uuid import uuid4

from errors import WorkflowStateError
from journal import Journal
from models import (
    JournalAction,
    JournalLine,
    JournalOp,
    RunMeta,
    RunStatus,
    WorkflowSpec,
)


class WorkflowStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def run_dir(self, run_id: str) -> Path:
        self._check_run_id(run_id)
        return self.root / run_id

    def create(
        self,
        spec: WorkflowSpec,
        script: str,
        args: dict[str, object],
        agent_budget: int,
    ) -> RunMeta:
        self.root.mkdir(parents=True, exist_ok=True)
        run_id = uuid4().hex
        meta = RunMeta(
            run_id=run_id,
            display_name=self._display_name(spec.name),
            workflow_name=spec.name,
            description=spec.description,
            phases=list(spec.phases),
            script_sha256=hashlib.sha256(script.encode("utf-8")).hexdigest(),
            args=args,
            status=RunStatus.RUNNING,
            agent_budget=agent_budget,
            created_at=time.time(),
        )
        directory = self.run_dir(run_id)
        directory.mkdir(parents=True, exist_ok=False)
        _atomic_write(directory / "script.star", script)
        self.save(meta)
        return meta

    def load(self, run_id: str) -> RunMeta:
        path = self.run_dir(run_id) / "meta.json"
        if not path.is_file():
            raise WorkflowStateError(f"unknown run {run_id}")
        try:
            meta = RunMeta.from_json(json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, KeyError, TypeError) as exc:
            raise WorkflowStateError(f"corrupt run metadata: {exc}") from exc
        if meta.schema_version != 1:
            raise WorkflowStateError(
                f"unsupported workflow schema {meta.schema_version}"
            )
        if meta.run_id != run_id:
            raise WorkflowStateError("run metadata id does not match its directory")
        return meta

    def save(self, meta: RunMeta) -> None:
        path = self.run_dir(meta.run_id) / "meta.json"
        payload = json.dumps(meta.to_json(), indent=2)
        _atomic_write(path, payload + "\n")

    def amend(
        self, meta: RunMeta, spec: WorkflowSpec, script: str, source: str
    ) -> RunMeta:
        """Swap a settled run's script; the caller compiled it and holds the run.

        The meta write is the commit point: a crash before it leaves the new
        script beside the old hash, so resume fails loud with the integrity
        error and a second amend repairs it without reading the old file.
        """
        old = meta.script_sha256
        new = hashlib.sha256(script.encode("utf-8")).hexdigest()
        _atomic_write(self.run_dir(meta.run_id) / "script.star", script)
        Journal(self.journal_path(meta.run_id)).append(
            JournalLine(
                seq=-1,
                op=JournalOp.AMEND,
                action=JournalAction.AMEND,
                attempt=0,
                old_sha256=old,
                new_sha256=new,
                message=source,
            )
        )
        meta.script_sha256 = new
        meta.description = spec.description
        meta.phases = list(spec.phases)
        self.save(meta)
        return meta

    def read_script(self, meta: RunMeta) -> str:
        path = self.run_dir(meta.run_id) / "script.star"
        script = path.read_text(encoding="utf-8")
        digest = hashlib.sha256(script.encode("utf-8")).hexdigest()
        if digest != meta.script_sha256:
            raise WorkflowStateError("workflow script no longer matches the run")
        return script

    def list_metas(self) -> list[RunMeta]:
        if not self.root.exists():
            return []
        metas: list[RunMeta] = []
        for directory in sorted(self.root.iterdir()):
            if not directory.is_dir():
                continue
            meta_path = directory / "meta.json"
            if not meta_path.is_file():
                raise WorkflowStateError(f"run directory {directory.name} has no meta")
            metas.append(self.load(directory.name))
        return metas

    def lock_path(self, run_id: str) -> Path:
        return self.run_dir(run_id) / "run.lock"

    def journal_path(self, run_id: str) -> Path:
        return self.run_dir(run_id) / "journal.jsonl"

    def scratch_path(self, run_id: str) -> Path:
        return self.run_dir(run_id) / "scratch"

    def _display_name(self, workflow_name: str) -> str:
        taken = {meta.display_name for meta in self.list_metas()}
        if workflow_name not in taken:
            return workflow_name
        number = 2
        while f"{workflow_name}-{number}" in taken:
            number += 1
        return f"{workflow_name}-{number}"

    @staticmethod
    def _check_run_id(run_id: str) -> None:
        if not run_id or run_id in {".", ".."} or "/" in run_id or "\\" in run_id:
            raise WorkflowStateError("invalid run id")


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
            encoding="utf-8",
        ) as handle:
            temp_path = Path(handle.name)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_path, 0o600)
        os.replace(temp_path, path)
    except Exception:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()
        raise
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink(missing_ok=True)
