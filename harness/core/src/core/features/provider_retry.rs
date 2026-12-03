use serde::{Deserialize, Serialize};

use crate::core::config::ProviderRetrySettings;
use crate::core::wire::tool::ProtocolError;

/// The wait after the first failure. Each later failure doubles it.
const FIRST_DELAY_MS: u64 = 2_000;
/// The longest wait between two attempts, so a recovered provider is found
/// within a minute.
const MAX_DELAY_MS: u64 = 60_000;

/// Why the turn waits for the model provider. The names match the clients'
/// retry categories, so the Runtime shows them as they are.
#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub(crate) enum ProviderWaitReason {
    RateLimited,
    ServerError,
    TimedOut,
    Connection,
    Unknown,
}

impl ProviderWaitReason {
    /// The Runtime classifies the failure, so the Core never parses provider
    /// messages. A category it does not send reads as `Unknown`.
    fn of(error: &ProtocolError) -> Self {
        error
            .details
            .get("retryCategory")
            .cloned()
            .and_then(|category| serde_json::from_value(category).ok())
            .unwrap_or(Self::Unknown)
    }
}

/// A model call that failed with a retryable provider error and waits to be
/// sent again.
///
/// The turn stays active with this call pending. The Runtime holds the call
/// until `not_before_unix_ms`, so the Core never reads a clock: the time came in
/// with the failure.
#[derive(Clone, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub(crate) struct ProviderRetry {
    /// Failed calls so far, counting the one this retry replaces.
    pub(crate) attempt: u32,
    pub(crate) first_failed_at_unix_ms: u64,
    pub(crate) not_before_unix_ms: u64,
    pub(crate) reason: ProviderWaitReason,
}

impl ProviderRetry {
    /// The retry after `error`, or `None` when the turn must fail instead.
    ///
    /// `previous` is the retry the failed call was itself, if any. Without
    /// settings every failure ends the turn, which is how sessions recorded
    /// before this policy replay.
    pub(crate) fn after_failure(
        settings: Option<ProviderRetrySettings>,
        previous: Option<&Self>,
        error: &ProtocolError,
        now_unix_ms: u64,
    ) -> Option<Self> {
        let settings = settings?;
        if !error.retryable {
            return None;
        }
        let attempt = previous.map_or(1, |previous| previous.attempt.saturating_add(1));
        let first_failed_at_unix_ms =
            previous.map_or(now_unix_ms, |previous| previous.first_failed_at_unix_ms);
        let backoff = FIRST_DELAY_MS
            .saturating_mul(1_u64 << (attempt - 1).min(16))
            .min(MAX_DELAY_MS);
        let delay = backoff.max(retry_after_ms(error).unwrap_or(0));
        let not_before_unix_ms = now_unix_ms.saturating_add(delay);
        if not_before_unix_ms.saturating_sub(first_failed_at_unix_ms) > settings.max_wait_ms {
            return None;
        }
        Some(Self {
            attempt,
            first_failed_at_unix_ms,
            not_before_unix_ms,
            reason: ProviderWaitReason::of(error),
        })
    }
}

/// The provider's own `Retry-After`, when the Runtime passed it on.
fn retry_after_ms(error: &ProtocolError) -> Option<u64> {
    error.details.get("retryAfterMs")?.as_u64()
}

#[cfg(test)]
mod tests {
    use serde_json::{Value, json};

    use super::*;

    const NOW: u64 = 1_700_000_000_000;

    fn settings(max_wait_ms: u64) -> Option<ProviderRetrySettings> {
        Some(ProviderRetrySettings { max_wait_ms })
    }

    fn error(code: &str, retryable: bool, details: Value) -> ProtocolError {
        ProtocolError {
            code: code.to_string(),
            message: "provider failed".to_string(),
            retryable,
            details,
        }
    }

    #[test]
    fn the_wait_doubles_up_to_a_minute() {
        let failure = error("model_stream_failed", true, Value::Null);
        let mut previous: Option<ProviderRetry> = None;
        let mut delays = Vec::new();
        for _ in 0..7 {
            let retry =
                ProviderRetry::after_failure(settings(3_600_000), previous.as_ref(), &failure, NOW)
                    .expect("the outage is inside the budget");
            delays.push(retry.not_before_unix_ms - NOW);
            previous = Some(retry);
        }
        assert_eq!(
            delays,
            [2_000, 4_000, 8_000, 16_000, 32_000, 60_000, 60_000]
        );
        assert_eq!(previous.as_ref().map(|retry| retry.attempt), Some(7));
        assert_eq!(
            previous.map(|retry| retry.reason),
            Some(ProviderWaitReason::Unknown)
        );
    }

    #[test]
    fn a_retry_after_longer_than_the_backoff_wins() {
        let failure = error(
            "model_stream_failed",
            true,
            json!({"retryCategory": "rate_limited", "retryAfterMs": 30_000}),
        );
        let retry = ProviderRetry::after_failure(settings(3_600_000), None, &failure, NOW)
            .expect("the outage is inside the budget");
        assert_eq!(retry.not_before_unix_ms, NOW + 30_000);
        assert_eq!(retry.reason, ProviderWaitReason::RateLimited);
    }

    #[test]
    fn the_turn_fails_without_settings_on_a_final_error_or_past_the_budget() {
        let retryable = error("model_stream_failed", true, Value::Null);
        assert_eq!(
            ProviderRetry::after_failure(None, None, &retryable, NOW),
            None
        );
        assert_eq!(
            ProviderRetry::after_failure(
                settings(3_600_000),
                None,
                &error("model_stream_failed", false, Value::Null),
                NOW
            ),
            None
        );
        let first = ProviderRetry::after_failure(settings(10_000), None, &retryable, NOW)
            .expect("the first wait fits");
        let later = NOW + 9_000;
        assert_eq!(
            ProviderRetry::after_failure(settings(10_000), Some(&first), &retryable, later),
            None
        );
    }
}
