use super::*;

#[test]
fn narration_summarize_params_go_out_camelcase() {
    let params = NarrationSummarizeParams {
        session_id: "s1".into(),
        user_message: "hello".into(),
        assistant_text: "hi there".into(),
        error: None,
        message_id: Some("m1".into()),
    };
    let json = serde_json::to_value(&params).unwrap();
    assert_eq!(json["sessionId"], "s1");
    assert_eq!(json["userMessage"], "hello");
    assert_eq!(json["assistantText"], "hi there");
    assert_eq!(json["error"], Value::Null);
    assert_eq!(json["messageId"], "m1");
}

#[test]
fn is_steer_matches_governor_and_turn_steer_sources() {
    let entry =
        |source: &str| serde_json::json!({"type": "message", "role": "user", "source": source});
    assert!(is_steer(&entry("turn_steer")));
    assert!(is_steer(&entry("governor")));
    assert!(!is_steer(&entry("turn_start")));
    assert!(!is_steer(&Value::Null));
}
