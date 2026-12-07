"""Rows for `session_logging.search_homes`, which this plugin owns.

The person's own home is always searched; the homes config.toml lists are
searched too, so sessions from before a home move stay reachable. Without the
setting, only this home is.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-sessions
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "tests"))
sys.path.insert(0, str(PLUGIN / "lib"))

import session_store  # noqa: E402
from test_sessions import Isolated, write_session  # noqa: E402


class SearchHomes(Isolated):
    def other_home(self) -> Path:
        """A second Vibe home holding one session the first home does not."""
        home = Path(self.tmp.name) / "second-home"
        write_session(
            home,
            "old1",
            title="Before the move",
            bumped_at="2026-11-28T10:00:00+00:00",
            entries=[
                {
                    "createdAt": "1000",
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "an older prompt about rollout"}
                    ],
                }
            ],
        )
        return home

    def exported(self, value: object) -> None:
        path = self.home / "mistty-hub" / "mistty-sessions" / "config-tables.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"session_logging.search_homes": value}), encoding="utf-8"
        )

    def test_the_homes_config_lists_are_searched(self) -> None:
        other = self.other_home()
        self.exported([str(other)])

        titles = [row["title"] for row in session_store.list_sessions()]

        self.assertEqual(titles, ["Before the move"])

    def test_a_message_in_another_home_is_found(self) -> None:
        other = self.other_home()
        self.exported([str(other)])

        found = session_store.search_sessions("older prompt")

        self.assertEqual([row["session_id"] for row in found], ["old1"])

    def test_the_owning_home_is_read_for_the_transcript(self) -> None:
        other = self.other_home()
        self.exported([str(other)])

        read = session_store.read_session("old1")

        assert read is not None
        self.assertEqual(read["session_id"], "old1")

    def test_no_setting_searches_this_home_alone(self) -> None:
        self.other_home()

        self.assertEqual([row["title"] for row in session_store.list_sessions()], [])

    def test_a_value_that_is_no_list_searches_this_home_alone(self) -> None:
        self.other_home()
        self.exported("~/.vibe")

        self.assertEqual([row["title"] for row in session_store.list_sessions()], [])

    def test_a_home_listed_twice_is_searched_once(self) -> None:
        self.exported([str(self.home), str(self.home)])
        self.store()

        self.assertEqual(len(session_store.list_sessions()), 3)
