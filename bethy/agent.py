"""Map owner requests to the small set of trusted actions."""

import re

from bethy.browser import AttendanceError, read_attendance
from bethy.config import Site
from bethy.credentials import CredentialError, get_login
from bethy.orchestrator import router
from bethy.store import Store


async def handle(text: str, sites: dict[str, Site], store: Store) -> str:
    plan = await router.plan(text, list(sites))
    if plan["decision"] == "DENY":
        return "This action is blocked by policy."
    if plan["decision"] != "ALLOW":
        return "This action requires approval, which is not configured yet."
    action, argument = plan["action"], plan["argument"]
    if action == "reply":
        return argument
    if action == "help":
        return ("Commands: check attendance [site], remember <fact>, recall [topic], "
                "forget <memory ID>. Add passwords locally, never in chat.")
    if action == "remember":
        note = argument
        if re.search(r"\b(password|passcode|token|secret|api[ -]?key|otp|pin)\b", note, re.I):
            return "Do not put passwords or tokens in memory. Add site credentials locally."
        if not note or len(note) > 500:
            return "A memory must contain 1 to 500 characters."
        number = store.remember(note)
        return f"Remembered as #{number}."
    if action == "recall":
        # The router already trims the query and strips a trailing '?';
        # do not strip again here (B-25 double-strip).
        notes = store.recall(argument)
        return "\n".join(f"#{number}: {note}" for number, note in notes) or "No matching memories."
    if action == "forget":
        number = argument
        if not number.isdigit():
            return "Send 'forget <memory ID>'."
        return "Forgot it." if store.forget(int(number)) else "Memory ID not found."
    if action != "attendance":
        raise ValueError(f"Unknown orchestrator action: {action}")
    name = argument
    if name not in sites:
        return f"No site profile named {name}. Configure it in sites.json first."
    try:
        login = get_login(store, name)
    except CredentialError as error:
        # Actionable, secret-free message (re-save the login); surface
        # it instead of the transports' generic failure reply (B-12).
        return str(error)
    if login is None:
        return f"No saved login for {name}. Add it locally with: bethy-credentials set {name}"
    try:
        result = await read_attendance(sites[name], *login)
    except AttendanceError as error:
        # Diagnosable failure (login failed / not found / timeout),
        # already secret-free; surface it instead of the generic
        # transport failure reply (B-08).
        return str(error)
    return f"Attendance at {name}:\n{result}" if result else f"No attendance text found for {name}."
