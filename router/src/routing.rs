//! The command grammar: one chat message (or one tool label) becomes
//! exactly one Route — an action, an argument, and a policy decision.
//! The type used to be called Plan; it is not a plan, it is a single
//! routed command (N-05). Canonical action/tool names (D-2) are the
//! same at every layer: memory.remember, memory.recall,
//! memory.forget, attendance.check (gated as attendance.read).

use serde::{Deserialize, Serialize};

use crate::policy::Policy;

#[derive(Deserialize)]
pub struct Request {
    /// Monotonically increasing correlation id sent by the Python client.
    /// Absent for older clients; echoed back in the Route when present.
    #[serde(default)]
    pub id: Option<u64>,
    /// Chat text to route. Absent when `tool` is given instead.
    #[serde(default)]
    pub text: String,
    #[serde(default)]
    pub sites: Vec<String>,
    /// A policy tool label to decide, without routing any text.
    /// Structured callers (MCP tools, via the Python dispatch) already
    /// know the action; they ask for its policy decision directly
    /// instead of fabricating chat text to be re-parsed (B-14).
    #[serde(default)]
    pub tool: Option<String>,
}

#[derive(Serialize)]
pub struct Route {
    /// Correlation id echoed from the Request, so the client can verify
    /// this response belongs to the request it just sent.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub id: Option<u64>,
    pub action: &'static str,
    pub argument: String,
    pub decision: String,
}

/// Slice the argument following an ASCII command prefix off the
/// original text, preserving its case (B-25). The prefix was matched in
/// the lowercased copy; command prefixes are ASCII and typed
/// case-insensitively, so the same byte count applies to the original.
/// Returns an empty string if that byte index is not a char boundary
/// (exotic casing) rather than panicking.
fn argument_after(text: &str, prefix_len: usize) -> &str {
    text.get(prefix_len..).unwrap_or_default()
}

/// Attendance is the only action with a credentialled side effect (a
/// login with the owner's stored credentials), so it requires an
/// explicit command shape — the command at the start of the message —
/// never a mere mention of the word anywhere in the text (B-22).
fn is_attendance_command(lower: &str) -> bool {
    lower == "attendance"
        || lower == "check attendance"
        || lower.starts_with("attendance ")
        || lower.starts_with("check attendance ")
}

/// Match site names as whole words, ignoring punctuation attached to a
/// word, so "check attendance college." names the college site (B-23).
fn matching_sites<'a>(lower: &str, sites: &'a [String]) -> Vec<&'a String> {
    let words: Vec<&str> = lower
        .split_whitespace()
        .map(|word| word.trim_matches(|c: char| matches!(c, '.' | ',' | '!' | '?' | ';' | ':')))
        .collect();
    sites
        .iter()
        .filter(|site| {
            let name = site.to_lowercase();
            words.iter().any(|word| *word == name)
        })
        .collect()
}

