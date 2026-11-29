use serde::{Deserialize, Serialize};
use std::io::{self, BufRead, Write};

#[derive(Deserialize)]
struct Request {
    /// Monotonically increasing correlation id sent by the Python client.
    /// Absent for older clients; echoed back in the Plan when present.
    #[serde(default)]
    id: Option<u64>,
    text: String,
    sites: Vec<String>,
}

#[derive(Deserialize)]
struct Policy {
    default: String,
    rules: Vec<Rule>,
}

#[derive(Deserialize)]
struct Rule {
    tool: String,
    action: String,
    authority: Option<String>,
    to: Option<String>,
}

#[derive(Serialize)]
struct Plan {
    /// Correlation id echoed from the Request, so the client can verify
    /// this response belongs to the request it just sent.
    #[serde(skip_serializing_if = "Option::is_none")]
    id: Option<u64>,
    action: &'static str,
    argument: String,
    decision: String,
}

fn decision(policy: &Policy, tool: &str, authority: Option<&str>, to: Option<&str>) -> String {
    policy
        .rules
        .iter()
        .find(|rule| {
            let tool_matches = rule.tool == tool
                || rule
                    .tool
                    .strip_suffix('*')
                    .is_some_and(|prefix| tool.starts_with(prefix));
            tool_matches
                && rule
                    .authority
                    .as_deref()
                    .is_none_or(|value| Some(value) == authority)
                && rule.to.as_deref().is_none_or(|value| Some(value) == to)
        })
        .map_or(&policy.default, |rule| &rule.action)
        .to_ascii_uppercase()
}

fn route(request: Request, policy: &Policy) -> Plan {
    let request_id = request.id;
    let text = request.text.trim();
    let lower = text.to_lowercase();
    let (action, argument, tool) = if lower == "help" || lower == "?" {
        ("help", String::new(), "")
    } else if lower.starts_with("remember ") {
        ("remember", text[9..].trim().to_owned(), "notes.remember")
    } else if lower == "recall" {
        ("recall", String::new(), "notes.recall")
    } else if let Some(query) = lower.strip_prefix("recall ") {
        ("recall", query.trim().to_owned(), "notes.recall")
    } else if let Some(query) = lower.strip_prefix("what do you remember about ") {
        (
            "recall",
            query.trim_end_matches([' ', '?']).to_owned(),
            "notes.recall",
        )
    } else if let Some(number) = lower.strip_prefix("forget ") {
        (
            "forget",
            number.trim().trim_start_matches('#').to_owned(),
            "notes.forget",
        )
    } else if lower.contains("attendance") {
        let matching: Vec<_> = request
            .sites
            .iter()
            .filter(|site| {
                lower
                    .split_whitespace()
                    .any(|word| word == site.to_lowercase())
            })
            .collect();
        if matching.len() == 1 {
            ("attendance", matching[0].clone(), "browser.read")
        } else if request.sites.len() == 1 {
            ("attendance", request.sites[0].clone(), "browser.read")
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
    Plan {
        id: request_id,
        action,
        argument,
        decision: if tool.is_empty() {
            "ALLOW".to_owned()
        } else {
            decision(policy, tool, None, None)
        },
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let policy_path = std::env::args().nth(1).ok_or("pass the policy.yaml path")?;
    let policy: Policy = serde_yaml::from_str(&std::fs::read_to_string(policy_path)?)?;
    let stdin = io::stdin();
    let mut stdout = io::stdout().lock();
    for line in stdin.lock().lines() {
        let request: Request = serde_json::from_str(&line?)?;
        serde_json::to_writer(&mut stdout, &route(request, &policy))?;
        stdout.write_all(b"\n")?;
        stdout.flush()?;
    }
    Ok(())
}
