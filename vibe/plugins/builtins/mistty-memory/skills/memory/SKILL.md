---
name: memory
description: Store, list or forget a Mistty memory record. Use when the user states a rule, a preference, a correction or a fact to keep ("remember", "always", "never", "from now on"), or asks what is remembered or to forget something.
user-invocable: true
allowed-tools: bash
---

# Memory

Records are kept per repo, or for every repo with `--scope global`. The ones that match a later message come back to you as context on their own. You only store, list and forget.

The CLI sits at `../../bin/mistty-memory.py` from this skill's base directory. Run it with `python3` and the absolute path.

## Store

Store a record when the user states something to keep across sessions. One fact per record, in the user's sense, in one sentence.

```bash
python3 <base>/../../bin/mistty-memory.py add --type rule --subject no-full-suite \
  --statement "Run only the targeted tests, never the full suite." \
  --why "The full suite takes ten minutes." --how "Pass test paths to pytest."
```

| Field | Rule |
| --- | --- |
| `--type` | rule, preference, correction, decision, project_fact or reference |
| `--subject` | a kebab-case slug; the same type, scope and subject is the same record |
| `--statement` | the fact, stated plainly |
| `--why`, `--how` | optional; `--how` is shown with the record when it comes back |
| `--scope` | repo by default; global only when the user says it holds everywhere |

The CLI answers with one line:

| Answer | Meaning |
| --- | --- |
| `stored` | a new record |
| `seen again` | the same record, or one with the same or near-same words; its count went up |
| `contested` | close to a record but not the same, often a negation or a number; both are kept, tell the user |
| `refused` | the user forgot that record; do not store it again unless they ask |

Never store a secret, a token, or anything the user did not state as worth keeping.

## List and forget

```bash
python3 <base>/../../bin/mistty-memory.py list
python3 <base>/../../bin/mistty-memory.py forget <key-or-hash>
```

Forget only when the user asks. A forgotten record stays in the log but never comes back.
