# 0023 The governor's surviving rules and its off switches

Lab citations name files under the `cli-lab` tree.

## Decision

The governor ships as plugins over the harness hooks, not as a service: a
per-session governor service on `ProcessServices` stays unbuilt. No score is
thresholded before positive controls in real traffic and measured calibration
[lab `docs/adr/0029-session-mind-and-governor-steering.md:55-58`].

Each bundled plugin has one setting that turns it off: `config.json` under the
plugin's store for steer, watcher, checks, reader and entity, and `config.toml`'s
`native_governance_enabled` plus the per-folder mode for gates. The pilot binds
no hook. Kill switches fire in one order, steer gate, reader, enforcer, and
removing a seat leaves the core's verdicts alone [lab
`docs/adr/0029-session-mind-and-governor-steering.md:51-53`].

| Plugin | Switch | Default | Off means |
| --- | --- | --- | --- |
| mistty-steer | `enabled` in `config.json` | on | a steer is not refused for a missing grant |
| mistty-reader | `url` empty in `config.json` | off | off once per session, nothing spawned |
| mistty-enforcer | `url` in `config.json` | off | the turn is not judged |
| mistty-entity | `url` empty in `config.json` | off | the Scribe stays off |
| mistty-checks | `enabled` in `config.json` | on | no turn record, no send-back |
| mistty-watcher | `enabled` in `config.json` | on | no card, no notice, no push |
| mistty-gates | the per-folder mode, `native_governance_enabled` | off | no mode set means the gate is off |
| mistty-pilot | none: it binds no hook | on | nothing runs unless the operator runs it |

Claim A: "A grammar-bound small model, Mistral Small 4 by default and any
OpenAI-compatible endpoint from plugin config, does one narrow job well enough
to keep: classify, extract typed fields, return IDs." It dies under 0.8 Scribe
precision on 100 labeled lines, or a keyword fallback within 5 points of recall
after compaction.

Claim B: "Code, small models and a mid-size model on call catch the 2026-10-09
incidents before harm, for far less than the lead costs." It dies if one of the
five damage calls gets through on replay, or the reader goes two weeks without a
new risk code; the replay half is UNTESTED on 3.x.

Claim C: "Steers from the governor help the lead more than they hurt." It dies
if disruptions equal or outnumber recoveries, over 20% of steers were already
done when sent, or a steer is followed by a damage call. The thesis carries its
own limit: 6 of the 9 semantic defects are settled by code reasoning only.

Open decision: the projection mask. No mask ships, because a `pre_llm` result is
the union of continue and skip only, so a mask pin is a new core hook field. G9b
stays parked until the owner approves the mask, and no deadline follows.

Figures: the measured day cost is $1.70 over a 23.8145 hour window, most jobs
need no model, and the withdrawn figures are not restated here.

## Rationale

The decisions were made slice by slice, and one record names what survived.

## Agent Guidance

- Turn a plugin off through its setting; never edit a hook to disable it.
- Add a governor behavior as a plugin with a switch, not as a core service.

## Flag To User When

- A change would add a threshold or gate a score.
- A change would give an off switch a second owner.
- A change would wire the projection mask before the owner approves it.
