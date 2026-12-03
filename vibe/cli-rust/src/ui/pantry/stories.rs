//! The embedded sheet stories: the 43 pure sheets ported from 2.x plus the
//! first component-leaf sheet.
//!
//! Embedded at compile time, so the pantry never reads or paints a filesystem
//! path. The eight sheets that use al_*/turn_order components stay out until
//! those components port.

/// `(name, sheet text)` pairs, sorted by name.
pub const SHEETS: &[(&str, &str)] = &[
    ("approval-card", include_str!("../../../pantry/stories/approval-card.html")),
    ("banner", include_str!("../../../pantry/stories/banner.html")),
    ("banner-cat", include_str!("../../../pantry/stories/banner-cat.html")),
    ("bottom-bar", include_str!("../../../pantry/stories/bottom-bar.html")),
    ("chat-bubble", include_str!("../../../pantry/stories/chat-bubble.html")),
    ("command_palette", include_str!("../../../pantry/stories/command_palette.html")),
    ("command-palette", include_str!("../../../pantry/stories/command-palette.html")),
    ("completion-popup", include_str!("../../../pantry/stories/completion-popup.html")),
    ("composer", include_str!("../../../pantry/stories/composer.html")),
    ("feedback-bar", include_str!("../../../pantry/stories/feedback-bar.html")),
    ("fraction-bar", include_str!("../../../pantry/stories/fraction-bar.html")),
    ("hint-row", include_str!("../../../pantry/stories/hint-row.html")),
    ("home", include_str!("../../../pantry/stories/home.html")),
    ("info-menu", include_str!("../../../pantry/stories/info-menu.html")),
    ("ledger", include_str!("../../../pantry/stories/ledger.html")),
    ("loading-line", include_str!("../../../pantry/stories/loading-line.html")),
    ("log-level-picker", include_str!("../../../pantry/stories/log-level-picker.html")),
    ("mentions", include_str!("../../../pantry/stories/mentions.html")),
    ("model-picker", include_str!("../../../pantry/stories/model-picker.html")),
    ("notice-bar", include_str!("../../../pantry/stories/notice-bar.html")),
    ("order_row", include_str!("../../../pantry/stories/order_row.html")),
    ("question-overlay", include_str!("../../../pantry/stories/question-overlay.html")),
    ("recording-indicator", include_str!("../../../pantry/stories/recording-indicator.html")),
    ("resume-picker", include_str!("../../../pantry/stories/resume-picker.html")),
    ("rewind", include_str!("../../../pantry/stories/rewind.html")),
    ("scrollbar", include_str!("../../../pantry/stories/scrollbar.html")),
    ("shortcuts-bar", include_str!("../../../pantry/stories/shortcuts-bar.html")),
    ("status-menu", include_str!("../../../pantry/stories/status-menu.html")),
    ("status-row", include_str!("../../../pantry/stories/status-row.html")),
    ("statusline", include_str!("../../../pantry/stories/statusline.html")),
    ("subagent-list", include_str!("../../../pantry/stories/subagent-list.html")),
    ("subagent-overlay", include_str!("../../../pantry/stories/subagent-overlay.html")),
    ("theme-picker", include_str!("../../../pantry/stories/theme-picker.html")),
    ("thinking-line", include_str!("../../../pantry/stories/thinking-line.html")),
    ("toast", include_str!("../../../pantry/stories/toast.html")),
    ("todo", include_str!("../../../pantry/stories/todo.html")),
    ("tools-hub", include_str!("../../../pantry/stories/tools-hub.html")),
    ("transcript-diff", include_str!("../../../pantry/stories/transcript-diff.html")),
    ("transcript-entry", include_str!("../../../pantry/stories/transcript-entry.html")),
    ("view-tabs", include_str!("../../../pantry/stories/view-tabs.html")),
    ("work-log", include_str!("../../../pantry/stories/work-log.html")),
    ("workflow-dock", include_str!("../../../pantry/stories/workflow-dock.html")),
    ("workflow-progress", include_str!("../../../pantry/stories/workflow-progress.html")),
    ("workflow-takeover", include_str!("../../../pantry/stories/workflow-takeover.html")),
];

use super::{markup, Story};
use super::markup_components::MarkupComponents;

/// Every embedded sheet as a pantry story.
pub fn catalog() -> Vec<Story> {
    SHEETS
        .iter()
        .map(|(name, text)| Story::sheet(markup::story_from_text(name, text, &MarkupComponents)))
        .collect()
}
