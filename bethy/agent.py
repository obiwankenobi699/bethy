"""Map owner requests to the small set of trusted actions."""

import re

from bethy.browser import read_attendance
from bethy.config import Site
from bethy.credentials import get_login
from bethy.db import Store


async def handle(text: str, sites: dict[str, Site], store: Store) -> str:
    request = text.strip().lower()
    if request in {"help", "?"}:
        return ("Commands: check attendance [site], remember <fact>, recall [topic], "
                "forget <memory ID>. Add passwords locally, never in chat.")
    if request.startswith("remember "):
        note = text.strip()[9:].strip()
        if re.search(r"\b(password|passcode|token|secret|api[ -]?key|otp|pin)\b", note, re.I):
            return "Do not put passwords or tokens in memory. Add site credentials locally."
        if not note or len(note) > 500:
            return "A memory must contain 1 to 500 characters."
        number = store.remember(note)
        return f"Remembered as #{number}."
    if request == "recall" or request.startswith("recall ") or request.startswith("what do you remember about "):
        query = request.removeprefix("what do you remember about ").removeprefix("recall ")
        if query == "recall":
            query = ""
        notes = store.recall(query.strip(" ?"))
        return "\n".join(f"#{number}: {note}" for number, note in notes) or "No matching memories."
    if request.startswith("forget "):
        number = request[7:].strip().lstrip("#")
        if not number.isdigit():
            return "Send 'forget <memory ID>'."
        return "Forgot it." if store.forget(int(number)) else "Memory ID not found."
    if "attendance" not in request:
        return "I can check attendance for a configured site. Send 'help' for commands."
    matching = [name for name in sites if name.lower() in request.split()]
    if len(matching) == 1:
        name = matching[0]
    elif len(sites) == 1:
        name = next(iter(sites))
    else:
        return "Choose a site: " + (", ".join(sites) if sites else "none configured")
    login = get_login(store, name)
    if login is None:
        return f"No saved login for {name}. Add it locally with: bethy-credentials set {name}"
    result = await read_attendance(sites[name], *login)
    return f"Attendance at {name}:\n{result}" if result else f"No attendance text found for {name}."
