---
name: vibe-tui-controls
description: Every surface shows the keys it answers. Use when adding or changing a modal, picker, dock, overlay or any key handler in vibe/cli-rust.
metadata:
  display-name: Vibe TUI Controls
  short-description: Every surface shows the keys it answers
  default-prompt: Use $vibe-tui-controls so every surface you touch shows its keys.
---

# Vibe TUI Controls

A key nobody can see is a key nobody presses. Every surface that takes keys shows them.

## Rules

- A surface that owns keys paints a hint row: a modal's footer, a picker's last row, the dock's hint lines. Key and label from the `hints` vocabulary, joined by two spaces.
- The hints follow the state. A key the current mode or row would refuse stays off the row: `x stop` shows only while the selection can stop, `r resume` only while it can resume.
- An action's answer never covers the hints. It goes on its own row above them, or in a notice. The keys stay on show while the answer reads.
- A new key in a handler adds its hint in the same change. A key removed drops its hint.
- When the row cannot fit every hint, wrap to a second row before dropping one where the surface has the room. Keep the order: the mode's moves first, then its actions, then the close hint last.
- Hints read like the style guide: the `key` const names (`Enter`, `Esc`, `↑↓/Tab`), one or two words per `action`, no sentence.

## Where it lives

- Rust: `src/hints.rs` owns the vocabulary (`key::` and `action::` consts, `Hint`, `hints::CLOSE`). `src/ui/hint_line.rs::draw_footer` is the shared box footer: it wraps the hints upward inside the border, so a new modal builds its own `hints(app)` and calls it.
- A test for the surface asserts its hint row names the keys the mode answers.
