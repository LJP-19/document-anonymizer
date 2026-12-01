"""The downloaded AI model as a TRANSLATOR for requests the rules do not understand.

It turns words into one of the same Commands the rules produce - never more. It
cannot touch the document: whatever it returns is validated, shown to the person
as a proposal, and applied only by the same code as a rule-parsed request. Local
model only; nothing is sent anywhere (CLAUDE.md rule 10).
"""

from __future__ import annotations

import json
import logging
import re
from typing import Optional

from .commands import ACTIONS, Command, _clean_value, _parse_pages, _types_in

log = logging.getLogger(__name__)

_ASKABLE = [a for a in ACTIONS if a not in ("help",)]

SCHEMA = json.dumps({
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": _ASKABLE + ["unknown"]},
        "value": {"type": "string"},
        "replacement": {"type": "string"},
        "pages": {"type": "array", "items": {"type": "integer"}},
        "only_those_pages": {"type": "boolean"},
    },
    "required": ["action", "value", "replacement", "pages", "only_those_pages"],
})

PROMPT = """You turn a user's request about an anonymized tax document into ONE action.

Actions:
- change: replace a value with a replacement the user chose ("value" = the value, "replacement" = the new text)
- blackout: cover a value with a black bar ("value" = the value, or a kind such as "SSNs")
- anonymize: replace a value with a pseudonym ("value" = the value, or a kind such as "phone numbers")
- keep: leave a value readable, do not anonymize it ("value" = the value)
- page_keep: remove every anonymization on the given pages
- page_anonymize: anonymize every value on the given pages
- fix_non_pii: on the given pages, things that are not personal information were anonymized - restore them
- recheck: look again for anything missed
- undo: undo the last change
- unknown: anything else

"pages" are page numbers as the user wrote them (1 = first page); [] when none.
"only_those_pages" is true only if the user limits the change to those pages.
Copy values exactly as the user wrote them. Never invent a value.

Example: "swap out Maria Lopez for Ana Ruiz but just on pg 2"
{"action": "change", "value": "Maria Lopez", "replacement": "Ana Ruiz", "pages": [2], "only_those_pages": true}

REQUEST: """


def model_interpreter(text: str) -> Optional[Command]:
    """Ask the downloaded model what `text` means; None when there is no model,
    it is switched off, or it is unsure."""
    from ..detection import auditor

    if not auditor.llm_audit_enabled():
        return None
    model = auditor._auditor()
    try:
        model.load()
    except Exception:  # noqa: BLE001 - no model, no interpretation
        return None
    response = auditor._chat(
        model,
        stoppable=False,
        messages=[{"role": "system", "content": auditor.SYSTEM},
                  {"role": "user", "content": PROMPT + text.strip()[:500]}],
        temperature=0.0,
        max_tokens=120,
        grammar=auditor._grammar(SCHEMA),
    )
    return command_from_json(response["choices"][0]["message"]["content"], text)


def command_from_json(content: str, request: str) -> Optional[Command]:
    """Validate the model's answer. A value it names must be words the user
    actually wrote - the model may not introduce one."""
    try:
        data = json.loads(re.search(r"\{.*\}", content, re.S).group(0))
    except Exception:  # noqa: BLE001
        return None
    action = str(data.get("action", "unknown"))
    if action not in _ASKABLE:
        return None
    value = _clean_value(str(data.get("value") or ""))
    replacement = _clean_value(str(data.get("replacement") or ""))
    folded = request.lower()
    if value and value.lower() not in folded:
        log.info("chat model named a value the request does not contain; ignored")
        return None
    if replacement and replacement.lower() not in folded:
        return None
    # Pages come from the person's own words, read by the rules - never from the
    # model (the real 1.5B model added "page 1, only" to a request naming none).
    pages, only, _rest = _parse_pages(request)
    command = Command(action, value=value, replacement=replacement, pages=pages, only=only and bool(pages))
    if action in ("blackout", "anonymize", "keep"):
        types = _types_in(value)
        if types:
            command.value, command.types = "", types
        elif not value:
            return None
    if action == "change" and not (value and replacement):
        return None
    if action in ("page_keep", "fix_non_pii") and not pages:
        return None
    return command
