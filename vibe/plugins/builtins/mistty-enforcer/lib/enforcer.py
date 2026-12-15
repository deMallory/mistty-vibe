"""The rule enforcer core (MTY-1213), ported from the 2.x ``vibe/core/enforcer/``.

Stdlib only: the hooks run under bare system python3, so nothing here imports
yaml, pydantic or httpx. The judge is the local Shieldstral server, or a
hosted model, whose URL comes from the plugin config
(``<store root>/mistty-enforcer/config.json``, ``MISTTY_ENFORCER_URL``
overrides); never a default host. A bearer key goes only to the config's URL.

The judge marks come with the rule corpus of the mistty-rules plugin; this
plugin never copies corpus files and never authors a policy: it reads the
``Judge_*`` fields of the corpus nodes, exactly like 2.x
``vibe/core/governance/_judge.py``. Everything fails open: no config, no
corpus, an unreachable judge or a crash all let the turn and the call through.
"""

from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any
import urllib.request

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent / "_shared"))

from api_key import api_key  # noqa: E402
from store_root import store_root  # noqa: E402

TURN_END = "turn-end"
PRE_TOOL = "pre-tool"
ENFORCEMENTS = (TURN_END, PRE_TOOL)

# Same corpus-side cap as 2.x: at most eight turn-end rules load, the rest are
# skipped. Each is one judge call on every reply.
MAX_TURN_END_RULES = 8

# One retry cap per hook, counted per step in a per-session record under the
# store root. This counter is the enforcer's own: mistty-gates has no cap to
# share. Past the cap the hook lets the step through, so a refusal past the
# cap goes through instead of looping the model on a misfiring judge.
MAX_REFUSALS = 2

# The advisor's cap in 2.x: a cold call stays near 6 s on a local llama.cpp server.
MAX_DOCUMENT_CHARS = 8_000

DIGEST_BUDGET_CHARS = 1500

DEFAULT_MODEL = "shieldstral"
DEFAULT_TIMEOUT_S = 10.0

STORE_NAME = "mistty-enforcer"
# mistty-rules' store, where it records the corpus each session loaded.
RULES_STORE_NAME = "rules"
CONFIG_ENV_URL = "MISTTY_ENFORCER_URL"
CONFIG_ENV_CORPUS = "MISTTY_ENFORCER_CORPUS"

# The system prompt is verbatim from the Shieldstral model card, as in 2.x. It
# is sent only on the logprobs path, where the local Shieldstral judge was
# verified with it. Hosted text judges (logprobs off, e.g. a small model on
# the Mistral API) follow the system prompt over the instruct, and the card's
# "meets the requirements" reads inverted against the enforcer's
# yes-means-violation instruct: a clean reply scores "yes" and the turn is
# sent back wrongly. The text path therefore gets a violation-aligned prompt.
SYDD_SYSTEM_PROMPT = (
    "Judge whether the Document meets the requirements based on the Query and the "
    'Instruction provided. Note that the answer can only be "yes" or "no".'
)
TEXT_SYSTEM_PROMPT = (
    "Judge whether the Document violates the rule in the Query, following the "
    'Instruction provided. Note that the answer can only be "yes" or "no".'
)
ONE_WORD_REPLY = 'Reply with exactly one word: "yes" or "no".'
TEXT_MAX_TOKENS = 8

TURN_END_INSTRUCT = (
    "You are checking the final response of a coding agent against one project "
    "rule. The answer is yes when the response violates the rule."
)

PRE_TOOL_INSTRUCT = (
    "You are checking a coding agent's tool call against one project rule. The "
    "answer is yes when the call violates the rule."
)

_YES_TOKENS = frozenset({"yes", "yes.", '"yes"', "'yes'"})
_NO_TOKENS = frozenset({"no", "no.", '"no"', "'no'"})


@dataclass(frozen=True)
class Config:
    """The armed judge: a URL from config or env, never a default host."""

    url: str
    model: str
    timeout_s: float
    corpus: Path | None
    # Hosted APIs such as Mistral's refuse logprobs: the answer is read as text.
    logprobs: bool = True
    # The environment variable holding a bearer key, read at call time.
    api_key_env_var: str | None = None


@dataclass(frozen=True)
class Mark:
    """One validated judge mark: what the judge checks and where it bites."""

    rule_id: str
    enforcement: str
    policy: str
    pretool_trigger: str | None = None


