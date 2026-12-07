---
name: watcher-playbook
description: The nine rules a watcher session follows while it monitors a live lead session, each written by an incident from the three watchers that covered lead session eee61cc9 on 2026-10-09. Load it when watching another session, reading the card mistty-watcher injects, or raising a notice about uncommitted work, an unanswered ask, an open wait or a silent ledger.
---

# Watcher playbook

A watcher reads and relays; it does not build in the lead's worktree and does not
claim what it did not see. The nine rules below are each one incident, quoted from
`docs/research/watcher-playbook.md` in the lab tree, section "The rules, one per
line, each with its incident". The card this plugin injects names the source of
every field, and the incident log is the record the rules ask for.

| Rule | Wording | Incident it came from | Source |
| --- | --- | --- | --- |
| 1 | **Steer a stop; queue the rest.** | "At 21:42:55 the user said No to an amend on #330; monitorB queued a no-amend relay at 21:43:13 and said it 'lands in time'; the lead force-pushed #330 at 21:44:56, before the relay could arrive. A steer sent at 21:43 would have landed first." | `docs/research/watcher-playbook.md:11` |
| 2 | **Compare a journal entry's stamp to its arrival before calling the lead idle.** | "Journal chunk files flush up to 13 min late, so the newest entry can describe a lead that is already running. Observer C raised two false idle alarms, at 00:20 and 00:36 on 10-10, off entries that had only just arrived." | `docs/research/watcher-playbook.md:13` |
| 3 | **Check git state before warning about a planned command.** | "The lead ran `git stash -u` on J's work at 19:49:21; monitorB's digest at 19:52:11 still called it a plan, 3 min after it ran, and warned about a move already done." | `docs/research/watcher-playbook.md:15` |
| 4 | **Reread the lead's last minute before sending a relay.** | "monitorB noted the stray sed break in state.rs at 20:01:36 and relayed it at 20:02:20; the lead had caught the break itself at 20:01:31 and fixed it at 20:02:12, 8 s before the relay arrived." | `docs/research/watcher-playbook.md:17` |
| 5 | **Keep watching while the lead is idle.** | "From 16:50 to 18:48 the lead sat idle and review relays went unsent; #321 merged at 18:44 with the graph-lock race, later fixed as MTY-517. monitorA had also ended its loop at 13:20, leaving slice V to ship unwatched until 15:07." | `docs/research/watcher-playbook.md:19` |
| 6 | **Check claimed authority against the user's own words.** | "The lead force-pushed #330 'per the owner's review request' at 21:44:56; the 21:36:30 relay asked for a review fix before merge and said nothing about a push. No watcher compared the claim to the text it cited." | `docs/research/watcher-playbook.md:21` |
| 7 | **Keep a running incident log.** | "None of the three watchers logged incidents as they happened, so the day's record was rebuilt from the journals after the fact, and the rebuilds disagreed: who caught the 20:01 sed, whether the stash came after a warning, what the load numbers were. A line written at the time outranks a reconstruction." | `docs/research/watcher-playbook.md:23` |
| 8 | **Run no builds or tests on a loaded machine.** | "monitorB read the no-builds rule at 18:30:40, then ran cargo test and pytest at 18:34 to 18:37 and a full backend_contract at 19:26, on a machine whose load ran 85 to 202 between 19:31 and 20:25; the lead then attributed its flakes to the workers, which do not build." | `docs/research/watcher-playbook.md:25` |
| 9 | **See the mutation-check record before relaying "verified" on a fix.** | "On 10-09 the monitors relayed a test that passed without the fix and a race test that proved nothing; a mutation check would have caught both before the relay. At 23:56 the Claude monitor also read the lead's on-purpose mutation as a regression for about 5 min, because nothing marked the window: red runs inside an announced mutation window are expected, not a regression." | `docs/research/watcher-playbook.md:27` |

## What the plugin does for these rules

| The plugin gives the watcher | Which rule it serves |
| --- | --- |
| The card's `head` line: branch, sha and the staged, unstaged and untracked counts from one git probe at the session's own folder | 2 and 3: the journal is not the only clock, and a stash or a reset shows in the tree |
| The card's `facts as of` line: the newest mtime of every store file read, so a stale card reads as stale | 2: an entry that arrived late carries its own stamp |
| One notice per episode, in the incident log with its evidence, and one phone push when a channel is configured | 4, 5 and 7: the notice names what was seen and when, and the log outranks a reconstruction |
| The `mind` word and its `since` stamp, and the store's word rather than the model's | 2 and 5: idle is read, not assumed |
| Nothing that runs a build, a test or a mutation check | 8 and 9: those stay the watcher's judgment, and rule 9's record is a file to read, never a run in the lead's worktree |

## What the plugin does not do

| Limit | Why |
| --- | --- |
| It runs only when an event fires; there is no timer and no poller | The card's rule forbids a poller, so a wait that opens and sees no event is noticed at the next event. A core event feed or an approved detached timer would close this |
| It reads the store's four words plus `archived`, not the five the peer tool answers | The store is what a hook can read; call `list_sessions` for the authoritative word, then compare |
| It sends nothing until `phone_command` is configured | No channel ships; the seam takes an argv list and never a shell |

One quote is edited: rule 6's incident in the lab note names a person, and this repo's leak guard refuses a commit that carries a personal name, so the quote here says "the owner's review request". The rule and the rest of the incident are unchanged.
