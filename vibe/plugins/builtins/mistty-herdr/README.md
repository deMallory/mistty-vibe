# mistty-herdr

Tells your herdr pane what the Vibe session is doing: working while a turn runs, blocked on an approval or a question, idle when the turn ends. It attaches `vibe --resume <id>` so herdr can bring the session back, and releases the pane when you quit.

Outside a herdr pane (no `HERDR_ENV=1`) every hook exits at once.

Install from the hub root: `python3 scripts/install.py mistty-herdr`, then start a new session. Needs `python3` on the PATH.

What the pane gets wrong on Vibe 3.1.4: [GAPS.md](GAPS.md).

Unofficial community project: not affiliated with or endorsed by Mistral AI. The Mistral name, trademarks and logos are the property of Mistral AI.
