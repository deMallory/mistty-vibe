//! Folding one entry or group open or shut, the same in the conversation and the Sessions page preview.

use std::collections::HashSet;

use super::fold::{self, Disclosure};
use super::grouping::KEY_PREFIX;
use super::{Transcript, TURN_DETAILS_PREFIX};
use crate::server::HistoryEntry;
use crate::utils::clean::clean_output;

impl Transcript {
    /// Fold `id` open or shut in `expanded`; `None` when it does not fold, else whether it opened.
    pub fn toggle_fold(&self, expanded: &mut HashSet<String>, id: &str) -> Option<bool> {
        if super::is_paste_key(id) {
            return self.toggle_paste(expanded, id);
        }
        if !self.is_expandable(id) {
            return None;
        }
        let lone = self.group_of(id).is_none();
        let flip = !expanded.remove(id);
        let reveal = flip != self.opens_unfolded(id);
        // A lone call carries its fold into the group a later call may open under its id.
        if lone && !id.starts_with(TURN_DETAILS_PREFIX) && !id.starts_with(KEY_PREFIX) {
            let group_key = format!("{KEY_PREFIX}{id}");
            expanded.remove(&group_key);
            if reveal {
                expanded.insert(group_key);
            }
        }
        if flip {
            expanded.insert(id.to_owned());
        }
        Some(reveal)
    }

    /// Cycle `id` through collapsed, preview, expanded; `None` when it does not fold.
    /// `peek_cut` says the entry's own body outgrows the preview, so a long body's
    /// first cycle lands on the preview instead of full.
    pub fn cycle_fold(
        &self,
        expanded: &mut HashSet<String>,
        id: &str,
        peek_cut: bool,
    ) -> Option<Disclosure> {
        // A paste placeholder toggles open/shut with no preview, like `toggle_fold`.
        if super::is_paste_key(id) {
            let opened = self.toggle_paste(expanded, id)?;
            return Some(if opened {
                Disclosure::Expanded
            } else {
                Disclosure::Collapsed
            });
        }
        if !self.is_expandable(id) {
            return None;
        }
        // A question defaults open, so its id in `expanded` means folded: it toggles, with no preview.
        if self.opens_unfolded(id) {
            let opened = self.toggle_fold(expanded, id)?;
            return Some(if opened {
                Disclosure::Expanded
            } else {
                Disclosure::Collapsed
            });
        }
        let next = Disclosure::of(expanded, id).cycle(peek_cut);
        let lone = self.group_of(id).is_none();
        // A lone call carries its disclosure into the group a later call may open
        // under its id; a group body is many rows, so the carried state skips the preview.
        if lone && !id.starts_with(TURN_DETAILS_PREFIX) && !id.starts_with(KEY_PREFIX) {
            let carried = match next {
                Disclosure::Preview => Disclosure::Expanded,
                other => other,
            };
            carried.apply(expanded, &format!("{KEY_PREFIX}{id}"));
        }
        next.apply(expanded, id);
        Some(next)
    }

    /// Whether `id` is a tool result whose body outgrows the preview cut.
    pub fn body_outgrows_preview(&self, id: &str) -> bool {
        let Some(&index) = self.indices.get(id) else {
            return false;
        };
        let Some(stored) = self.entries.get(index) else {
            return false;
        };
        let HistoryEntry::Effect(effect) = &stored.typed else {
            return false;
        };
        let body = effect.body();
        if !body.is_empty() {
            return fold::outgrows_preview(&body);
        }
        stored
            .attached_output
            .as_deref()
            .is_some_and(|output| clean_output(output).lines().count() > fold::PREVIEW_MAX)
    }

    /// Whether navigation mode can fold `id`: an expandable entry, or a prompt holding a collapsed paste.
    pub fn folds(&self, id: &str) -> bool {
        self.is_expandable(id) || self.holds_paste(id)
    }
}
