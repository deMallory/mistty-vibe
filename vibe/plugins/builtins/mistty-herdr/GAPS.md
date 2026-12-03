# mistty-herdr: known gaps

| Event | What the pane shows |
| --- | --- |
| Interrupted turn | Stays `working` until the next turn ends (no hook fires) |
| Approval refused or question cancelled | Stays `blocked` until the turn ends; `working` comes back only when a tool runs |
| Crash | Never released: no `session_end` fires |
| Blocked message | Vibe's notification text, not the request title |
