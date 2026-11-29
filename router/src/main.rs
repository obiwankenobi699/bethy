//! bethy-router: BETHY's persistent command router and policy gate.
//!
//! Reads JSON-lines requests on stdin, writes one JSON Route per
//! request on stdout. Grammar lives in routing.rs, the policy lookup
//! in policy.rs; this file is only the stdio server loop (S-13).

mod policy;
mod routing;

use std::io::{self, BufRead, Write};

use policy::Policy;
use routing::{route, Request};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let policy_path = std::env::args().nth(1).ok_or("pass the policy.yaml path")?;
    let policy = Policy::load(&policy_path)?;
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