pub fn route(request: Request, policy: &Policy) -> Route {
    let request_id = request.id;
    if let Some(tool) = &request.tool {
        // Decision-only request: no text is routed, no action chosen.
        return Route {
            id: request_id,
            action: "",
            argument: String::new(),
            decision: policy.decision(tool),
        };
    }
    let text = request.text.trim();
    let lower = text.to_lowercase();
    let (action, argument, tool) = if lower == "help" || lower == "?" {
        ("help", String::new(), "")
    } else if lower == "remember" {
        // The grammar owns the empty case; the dispatch replies with
        // its "1 to 500 characters" message (previously unreachable,
        // B-24).
        ("memory.remember", String::new(), "memory.remember")
    } else if lower.starts_with("remember ") {
        (
            "memory.remember",
            argument_after(text, "remember ".len()).trim().to_owned(),
            "memory.remember",
        )
    } else if lower == "recall" || lower == "what do you remember about" {
        ("memory.recall", String::new(), "memory.recall")
    } else if lower.starts_with("recall ") {
        (
            "memory.recall",
            argument_after(text, "recall ".len())
                .trim()
                .trim_end_matches([' ', '?'])
                .to_owned(),
            "memory.recall",
        )
    } else if lower.starts_with("what do you remember about ") {
        (
            "memory.recall",
            argument_after(text, "what do you remember about ".len())
                .trim()
                .trim_end_matches([' ', '?'])
                .to_owned(),
            "memory.recall",
        )
    } else if lower == "forget" {
        // Grammar owns the empty case; the dispatch replies with its
        // "forget <memory ID>" usage message (previously unreachable).
        ("memory.forget", String::new(), "memory.forget")
    } else if lower.starts_with("forget ") {
        (
            "memory.forget",
            argument_after(text, "forget ".len())
                .trim()
                .trim_start_matches('#')
                .to_owned(),
            "memory.forget",
        )
    } else if is_attendance_command(&lower) {
        let matching = matching_sites(&lower, &request.sites);
        if matching.len() == 1 {
            ("attendance.check", matching[0].clone(), "attendance.read")
        } else if matching.is_empty() && request.sites.len() == 1 {
            ("attendance.check", request.sites[0].clone(), "attendance.read")
        } else {
            (
                "reply",
                format!(
                    "Choose a site: {}",
                    if request.sites.is_empty() {
                        "none configured".to_owned()
                    } else {
                        request.sites.join(", ")
                    }
                ),
                "",
            )
        }
    } else {
        (
            "reply",
            "I can check attendance for a configured site. Send 'help' for commands.".to_owned(),
            "",
        )
    };
    Route {
        id: request_id,
        action,
        argument,
        decision: if tool.is_empty() {
            "ALLOW".to_owned()
        } else {
            policy.decision(tool)
        },
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::policy::test_policy;

    fn plan(text: &str, sites: &[&str]) -> Route {
        route(
            Request {
                id: None,
                text: text.to_owned(),
                sites: sites.iter().map(|site| site.to_string()).collect(),
                tool: None,
            },
            &test_policy(),
        )
    }

    #[test]
    fn help_still_routes() {
        let plan = plan("help", &[]);
        assert_eq!(plan.action, "help");
        assert_eq!(plan.decision, "ALLOW");
    }

    #[test]
    fn attendance_questions_do_not_trigger_a_login() {
        // B-22: merely mentioning attendance must not route to the
        // credentialled attendance action.
        for text in [
            "is attendance compulsory tomorrow?",
            "my attendance was 92% last term",
            "what is the attendance policy?",
        ] {
            let plan = plan(text, &["college"]);
            assert_eq!(plan.action, "reply", "{text}");
        }
    }

    #[test]
    fn check_attendance_command_routes_to_the_named_site() {
        let plan = plan("check attendance college", &["college", "work"]);
        assert_eq!(plan.action, "attendance.check");
        assert_eq!(plan.argument, "college");
        assert_eq!(plan.decision, "ALLOW");
    }

    #[test]
    fn attendance_as_first_word_is_a_command() {
        let plan = plan("attendance college", &["college", "work"]);
        assert_eq!(plan.action, "attendance.check");
        assert_eq!(plan.argument, "college");
    }

    #[test]
    fn site_name_with_trailing_punctuation_matches() {
        // B-23.
        let plan = plan("check attendance college.", &["college", "work"]);
        assert_eq!(plan.action, "attendance.check");
        assert_eq!(plan.argument, "college");
    }

    #[test]
    fn attendance_without_a_site_uses_the_single_configured_site() {
        for text in ["check attendance", "attendance"] {
            let plan = plan(text, &["college"]);
            assert_eq!(plan.action, "attendance.check", "{text}");
            assert_eq!(plan.argument, "college", "{text}");
        }
    }

    #[test]
    fn attendance_with_several_sites_and_no_choice_asks() {
        let plan = plan("check attendance", &["college", "work"]);
        assert_eq!(plan.action, "reply");
        assert_eq!(plan.argument, "Choose a site: college, work");
    }

    #[test]
    fn remember_without_an_argument_is_still_a_remember() {
        // B-24: the dispatch's empty-note message depends on this route.
        let plan = plan("remember", &[]);
        assert_eq!(plan.action, "memory.remember");
        assert_eq!(plan.argument, "");
        assert_eq!(plan.decision, "ALLOW");
    }

    #[test]
    fn remember_argument_preserves_case() {
        let plan = plan("remember Paris is cold in May", &[]);
        assert_eq!(plan.action, "memory.remember");
        assert_eq!(plan.argument, "Paris is cold in May");
    }

    #[test]
    fn recall_argument_preserves_case_and_strips_trailing_question_mark() {
        // B-25.
        for text in ["recall Paris", "what do you remember about Paris?"] {
            let plan = plan(text, &[]);
            assert_eq!(plan.action, "memory.recall", "{text}");
            assert_eq!(plan.argument, "Paris", "{text}");
        }
    }

    #[test]
    fn forget_without_an_argument_is_still_a_forget() {
        let plan = plan("forget", &[]);
        assert_eq!(plan.action, "memory.forget");
        assert_eq!(plan.argument, "");
    }

    #[test]
    fn forget_strips_a_leading_hash() {
        let plan = plan("forget #12", &[]);
        assert_eq!(plan.action, "memory.forget");
        assert_eq!(plan.argument, "12");
    }

    #[test]
    fn tool_only_request_returns_the_decision_alone() {
        // Structured callers ask for a tool's decision without routing
        // any chat text (B-14).
        let plan = route(
            Request {
                id: Some(7),
                text: String::new(),
                sites: Vec::new(),
                tool: Some("attendance.read".to_owned()),
            },
            &test_policy(),
        );
        assert_eq!(plan.id, Some(7));
        assert_eq!(plan.action, "");
        assert_eq!(plan.decision, "ALLOW");

        let plan = route(
            Request {
                id: None,
                text: String::new(),
                sites: Vec::new(),
                tool: Some("unknown.tool".to_owned()),
            },
            &test_policy(),
        );
        assert_eq!(plan.decision, "ASK");
    }

    #[test]
    fn unknown_message_gets_the_help_reply() {
        let plan = plan("hello there", &[]);
        assert_eq!(plan.action, "reply");
        assert!(plan.argument.contains("help"));
    }
}
