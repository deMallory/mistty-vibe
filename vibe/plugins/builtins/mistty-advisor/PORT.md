# Port notes: 2.x `vibe/core/advisor/` to this plugin

Ported from tag `mistty-2.x-freeze` (`git show mistty-2.x-freeze:<path>`):

| 2.x file | Here | Change |
|---|---|---|
| `_policies.py` | `lib/policies.py` | pydantic models dropped for a stdlib dataclass; prompts verbatim |
| `_sydd.py` | `lib/scorer.py` (`score_document`) | httpx/async replaced with stdlib `urllib`, proxies disabled for the local server; connect-retry loop dropped, the scorer is one bounded attempt |
| `_models.py` | `lib/scorer.py` (record dicts) | pydantic dropped; same fields, one JSON line per record |
| `_writer.py` | `lib/scorer.py` (`append_line`) | side log at `<store root>/mistty-advisor/scores/<session>.jsonl` |
| `_runner.py` | `hooks/advisor.py` (`spawn_scorer`) | the in-flight bound and pending queue are dropped: each event spawns its own detached scorer, the hook never waits |
| `_server.py` | none | the in-process supervisor is dropped: the plugin never starts or stops the scorer server, the URL comes from config only |

Hook code and scorer run under bare system python3: stdlib only, no pyyaml, no
pydantic, no new dependency.
