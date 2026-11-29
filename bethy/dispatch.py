"""Map owner requests to the small set of trusted actions.

This is the ONE dispatch path. WhatsApp messages arrive here as text
and are routed by the Rust policy client (bethy.policy_client); other
callers (the MCP server) arrive through handle_action() with a
structured action instead — nobody else re-implements dispatch, and
nobody fabricates chat text to be re-parsed (B-14, S-03).

One canonical name per user operation is used at every layer —
WhatsApp grammar, Rust action, policy label, this module (D-2):

    memory.remember   memory.recall   memory.forget   attendance.check

The synchronous store and credential calls run in worker threads so
they never block the caller's event loop (B-18).
"""

import asyncio
import re

from bethy.attendance import AttendanceError, read_attendance
from bethy.config import Site
from bethy.credentials import CredentialError, get_login
from bethy.policy_client import policy_client
from bethy.store import Store

#: The policy tool label each action is gated by. Memory actions are
#: labelled with their own canonical name; the attendance action
#: (attendance.check) is gated as attendance.read, because checking
#: attendance performs a credentialled login and then a read. These
#: are exactly the labels the Rust router emits for the same actions,
#: and the only labels policy.yaml may list rules for.
ACTION_TOOLS = {
    "memory.remember": "memory.remember",
    "memory.recall": "memory.recall",
    "memory.forget": "memory.forget",
    "attendance.check": "attendance.read",
}


async def handle(text: str, sites: dict[str, Site], store: Store) -> str:
    """Route one chat message and execute its route."""
    route = await policy_client.route(text, list(sites))
    return await execute_route(route, sites, store)


async def handle_action(
    action: str, argument: str, sites: dict[str, Site], store: Store
) -> str:
    """Execute one structured action, policy-gated like a chat message.

    For callers that already know the action (the MCP tools): the
    policy decision comes from the router's decision for the action's
    tool label — no synthetic chat text is routed or re-parsed.
    Actions with no tool label (help, reply) are always allowed.
    """
    tool = ACTION_TOOLS.get(action)
    decision = "ALLOW" if tool is None else await policy_client.decision_for(tool)
    route = {"action": action, "argument": argument, "decision": decision}
    return await execute_route(route, sites, store)


async def execute_route(
    route: dict[str, str], sites: dict[str, Site], store: Store
) -> str:
    """Execute a routed action and return the reply text."""
    if route["decision"] == "DENY":
        return "This action is blocked by policy."
    if route["decision"] != "ALLOW":
        return "This action requires approval, which is not configured yet."
    action, argument = route["action"], route["argument"]
    if action == "reply":
        return argument
    if action == "help":
        return ("Commands: check attendance [site], remember <fact>, recall [topic], "
                "forget <memory ID>. Add passwords locally, never in chat.")
    if action == "memory.remember":
        note = argument
        if re.search(r"\b(password|passcode|token|secret|api[ -]?key|otp|pin)\b", note, re.I):
            return "Do not put passwords or tokens in memory. Add site credentials locally."
        if not note or len(note) > 500:
            return "A memory must contain 1 to 500 characters."
        number = await asyncio.to_thread(store.remember, note)
        return f"Remembered as #{number}."
    if action == "memory.recall":
        # The router already trims the query and strips a trailing '?';
        # do not strip again here (B-25 double-strip).
        notes = await asyncio.to_thread(store.recall, argument)
        return "\n".join(f"#{number}: {note}" for number, note in notes) or "No matching memories."
    if action == "memory.forget":
        number = argument
        if not number.isdigit():
            return "Send 'forget <memory ID>'."
        forgot = await asyncio.to_thread(store.forget, int(number))
        return "Forgot it." if forgot else "Memory ID not found."
    if action != "attendance.check":
        raise ValueError(f"Unknown router action: {action}")
    name = argument
    if name not in sites:
        return f"No site profile named {name}. Configure it in sites.json first."
    try:
        login = await asyncio.to_thread(get_login, store, name)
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


#: Backwards-compatible alias: a Route was called a Plan, and this
#: function was execute_plan() in bethy.agent.
execute_plan = execute_route