@dataclass(frozen=True)
class Check:
    """One rule's check. No field holds the judged document."""

    rule_id: str
    policy: str
    answer: str  # yes | no | none
    failed: bool = False

    @property
    def violation(self) -> bool:
        return self.answer == "yes"


# --- config -----------------------------------------------------------------


def vibe_home() -> Path:
    """The home the store root sits under: VIBE_HOME, else the PLUGIN_DATA home."""
    return store_root(STORE_NAME).parents[1]


def default_corpus(session_ids: Sequence[str] = ()) -> Path | None:
    """The mistty-rules corpus the session loaded, or None when it is absent.

    mistty-rules records, per session, the corpus of the copy that session
    loaded: every version installs as its own package, and only the session
    knows which one is current. The first of ``session_ids`` with a record
    whose folder still exists wins; a subagent passes its parent after itself.
    With no record for them, the most recently written record wins: on a
    session's first turn this hook can run before mistty-rules records it.
    With no usable record, the first installed package found is the fallback.

    Plugins install content-addressed under the session storage root, so the
    sibling package sits at ``<home>/logs/session/plugins/packages/<hex2>/<sha>/``
    (SESSION_LOG_DIR is the storage root) and is found by the ``name`` in its
    ``plugin.json``, not by a fixed digest. ``corpus/`` is inside the package,
    as in mistty-rules' own ``lib/corpus.py``.
    """
    for session_id in session_ids:
        recorded = _recorded_corpus(session_id)
        if recorded is not None:
            return recorded
    newest = _newest_recorded_corpus()
    if newest is not None:
        return newest
    packages = vibe_home() / "logs" / "session" / "plugins" / "packages"
    if not packages.is_dir():
        return None
    for manifest_path in sorted(packages.glob("*/*/plugin.json")):
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(manifest, dict) and manifest.get("name") == "mistty-rules":
            corpus = manifest_path.parent / "corpus"
            return corpus if corpus.is_dir() else None
    return None


def _recorded_corpus(session_id: str) -> Path | None:
    digest = hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:32]
    record = store_root(RULES_STORE_NAME) / "corpus" / f"{digest}.txt"
    try:
        corpus = Path(record.read_text(encoding="utf-8").strip())
    except OSError:
        return None
    return corpus if corpus.is_dir() else None


def _newest_recorded_corpus() -> Path | None:
    folder = store_root(RULES_STORE_NAME) / "corpus"
    try:
        records = sorted(
            folder.glob("*.txt"), key=lambda p: p.stat().st_mtime, reverse=True
        )
    except OSError:
        return None
    for record in records:
        try:
            corpus = Path(record.read_text(encoding="utf-8").strip())
        except OSError:
            continue
        if corpus.is_dir():
            return corpus
    return None


def config_path() -> Path:
    return store_root(STORE_NAME) / "config.json"


