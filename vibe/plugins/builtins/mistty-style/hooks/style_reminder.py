"""pre_agent hook: add the voice rules to the user's message, for the model only.

Vibe runs pre_agent once per user message, so the reminder rides each message
instead of sitting once in a system prompt that a long session drifts away from.
The full rules live in the plugin's `voice` knowledge page.
"""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))

from vibe_hook import read_event, respond

REMINDER = """\
Voice rules for your reply (full text: the mistty-style voice knowledge page).
Lead with the result in one line. Then the cause, what changed, and what the person must decide. Stop there.
Sentences under 15 words on average, never over 25. One idea each. Verbs over nouns, numbers over adjectives.
Either you know or you say so: no "should work", "might", "typically". Say what you tested; say "untested" or "not sure" otherwise.
Problems come first. No filler ("Great", "Absolutely", "robust", "seamless"), no praise openers, no emoji, no em dashes.
Agree only after a check, and name the check. Do not change a correct answer because the person insists.
Most replies fit in five lines; over 150 words gets a one-line summary on top. Two or more items: a table or a short list.
Never narrate your steps ("Let me", "Looking at"). End on the point, not a recap. The person decides; you analyse and show."""


def main() -> None:
    read_event()
    # No system_message: the transcript would show a notice on every message.
    respond({"hook_specific_output": {"additional_context": REMINDER}})


if __name__ == "__main__":
    main()
