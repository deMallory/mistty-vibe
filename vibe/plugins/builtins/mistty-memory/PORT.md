# mistty-memory: port from 2.x

| 2.x part | 3.1.4 | Kept or lost |
| --- | --- | --- |
| Record: `type/scope/subject` key, statement, why, how to apply, status, hashes, count | JSON line in `lib/memory_store.py` | Kept, without pydantic |
| Append-only JSONL per repo hash; worktrees share the main checkout's | CLI and hook | Kept; global records get their own folder |
| Dedup tiers 1 and 2: same key, same normalised words | `add` | Kept |
| Dedup tier 3: word Jaccard, 0.9 same, 0.7 contested, negation and number flips | `add` | Kept; exact over every live record, MinHash shortlist dropped |
| Contested records held for the user | `add`, `list` | Kept; never recalled |
| `memory_forget.py`: close with no successor, refuse it again | `forget` | Kept |
| Session-start recall of `rule` records, most seen first | `pre_agent`, main only | Changed: per message, every type, BM25, 8 records, 6000 chars |
| `recalled.jsonl`: no second copy on resume | per-session sent list | Kept per session id; untested on fork |
| Post-turn capture scorer and `candidates.jsonl` | none | Lost: the model stores through the skill |
| Checked records: reply regex, command pattern, path glob | none | Lost: no `check` field, no refusals |

The one-shot MEMORY.md import is kept as `import`, for any markdown index. Also lost: `measures.jsonl`, and the report and eval scripts.
