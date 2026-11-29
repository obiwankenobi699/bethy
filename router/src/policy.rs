//! The policy engine: a policy file (policy.yaml) maps tool labels to
//! ALLOW / ASK / DENY decisions. This module is only that lookup —
//! grammar lives in routing.rs, the stdio server in main.rs, so the
//! three can change independently (S-13).

use serde::Deserialize;

#[derive(Deserialize)]
pub struct Policy {
    default: String,
    rules: Vec<Rule>,
}

#[derive(Deserialize)]
struct Rule {
    tool: String,
    action: String,
}

impl Policy {
    pub fn load(path: &str) -> Result<Policy, Box<dyn std::error::Error>> {
        Ok(serde_yaml::from_str(&std::fs::read_to_string(path)?)?)
    }

    /// First rule whose tool matches exactly or by `*`-prefix wins;
    /// otherwise the policy default applies. Matching is on the tool
    /// label only: the router emits no authority/recipient context,
    /// so rule fields for them could never match and are not part of
    /// the schema (B-06).
    pub fn decision(&self, tool: &str) -> String {
        self.rules
            .iter()
            .find(|rule| {
                rule.tool == tool
                    || rule
                        .tool
                        .strip_suffix('*')
                        .is_some_and(|prefix| tool.starts_with(prefix))
            })
            .map_or(&self.default, |rule| &rule.action)
            .to_ascii_uppercase()
    }
}

#[cfg(test)]
pub fn test_policy() -> Policy {
    // Mirrors policy.yaml: memory.* and attendance.read are ALLOW,
    // everything else falls through to the ASK default. Used by the
    // routing tests as well.
    Policy {
        default: "ASK".to_owned(),
        rules: vec![
            Rule {
                tool: "memory.*".to_owned(),
                action: "ALLOW".to_owned(),
            },
            Rule {
                tool: "attendance.read".to_owned(),
                action: "ALLOW".to_owned(),
            },
        ],
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exact_and_prefix_rules_match_and_default_applies() {
        let policy = test_policy();
        assert_eq!(policy.decision("memory.remember"), "ALLOW");
        assert_eq!(policy.decision("attendance.read"), "ALLOW");
        assert_eq!(policy.decision("something.else"), "ASK");
    }
}
