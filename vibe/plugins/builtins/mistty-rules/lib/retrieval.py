"""In-process rule retrieval over the shipped corpus (MTY-1208, port of 2.x _retrieval.py).

The 2.x pipeline is domain filter, keyword (BM25), then weighted fusion of
severity and confidence plus a graph proximity term, all above a 0.30
relevance floor. This port keeps the keyword-only pipeline: the 2.x vector
channel was opt-in through an ONNX runtime, and the plugin ruling says no
vector channel, so the vector weight stays folded into the keyword channel
(W_KEYWORD 0.792). The keyword term is the BM25 match strength relative to
the best match in the result set, so the floor judges how well a rule
matches, never its rank (MTY-1215). Stdlib only.

A retrieved rule is context for the model. Nothing here denies a tool, opens
a gate, or returns a decision.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re

from corpus import CorpusRule, load_corpus

SEVERITY_WEIGHTS = {"critical": 1.0, "high": 0.75, "medium": 0.5, "low": 0.25}
CONFIDENCE_WEIGHTS = {
    "battle-tested": 1.0,
    "production-validated": 0.8,
    "peer-reviewed": 0.6,
    "speculative": 0.3,
}

# The keyword weight holds the 2.x vector weight folded in; severity 0.099,
# confidence 0.099, graph 0.01 as measured there.
W_KEYWORD = 0.792
W_SEVERITY = 0.099
W_CONFIDENCE = 0.099
W_GRAPH = 0.01

TRIGGER_BOOST = 2.0
BM25_K1 = 1.5
BM25_B = 0.75
RELEVANCE_FLOOR = 0.30
TOP_K = 5
PROXIMITY_SEEDS = 3
MAX_BLOCK_CHARS = 1200
RENDER_LIMIT = 5
MIN_RENDER_RULES = 3  # the block always keeps the best three matches
FILE_HEAD_LINES = 40  # the file hook query: the first lines of the file
FILE_HEAD_CHARS = 4000
_MIN_TOKEN_LEN = 2

# Editorial and print layout rules never ride the always-on block (MTY-1215).
ALWAYS_ON_EXCLUDED = frozenset(
    {
        "EDIT-ARCH-IDENTIFY-001",
        "EDIT-GRID-LINE-001",
        "EDIT-GRID-MARGIN-002",
        "EDIT-VIZ-LIE-001",
    }
)

# A rule about one specific framework or medium only matches a query that
# names that context (MTY-1218). Keyed on the rule's category; a rule whose
# category is absent matches every query as before.
CONTEXT_MARKERS: dict[str, tuple[str, ...]] = {
    "CAT-CODE-FW-MAGENTO-001": ("magento", "m2"),
    "CAT-COMM-EDIT-001": (
        "spread",
        "spreads",
        "editorial",
        "print",
        "poster",
        "magazine",
        "typographic",
        "typography",
        "typeface",
        "book",
        "newspaper",
        "brochure",
    ),
}

_STOPWORDS = frozenset(
    "a an and are as at be by for from has have in into is it its no not of on "
    "or that the their then there these this to was were when with without you "
    "your".split()
)

PROMPT_HEADER = (
    "Rules from the Mistty corpus that match this step. They are context for "
    "the model, not instructions to enforce, and never block a tool."
)
_FILE_HEADER = (
    "Rules from the Mistty corpus that match this file. They are context for "
    "the model, not instructions to enforce, and never block a tool."
)
ALWAYS_ON_HEADER = (
    "Always-on rules from the Mistty corpus. They are context for the model, "
    "not instructions to enforce, and never block a tool."
)


def _tokenize(text: str) -> list[str]:
    return [
        token
        for token in re.split(r"[^a-z0-9]+", text.lower())
        if len(token) >= _MIN_TOKEN_LEN and token not in _STOPWORDS
    ]


def _keyword_matches(keyword: str, context: str) -> bool:
    return re.search(rf"\b{re.escape(keyword)}\b", context, re.IGNORECASE) is not None


def rule_applies_at(rule: CorpusRule, at: str, context: str = "") -> bool:
    """Port of the always-on applicability filter, fail-open."""
    scope = rule.applicability_scope
    applies_here = (at in scope) or (
        (not scope or "universal" in scope) and at == "prompt"
    )
    if not applies_here:
        return False
    keywords = rule.trigger_keywords
    if keywords and not any(_keyword_matches(k, context) for k in keywords):
        return False
    return True


def context_allows(rule: CorpusRule, query: str) -> bool:
    """Whether ``query`` names the context a guarded rule is about (MTY-1218).

    A Magento rule needs magento in the query, an editorial rule a print or
    editorial medium; anything else matches as before.
    """
    markers = CONTEXT_MARKERS.get(rule.category or "")
    if not markers:
        return True
    return any(_keyword_matches(marker, query) for marker in markers)


def select_always_on(
    rules: list[CorpusRule], at: str, context: str = ""
) -> list[CorpusRule]:
    """The always-on rules applicable at one injection point, in order."""
    return [rule for rule in rules if rule_applies_at(rule, at, context)]


def _rule_line(rule: CorpusRule, cap: int | None = None) -> str:
    line = f"- {rule.rule_id} ({rule.severity}): {rule.trigger} -> {rule.statement}"
    if cap is not None and len(line) > cap:
        prefix = f"- {rule.rule_id} ({rule.severity}): {rule.trigger} -> "
        room = max(cap - len(prefix) - 3, 0)
        statement = rule.statement[:room].rsplit(" ", 1)[0]
        return f"{prefix}{statement}..." if room else prefix
    return line


def render_rules(rules: list[CorpusRule], header: str = PROMPT_HEADER) -> str:
    """One context block: best matches first, the top three always rendered.

    ``rules`` comes best-first from ``retrieve``. The block stays inside
    MAX_BLOCK_CHARS where it can, but the best MIN_RENDER_RULES matches are
    never dropped, only shortened.
    """
    lines = [header]
    budget = MAX_BLOCK_CHARS - len(header)
    for index, rule in enumerate(rules[:RENDER_LIMIT]):
        line = _rule_line(rule)
        cost = len(line) + 1  # the line plus its newline
        if cost <= budget:
            lines.append(line)
            budget -= cost
        elif index < MIN_RENDER_RULES:
            lines.append(_rule_line(rule, cap=max(budget - 1, 0)))
            budget = 0
        else:
            break
    return "\n".join(lines)


def render_always_on(rules: list[CorpusRule]) -> str:
    """The always-on block: one line per rule, no budget drop."""
    lines = [ALWAYS_ON_HEADER]
    lines.extend(
        f"- {rule.rule_id} ({rule.severity}): {rule.statement}" for rule in rules
    )
    return "\n".join(lines)


class RuleIndex:
    """Keyword plus graph ranking over the corpus, all in memory."""

    def __init__(self, rules: list[CorpusRule]) -> None:
        self.rules = rules
        self._pool = [rule for rule in rules if not rule.mandatory]
        self._docs: dict[str, list[str]] = {}
        self._doc_len: dict[str, int] = {}
        self._df: dict[str, int] = {}
        for rule in self._pool:
            tokens = _tokenize(rule.trigger) * int(TRIGGER_BOOST)
            tokens += _tokenize(rule.statement)
            tokens += _tokenize(" ".join(rule.tags))
            self._docs[rule.rule_id] = tokens
            self._doc_len[rule.rule_id] = max(len(tokens), 1)
            for term in set(tokens):
                self._df[term] = self._df.get(term, 0) + 1
        self._avg_len = (
            sum(self._doc_len.values()) / len(self._doc_len) if self._doc_len else 1.0
        )
        self._adjacency = self._build_adjacency(rules)

    @staticmethod
    def _build_adjacency(rules: list[CorpusRule]) -> dict[str, set[str]]:
        by_abstraction: dict[str, list[str]] = {}
        for rule in rules:
            for abstraction_id in rule.abstraction_ids:
                by_abstraction.setdefault(abstraction_id, []).append(rule.rule_id)
        links: dict[str, set[str]] = {rule.rule_id: set() for rule in rules}
        for rule in rules:
            neighbors = links[rule.rule_id]
            neighbors.update(rule.related)
            neighbors.update(rule.counter_nodes)
            for abstraction_id in rule.abstraction_ids:
                neighbors.update(by_abstraction[abstraction_id])
        for source, targets in links.items():
            for target in targets:
                links.setdefault(target, set()).add(source)
        return links

    def _bm25(self, terms: list[str], candidates: list[CorpusRule]) -> dict[str, float]:
        n = len(self._pool) or 1
        scores: dict[str, float] = {}
        for rule in candidates:
            tokens = self._docs[rule.rule_id]
            counts = {term: tokens.count(term) for term in terms}
            if not any(counts.values()):
                continue
            score = 0.0
            for term, count in counts.items():
                if not count:
                    continue
                idf = (n - self._df.get(term, 0) + 0.5) / (self._df.get(term, 0) + 0.5)
                norm = 1 - BM25_B + BM25_B * self._doc_len[rule.rule_id] / self._avg_len
                score += idf * count * (BM25_K1 + 1) / (count + BM25_K1 * norm)
            scores[rule.rule_id] = score
        return scores

    def _proximity(
        self, seeds: list[str], candidates: list[CorpusRule]
    ) -> dict[str, float]:
        """1/(1+hop) from each candidate to the nearest seed, seeds included."""
        seed_set = set(seeds)
        proximity = {seed: 1.0 for seed in seeds}
        for rule in candidates:
            if rule.rule_id in seed_set:
                continue
            linked = self._adjacency.get(rule.rule_id, set())
            if linked & seed_set:
                proximity[rule.rule_id] = 0.5
                continue
            for neighbor in linked:
                if self._adjacency.get(neighbor, set()) & seed_set:
                    proximity[rule.rule_id] = 1.0 / 3.0
                    break
        return proximity

    def retrieve(
        self, query: str, *, domain: str | None = None, top_k: int = TOP_K
    ) -> list[CorpusRule]:
        """The rules that match ``query``, best first, above the floor.

        The RELEVANCE_FLOOR gates on the BM25 match strength relative to
        the best match, so it judges how well a rule matches the query,
        never its rank (MTY-1215). The fused score orders the survivors.
        """
        terms = _tokenize(query)
        candidates = [
            rule
            for rule in self._pool
            if (domain is None or rule.domain == domain)
            and context_allows(rule, query)
        ]
        keyword = self._bm25(terms, candidates)
        if not keyword:
            return []
        best = max(keyword.values())
        strength = {rule_id: score / best for rule_id, score in keyword.items()}
        by_id = {rule.rule_id: rule for rule in candidates}
        base = {
            rule_id: W_KEYWORD * strength[rule_id]
            + W_SEVERITY * SEVERITY_WEIGHTS.get(by_id[rule_id].severity, 0.5)
            + W_CONFIDENCE
            * CONFIDENCE_WEIGHTS.get(by_id[rule_id].confidence or "", 0.6)
            for rule_id in strength
            if strength[rule_id] >= RELEVANCE_FLOOR
        }
        seed_ids = [
            rule_id
            for rule_id, _ in sorted(
                base.items(), key=lambda item: item[1], reverse=True
            )[:PROXIMITY_SEEDS]
        ]
        proximity = self._proximity(seed_ids, candidates)
        final = {
            rule_id: score + W_GRAPH * proximity.get(rule_id, 0.0)
            for rule_id, score in base.items()
        }
        kept = [
            by_id[rule_id]
            for rule_id, score in sorted(
                final.items(), key=lambda item: item[1], reverse=True
            )
            if score >= RELEVANCE_FLOOR
        ]
        return kept[:top_k]


def build_index(rules: list[CorpusRule]) -> RuleIndex:
    """Build an index over the given rules; tests use this with fixtures."""
    return RuleIndex(rules)


@lru_cache(maxsize=1)
def _default_index() -> RuleIndex:
    return RuleIndex(load_corpus())


def rule_count(block: str) -> int:
    """The rules one rendered block lists."""
    return sum(1 for line in block.splitlines() if line.startswith("- "))


def retrieve(
    query: str, *, domain: str | None = None, top_k: int = TOP_K
) -> list[CorpusRule]:
    """Search the shipped corpus with the default index."""
    return _default_index().retrieve(query, domain=domain, top_k=top_k)


def prompt_rule_context(text: str) -> str | None:
    """The rendered rule block for one user prompt, or ``None``."""
    block = render_rules(_default_index().retrieve(text), PROMPT_HEADER)
    return block or None


def always_on_rule_context() -> str | None:
    """The always-on block injected once per session, or ``None``.

    Editorial and print layout rules stay out: they match print work, not
    every coding session (MTY-1215).
    """
    pool = [
        rule
        for rule in _default_index().rules
        if (rule.mandatory or rule.applicability_scope)
        and rule.rule_id not in ALWAYS_ON_EXCLUDED
    ]
    block = render_always_on(select_always_on(pool, at="prompt"))
    return block or None


def _relative_name(path: str, root: str | None) -> str:
    """The file's name relative to the project root, extension stripped.

    Without a root, or for a path outside the root, only the file name
    remains: directories above the project never enter the query, and
    neither does the extension (MTY-1215).
    """
    candidate = Path(path)
    if root:
        if candidate.is_absolute():
            try:
                candidate = candidate.relative_to(Path(root))
            except ValueError:
                return candidate.stem
    else:
        return candidate.stem
    return " ".join(part for part in candidate.with_suffix("").parts if part)


def _file_head(location: Path) -> str:
    """The first lines of a file, or ``""`` when it cannot be read."""
    try:
        with location.open(encoding="utf-8", errors="replace") as handle:
            lines: list[str] = []
            size = 0
            for line in handle:
                lines.append(line)
                size += len(line)
                if len(lines) >= FILE_HEAD_LINES or size >= FILE_HEAD_CHARS:
                    break
            return " ".join(lines)
    except OSError:
        return ""


def file_rule_context(path: str, root: str | None = None) -> str | None:
    """The rendered rule block for one file the agent reads or writes.

    The query is the file's name relative to the project root plus the
    file's first lines; the absolute path never enters it (MTY-1215).
    """
    name = _relative_name(path, root)
    location = Path(path)
    if root and not location.is_absolute():
        location = Path(root) / location
    query = " ".join(part for part in (name, _file_head(location)) if part)
    block = render_rules(_default_index().retrieve(query), _FILE_HEADER)
    return block or None