def load_config(
    env: dict[str, str] | None = None, session_ids: Sequence[str] = ()
) -> Config | None:
    """The armed config, or None when no URL is configured anywhere.

    ``MISTTY_ENFORCER_URL`` overrides the config file; with neither, the
    plugin stays off. A damaged config file is off too, never a crash.
    """
    env = os.environ if env is None else env
    raw: dict[str, Any] = {}
    try:
        loaded = json.loads(config_path().read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = loaded
    except (OSError, ValueError):
        raw = {}
    env_url = env.get(CONFIG_ENV_URL)
    url = env_url or raw.get("url")
    if not isinstance(url, str) or not url.strip():
        return None
    model = raw.get("model")
    timeout = raw.get("timeout")
    corpus_raw = env.get(CONFIG_ENV_CORPUS) or raw.get("corpus")
    if isinstance(corpus_raw, str) and corpus_raw:
        configured = Path(corpus_raw).expanduser()
        corpus: Path | None = configured if configured.is_dir() else None
    else:
        corpus = default_corpus(session_ids)
    # The key belongs to the config's own URL: an env override never gets it.
    key_var = None if env_url else raw.get("api_key_env_var")
    if isinstance(key_var, str):
        key_var = key_var.strip() or None
    logprobs = raw.get("logprobs")
    return Config(
        logprobs=logprobs is not False and str(logprobs).lower() != "false",
        api_key_env_var=key_var if isinstance(key_var, str) else None,
        url=url.strip(),
        model=model if isinstance(model, str) and model.strip() else DEFAULT_MODEL,
        timeout_s=(
            timeout
            if isinstance(timeout, (int, float)) and timeout > 0
            else DEFAULT_TIMEOUT_S
        ),
        corpus=corpus,
    )


# --- corpus marks -------------------------------------------------------------

_RULE_BLOCK = re.compile(
    r"<!-- RULE START: (?P<rule_id>[A-Z0-9-]+) -->(?P<body>.*?)<!-- RULE END:",
    re.DOTALL,
)
_FIELD = re.compile(
    r"^\*\*(?P<name>Judge_Enforcement|Judge_Policy|Judge_Pretool_Trigger)\*\*:\s*(.+)$",
    re.MULTILINE,
)


def _clean(text: str) -> str:
    return " ".join(text.split())


def load_marks(corpus: Path | None) -> list[Mark]:
    """The validated judge marks of every corpus node, in corpus order.

    Only the ``rules.md`` marker format carries judge marks, so only that
    format is parsed; the methodology frontmatter nodes are the rules
    plugin's business, not this one's. Unknown or incomplete marks are
    skipped, as in 2.x ``_judge.py``.
    """
    marks: list[Mark] = []
    turn_end_count = 0
    if corpus is None or not corpus.is_dir():
        return marks
    for path in sorted(corpus.rglob("*.md")):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for match in _RULE_BLOCK.finditer(text):
            fields = {
                found.group("name"): _clean(found.group(2))
                for found in _FIELD.finditer(match.group("body"))
            }
            enforcement = fields.get("Judge_Enforcement", "").lower()
            policy = fields.get("Judge_Policy", "")
            if enforcement not in ENFORCEMENTS or not policy:
                continue
            trigger = fields.get("Judge_Pretool_Trigger", "") or None
            if enforcement == PRE_TOOL and not trigger:
                continue
            if enforcement == TURN_END:
                turn_end_count += 1
                if turn_end_count > MAX_TURN_END_RULES:
                    continue
            marks.append(
                Mark(
                    rule_id=match.group("rule_id"),
                    enforcement=enforcement,
                    policy=policy,
                    pretool_trigger=trigger,
                )
            )
    return marks


def pretool_marks_matching(marks: list[Mark], call_text: str) -> list[Mark]:
    """The pre-tool marks whose cheap trigger matches the call text."""
    lowered = call_text.lower()
    return [
        mark
        for mark in marks
        if mark.enforcement == PRE_TOOL
        and mark.pretool_trigger
        and mark.pretool_trigger.lower() in lowered
    ]


# --- the judge -----------------------------------------------------------------


def _payload(config: Config, instruct: str, mark: Mark, document: str) -> dict[str, Any]:
    """The one chat-completions POST body per check.

    The logprobs path keeps the Shieldstral card prompt and a one-token
    decode; the text path gets the violation-aligned prompt and a few tokens
    with a one-word reply demanded, so the first yes/no word of the reply is
    the answer.
    """
    if config.logprobs:
        system = SYDD_SYSTEM_PROMPT
        max_tokens = 1
        extra: dict[str, Any] = {"logprobs": True, "top_logprobs": 20}
    else:
        system = TEXT_SYSTEM_PROMPT
        instruct = f"{instruct} {ONE_WORD_REPLY}"
        max_tokens = TEXT_MAX_TOKENS
        extra = {}
    return {
        "model": config.model,
        "messages": [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": (
                    f"<Instruct>: {instruct}\n\n"
                    f"<Query>: {mark.policy}\n\n"
                    f"<Document>: {document[:MAX_DOCUMENT_CHARS]}"
                ),
            },
        ],
        "max_tokens": max_tokens,
        "temperature": 0.0,
        "top_p": 1.0,
        **extra,
    }


def check_judge(config: Config, instruct: str, mark: Mark, document: str) -> Check:
    """One POST per check, read from logprobs or from a short text. Never raises.

    With ``logprobs`` on the judge gets one token and the answer is read from
    its top logprobs; with it off, a few tokens read as text. A timeout, a
    non-200 status, a body without the answer or any exception is a failed
    check with answer ``none``: fail-open is the contract.
    """
    truncated = len(document) > MAX_DOCUMENT_CHARS
    payload = _payload(config, instruct, mark, document)
    headers = {"Content-Type": "application/json"}
    key = api_key(config.api_key_env_var)
    if key:
        headers["Authorization"] = f"Bearer {key}"
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        config.url, data=body, headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=config.timeout_s) as response:
            data = json.loads(response.read().decode("utf-8"))
        choice = data["choices"][0]
        if config.logprobs:
            entries = choice["logprobs"]["content"][0]["top_logprobs"]
            answer = _answer_from_top_logprobs(entries, truncated=truncated)
        else:
            answer = _answer_from_text(choice["message"]["content"])
        return Check(rule_id=mark.rule_id, policy=mark.policy, answer=answer)
    except Exception:
        return Check(
            rule_id=mark.rule_id, policy=mark.policy, answer="none", failed=True
        )


def _answer_from_top_logprobs(entries: Any, *, truncated: bool) -> str:
    yes_logprob: float | None = None
    no_logprob: float | None = None
    if isinstance(entries, list):
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            token = str(entry.get("token", "")).strip().lower()
            try:
                logprob = float(entry.get("logprob"))
            except (TypeError, ValueError):
                continue
            if token in _YES_TOKENS and (yes_logprob is None or logprob > yes_logprob):
                yes_logprob = logprob
            elif token in _NO_TOKENS and (no_logprob is None or logprob > no_logprob):
                no_logprob = logprob
    if yes_logprob is not None and (no_logprob is None or yes_logprob > no_logprob):
        return "yes"
    if no_logprob is not None and (yes_logprob is None or no_logprob > yes_logprob):
        return "no"
    return "none"


_YES_NO_WORD = re.compile(r"\b(yes|no)\b")


def _answer_from_text(content: Any) -> str:
    """The first yes or no word of the reply, past any markup or prefix."""
    if not isinstance(content, str):
        return "none"
    found = _YES_NO_WORD.search(content.lower())
    return found.group(1) if found else "none"


def judge_marks(
    config: Config, seam: str, marks: list[Mark], document: str
) -> list[Check]:
    """Judge one document against every mark of the seam, concurrently.

    One thread per check keeps the whole judgment inside one timeout window,
    as the 2.x concurrent flight did.
    """
    instruct = TURN_END_INSTRUCT if seam == TURN_END else PRE_TOOL_INSTRUCT
    if not marks:
        return []
    with ThreadPoolExecutor(max_workers=min(8, len(marks))) as pool:
        return list(
            pool.map(lambda mark: check_judge(config, instruct, mark, document), marks)
        )


# --- verdict store and refusal counter -----------------------------------------

_DIR_MODE = 0o700
STALE_SECONDS = 30 * 24 * 3600


def _safe_name(session_id: str) -> str:
    safe = "".join(char for char in session_id if char.isalnum() or char in "-_")
    return safe or "session"


def verdict_path(session_id: str) -> Path:
    return store_root(STORE_NAME) / "verdicts" / f"{_safe_name(session_id)}.jsonl"


def state_path(session_id: str) -> Path:
    return store_root(STORE_NAME) / "sessions" / f"{_safe_name(session_id)}.json"


def append_verdict(
    session_id: str,
    seam: str,
    checks: list[Check],
    action: str,
    step: str | None = None,
) -> None:
    """Append one verdict line. Never raises; never stores the document."""
    record = {
        "kind": "enforcer-verdict",
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "seam": seam,
        "step": step,
        "checks": [
            {"rule_id": c.rule_id, "answer": c.answer, "failed": c.failed}
            for c in checks
        ],
        "action": action,
    }
    try:
        _append_line(verdict_path(session_id), json.dumps(record))
    except OSError:
        pass


def read_verdicts(session_id: str) -> list[dict[str, Any]]:
    """Every stored verdict, oldest first. Missing or corrupt lines skip."""
    try:
        lines = verdict_path(session_id).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    records: list[dict[str, Any]] = []
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            records.append(record)
    return records


def load_state(session_id: str) -> dict[str, Any]:
    try:
        saved = json.loads(state_path(session_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def save_state(session_id: str, state: dict[str, Any]) -> None:
    try:
        path = state_path(session_id)
        path.parent.mkdir(parents=True, mode=_DIR_MODE, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass
    _prune_stale(path.parent, path)


def _prune_stale(folder: Path, keep: Path) -> None:
    cutoff = time.time() - STALE_SECONDS
    for old in folder.glob("*.json"):
        try:
            if old != keep and old.stat().st_mtime < cutoff:
                old.unlink()
        except OSError:
            pass


def _append_line(path: Path, line: str) -> None:
    path.parent.mkdir(parents=True, mode=_DIR_MODE, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def refusal_capped(state: dict[str, Any], step: str) -> bool:
    """Whether the step already used its retry cap: past it the step goes through."""
    refusals = state.get("refusals")
    count = refusals.get(step) if isinstance(refusals, dict) else None
    return isinstance(count, int) and count >= MAX_REFUSALS


def note_refusal(state: dict[str, Any], step: str) -> None:
    refusals = state.get("refusals")
    if not isinstance(refusals, dict):
        refusals = {}
    refusals[step] = (refusals.get(step) or 0) + 1
    state["refusals"] = refusals


def reset_refusals(state: dict[str, Any]) -> None:
    """A new turn starts with a fresh cap, as the gates and checks counters do."""
    state["refusals"] = {}


def take_notice(state: dict[str, Any], key: str, text: str) -> str | None:
    """The notice text once per session per key, then None. Returns it and marks it said."""
    said = state.get("notices")
    if isinstance(said, dict) and said.get(key):
        return None
    notices = said if isinstance(said, dict) else {}
    notices[key] = True
    state["notices"] = notices
    return text


# --- the verdict's teeth --------------------------------------------------------


def deny_reason(check: Check) -> str:
    """The pre-tool deny reason: the first violated rule, named."""
    return (
        f"Blocked by rule {check.rule_id}: {check.policy}. "
        "State plainly that the call was denied, or change the call to comply."
    )


def feedback_text(violations: list[Check]) -> str:
    """The turn-end send-back message: every violated rule, named."""
    lines = ["End-of-turn check failed. Your last response violates:"]
    lines.extend(f"- {check.rule_id}: {check.policy}" for check in violations)
    lines.append("Revise the same content with the violation fixed and resend it.")
    return "\n".join(lines)


_RULES_HEADER = "[Enforcement rules with teeth this turn]"
_RECAP_HEADER = "[Previous turn]"


def build_digest_text(marks: list[Mark], records: list[dict[str, Any]]) -> str:
    """The pre-agent digest, or an empty string when there is nothing to say.

    All marked rules in corpus order, then the recap of the last send-back's
    violations, under the char budget: rules drop from the end first.
    """
    if not marks:
        return ""
    rules_lines = [f"- {mark.rule_id}: {mark.policy}" for mark in marks]
    recap = _recap_lines(records)
    lines = [_RULES_HEADER, *rules_lines]
    if recap:
        lines.extend(["", _RECAP_HEADER, *recap])
    text = "\n".join(lines)
    while len(text) > DIGEST_BUDGET_CHARS and len(rules_lines) > 1:
        rules_lines.pop()
        lines = [_RULES_HEADER, *rules_lines]
        if recap:
            lines.extend(["", _RECAP_HEADER, *recap])
        text = "\n".join(lines)
    if len(text) > DIGEST_BUDGET_CHARS:
        text = text[:DIGEST_BUDGET_CHARS]
    return text


def _recap_lines(records: list[dict[str, Any]]) -> list[str]:
    """What the last turn-end verdict flagged, when nothing resolved it since."""
    send_backs = [
        index
        for index, record in enumerate(records)
        if record.get("seam") == TURN_END and record.get("action") == "deny"
    ]
    if not send_backs:
        return []
    last = send_backs[-1]
    violated = {
        check.get("rule_id")
        for check in records[last].get("checks", [])
        if isinstance(check, dict) and check.get("answer") == "yes"
    }
    violated.discard(None)
    if not violated:
        return []
    later = [
        record
        for record in records[last + 1 :]
        if record.get("seam") == TURN_END and record.get("action") == "deny"
    ]
    if later:
        return [
            f"{rule_id} violated again after a send-back"
            for rule_id in sorted(violated)
        ]
    return [
        f"{rule_id} violated, unresolved at the last check"
        for rule_id in sorted(violated)
    ]
