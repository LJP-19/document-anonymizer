"""Plain-language change requests, turned into reviewable actions.

Design rules (owner's, 0.45.0):

* Understanding is DETERMINISTIC first: the phrasings below are matched by rules,
  offline and instantly, and the same words always mean the same thing. Only a
  request no rule understands is handed to the downloaded AI model (if any), and
  the model may only translate it into one of these same actions - it never
  changes the document itself (see llm_intent.py).
* Nothing is applied without a proposal the person sees first: what will change,
  how many places, on which pages.
* Consistent by default: a change to a value applies to EVERY occurrence and every
  written form of it (the same identity), unless the request names pages
  ("only on page 3").
* One request is one undo step, however many decisions it made.
* The same operations the review buttons use (add_manual_text, apply_to_entity,
  set_state), so the preview and the export cannot diverge from what the chat
  says it did.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Callable, Optional

from ..decisions.manager import DecisionState
from ..detection.textnorm import fold
from ..detection.types import Candidate, Evidence, PiiType, Source

# -- what a request can ask for ---------------------------------------------------

ACTIONS = (
    "change",          # value -> a replacement the person chose
    "blackout",        # value (or type) -> solid bar
    "anonymize",       # value (or type) -> pseudonym
    "keep",            # value (or type) -> left as it is
    "page_keep",       # every change on the named page(s) removed
    "page_anonymize",  # every held/kept value on the named page(s) replaced
    "fix_non_pii",     # form text / non-PII replaced on the named page(s) restored
    "recheck",         # look again for anything missed
    "undo",
    "help",
)


@dataclass
class Command:
    action: str
    value: str = ""
    replacement: str = ""
    pages: Optional[set] = None          # 0-based; None = the whole document
    only: bool = False                   # "only on page 3": do not carry elsewhere
    types: Optional[frozenset] = None    # "all SSNs"
    source: str = "rules"                # rules | ai


@dataclass
class Proposal:
    """What a request will do, shown before it is applied."""

    summary: str
    details: list = field(default_factory=list)
    apply: Optional[Callable[[], str]] = None   # None: nothing to apply (an answer)
    warning: str = ""
    command: Optional[Command] = None


# -- understanding the words --------------------------------------------------------

_POLITE = re.compile(
    r"^\s*(?:(?:hey|hi|ok(?:ay)?|so|now|also|and|then)\b[\s,]*)*"
    r"(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?|please\s+|pls\s+|i\s+(?:want|need|would like)\s+(?:you\s+)?(?:to\s+)?)?",
    re.I,
)
_TAIL = re.compile(r"[\s,]*(?:please|pls|thanks|thank you|for me)?[\s.!?]*$", re.I)

_NUM = r"\d{1,4}"
_RANGE = rf"{_NUM}(?:\s*(?:-|–|to|through|thru)\s*{_NUM})?"
_PAGES = re.compile(
    rf"(?P<only>\b(?:only|just)\s+)?(?:\b(?:on|in|from|for|of|at)\s+)?(?:the\s+)?\bp(?:a?ge?s?|gs?|\.)\s*"
    rf"(?P<list>{_RANGE}(?:\s*(?:,|and|&|\+)\s*(?:pages?\s*)?{_RANGE})*)\b(?P<only2>\s+only)?",
    re.I,
)

_TYPE_WORDS: list[tuple[str, frozenset]] = [
    (r"ssns?|social security(?: numbers?| nos?\.?)?|socials?", frozenset({PiiType.SSN})),
    (r"itins?", frozenset({PiiType.ITIN})),
    (r"eins?|employer id(?:entification)? numbers?|federal (?:tax )?ids?", frozenset({PiiType.EIN})),
    (r"tins?|tax ?ids?|taxpayer id(?:entification)? numbers?|identifying numbers?",
     frozenset({PiiType.TIN, PiiType.SSN, PiiType.EIN, PiiType.ITIN})),
    (r"(?:people'?s |person'?s |personal )?names?|people|persons?|individuals?",
     frozenset({PiiType.PERSON})),
    (r"compan(?:y|ies)|business(?:es)?(?: names?)?|employers?|firms?|organi[sz]ations?",
     frozenset({PiiType.ORG_PRIVATE})),
    (r"(?:mailing |home |street )?address(?:es)?|streets?",
     frozenset({PiiType.ADDRESS, PiiType.STREET, PiiType.CITY_STATE, PiiType.POSTAL_CODE, PiiType.PO_BOX})),
    (r"cit(?:y|ies)", frozenset({PiiType.CITY_STATE})),
    (r"zip(?: codes?)?s?|postal codes?", frozenset({PiiType.POSTAL_CODE})),
    (r"phones?(?: numbers?)?|telephone(?: numbers?)?s?", frozenset({PiiType.PHONE, PiiType.FAX})),
    (r"e-?mails?(?: address(?:es)?)?", frozenset({PiiType.EMAIL})),
    (r"dates? of birth|dobs?|birth ?days?|birth dates?", frozenset({PiiType.DOB})),
    (r"(?:bank )?account(?: numbers?)?s?", frozenset({PiiType.BANK_ACCOUNT, PiiType.ACCOUNT_ID})),
    (r"routing(?: numbers?)?s?", frozenset({PiiType.ROUTING_NUMBER})),
    (r"(?:ip )?pins?", frozenset({PiiType.IP_PIN})),
    (r"ptins?|preparer ids?", frozenset({PiiType.MRN, PiiType.EMPLOYEE_ID})),
    (r"control numbers?|employee ids?", frozenset({PiiType.EMPLOYEE_ID})),
]

_ALL_PII = re.compile(
    r"^(?:all|every|any|each)?\s*(?:of\s+)?(?:the\s+)?(?:remaining\s+|other\s+|missed\s+)?"
    r"(?:pii|p\.i\.i\.?|personal(?:ly identifiable)?(?: info(?:rmation)?| data| details)?|sensitive"
    r"(?: info(?:rmation)?| data| values| items)?|identif\w*(?: info(?:rmation)?)?|values?|items?|"
    r"everything|it|them|this page|these pages|the page)$",
    re.I,
)

_VALUE_NOISE = re.compile(
    r"^(?:all|every|each|any)\s+(?:of\s+)?(?:the\s+)?(?:instances?|occurrences?|mentions?|copies)\s+of\s+|"
    r"^(?:all|every|each)\s+(?:of\s+)?(?:the\s+)?|^(?:instances?|occurrences?|mentions?)\s+of\s+|"
    r"^the\s+(?:name|word|value|text|number|address|company|business)\s+|^(?:the\s+)?(?:pii|value)\s+",
    re.I,
)
_VALUE_TAIL = re.compile(
    r"\s+(?:everywhere|throughout(?: the (?:document|file|return))?|in the (?:whole )?(?:document|file|return|pdf)|"
    r"on (?:all|every|each) pages?|across (?:all )?(?:the )?pages|as is|alone|unchanged|readable|visible|"
    r"as well|too|instead)\s*$",
    re.I,
)

_UNDO = re.compile(r"^(?:undo|revert|go back|take (?:that|it) back|cancel)(?:\s+(?:that|it|this|the last(?: change| one| request| thing)?|last(?: change| one)?|my last(?: change| request)?))?$", re.I)
_HELP = re.compile(r"^(?:help|\?|what can (?:you|i) (?:do|say|ask)|how does this work|commands?)\b", re.I)
_RECHECK = re.compile(
    r"\b(?:re-?\s?check|re-?\s?scan|re-?\s?analy[sz]e|re-?\s?run|check (?:it |everything |again|once more)|"
    r"scan (?:it )?again|double[- ]?check|look again|go over it again|check for (?:any )?(?:missed|missing|leftover|remaining|more)|"
    r"(?:find|catch) (?:anything |what )?(?:you |it )?missed|anything (?:else )?missed)\b",
    re.I,
)
_NON_PII = re.compile(
    r"\b(?:non[- ]?pii|not (?:pii|personal|sensitive)|isn'?t (?:pii|personal)|aren'?t (?:pii|personal)|"
    r"wrongly|by mistake|mistakenly|incorrectly|too much|over[- ]?redact\w*|over[- ]?anonymi[sz]\w*|false positives?|"
    r"should(?:n'?t| not) (?:be|have been) (?:redacted|anonymi[sz]ed|changed|replaced)|form (?:text|labels?|words)|"
    r"labels? (?:were|was|got|are|is) (?:redacted|changed|replaced|anonymi[sz]ed)|"
    r"(?:redacted|changed|replaced|anonymi[sz]ed) (?:things|stuff|text|words) that)\b",
    re.I,
)
_REMOVE_CHANGES = re.compile(
    r"\b(?:remove|undo|revert|clear|drop|reverse|take (?:off|away)|get rid of|delete)\b.*?"
    r"\b(?:anonymi[sz]ations?|redactions?|pseudonymi[sz]ations?|changes|replacements?|edits?|red text|pseudonyms?)\b|"
    r"\bun-?\s?(?:redact|anonymi[sz]e|pseudonymi[sz]e|do)\b|\brestore\b|\b(?:put|change) (?:it|everything|them) back\b",
    re.I,
)
_CHANGE = [
    re.compile(r"^(?:change|replace|rename|swap(?: out)?|switch(?: out)?|turn|update|substitute|make)\s+(?P<v>.+?)\s+(?:to|with|into|by|for|as|->|=>|→|=)\s+(?P<n>.+)$", re.I),
    re.compile(r"^(?:use|put)\s+(?P<n>.+?)\s+(?:for|instead of|in place of)\s+(?P<v>.+)$", re.I),
    re.compile(r"^(?:call|name)\s+(?P<v>.+?)\s+(?P<n>\"[^\"]+\"|'[^']+')$", re.I),
    re.compile(r"^(?P<v>.+?)\s+(?:should (?:be|become|read|say)|becomes?|->|=>|→)\s+(?P<n>.+)$", re.I),
]
_BLACKOUT = re.compile(
    r"^(?:black\s*-?\s*out|blackout|block\s*out|bar\s*out|blank\s*out|mask|cover(?:\s+up)?|"
    r"(?:put|draw|use) (?:a )?black (?:bars?|boxes?) (?:on|over)|redact (?:with|using) (?:a )?black (?:bars?|boxes?))\s+(?P<v>.+)$",
    re.I,
)
_BLACKOUT_TAIL = re.compile(r"^(?P<v>.+?)\s+(?:blacked out|with (?:a )?black (?:bars?|boxes?)|as (?:a )?black (?:bars?|boxes?))$", re.I)
_KEEP = re.compile(
    r"^(?:keep|leave|show|reveal|unredact|un-redact|unanonymi[sz]e|un-anonymi[sz]e|restore|"
    r"(?:do not|don'?t|dont|never|no need to|stop)\s+(?:anonymi[sz]\w*|redact\w*|pseudonymi[sz]\w*|chang\w*|touch\w*|replac\w*|hid\w*)|"
    r"remove (?:the )?(?:anonymi[sz]ation|redaction|pseudonym|replacement|change)s? (?:of|from|on))\s+(?P<v>.+)$",
    re.I,
)
_NOT_PII_VALUE = re.compile(r"^(?P<v>.+?)\s+(?:is|are)\s+(?:not|n'?t)\s+(?:pii|personal|sensitive|a name|private)\b", re.I)
_ANONYMIZE = re.compile(
    r"^(?:anonymi[sz]e|pseudonymi[sz]e|redact|replace|scrub|hide|change|remove|de-?identify|protect)\s+(?P<v>.+)$",
    re.I,
)


_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
             "eighth": 8, "ninth": 9, "tenth": 10, "last": 0, "final": 0}
_ORDINAL_PAGE = re.compile(
    r"(?:\b(?:only|just)\s+)?(?:\b(?:on|in|from|for|of|at)\s+)?\bthe\s+(?P<o>" + "|".join(_ORDINALS)
    + r"|\d{1,4}(?:st|nd|rd|th))\s+page\b", re.I)
#: "the last page": resolved against the document's page count when proposing.
LAST_PAGE = -1


def _parse_pages(text: str) -> tuple[Optional[set], bool, str]:
    """(0-based pages or None, only, the text with the page phrase removed)."""
    pages: set = set()
    only = bool(re.search(r"\b(?:only|just)\b", text, re.I))
    rest = text
    for m in list(_ORDINAL_PAGE.finditer(text)):
        word = m.group("o").lower()
        number = _ORDINALS.get(word, None)
        if number is None:
            number = int(re.match(r"\d+", word).group(0))
        pages.add(LAST_PAGE if number == 0 else number - 1)
        rest = rest.replace(m.group(0), " ")
    text = rest
    for m in list(_PAGES.finditer(text)):
        for part in re.split(r"\s*(?:,|and|&|\+)\s*", m.group("list")):
            part = re.sub(r"^pages?\s*", "", part.strip(), flags=re.I)
            r = re.match(rf"^({_NUM})\s*(?:-|–|to|through|thru)\s*({_NUM})$", part, re.I)
            if r:
                a, b = int(r.group(1)), int(r.group(2))
                pages.update(range(min(a, b) - 1, max(a, b)))
            elif part.isdigit():
                pages.add(int(part) - 1)
        rest = rest.replace(m.group(0), " ")
    rest = re.sub(r"\s+", " ", rest).strip(" ,.")
    rest = re.sub(r"[\s,]+(?:but|and|though|however|yet)$", "", rest, flags=re.I)
    if not pages:
        return None, False, text.strip()
    return {p for p in pages if p >= 0 or p == LAST_PAGE}, only, rest


def _clean_value(value: str) -> str:
    value = value.strip().strip(" ,.;:!?")
    value = re.sub(r"[\s,]+(?:but|and|though|however|yet|then)$", "", value, flags=re.I)
    quoted = re.fullmatch(r"[\"'“‘](.+)[\"'”’]", value)
    if quoted:
        return quoted.group(1).strip()
    for _ in range(3):
        value = _VALUE_NOISE.sub("", value).strip()
        value = _VALUE_TAIL.sub("", value).strip()
    value = re.sub(r"^(?:on|in|from|of)\s+(?:this|that|the)\s+page\s*$", "", value, flags=re.I).strip()
    return value.strip(" ,.;:!?\"'“”‘’")


def _types_in(value: str) -> Optional[frozenset]:
    v = re.sub(r"^(?:all|every|each|any)\s+(?:of\s+)?(?:the\s+)?|^the\s+", "", value.strip(), flags=re.I)
    v = re.sub(r"^(?:client'?s?|taxpayer'?s?|spouse'?s?|the|their|his|her)\s+", "", v, flags=re.I)
    for pattern, types in _TYPE_WORDS:
        if re.fullmatch(pattern, v, re.I):
            return types
    return None


def parse(text: str) -> Optional[Command]:
    """The request in `text` as a Command, or None when no rule understands it."""
    raw = " ".join((text or "").split())
    if not raw:
        return None
    t = _POLITE.sub("", raw, count=1)
    t = _TAIL.sub("", t).strip()
    if not t:
        return None
    if _UNDO.search(t):
        return Command("undo")
    if _HELP.search(t):
        return Command("help")

    pages, only, rest = _parse_pages(t)
    page_words = re.compile(r"\b(?:on |in |for )?(?:this|that|the|those|these) pages?\b", re.I)

    if _RECHECK.search(t):
        return Command("recheck", pages=pages, only=only)

    if pages is not None and _NON_PII.search(t):
        return Command("fix_non_pii", pages=pages, only=only)
    m = _NOT_PII_VALUE.match(rest)
    if m and pages is None:
        return Command("keep", value=_clean_value(m.group("v")))

    for pattern in _CHANGE:
        m = pattern.match(rest)
        if m:
            value, new = _clean_value(m.group("v")), _clean_value(m.group("n"))
            if value and new and not _ALL_PII.match(value):
                return Command("change", value=value, replacement=new, pages=pages, only=only)

    for pattern in (_BLACKOUT, _BLACKOUT_TAIL):
        m = pattern.match(rest)
        if m:
            value = _clean_value(page_words.sub("", m.group("v")))
            if _ALL_PII.match(value or "it") and pages is not None:
                return Command("blackout", value="*", pages=pages, only=only)
            return _value_command("blackout", value, pages, only)

    if pages is not None and _REMOVE_CHANGES.search(t):
        target = re.sub(r".*?\b(?:anonymi[sz]ations?|redactions?|pseudonymi[sz]ations?|changes|replacements?|edits?|"
                        r"red text|pseudonyms?)\b\s*(?:of|for|on|from)?\s*", "", rest, count=1, flags=re.I)
        target = _clean_value(page_words.sub("", target))
        if not target or _ALL_PII.match(target) or re.fullmatch(r"(?:from|on|in)?\s*(?:it|here)?", target, re.I):
            return Command("page_keep", pages=pages, only=True)

    m = _KEEP.match(rest)
    if m:
        value = _clean_value(page_words.sub("", m.group("v")))
        if (not value or _ALL_PII.match(value)) and pages is not None:
            return Command("page_keep", pages=pages, only=True)
        if value:
            return _value_command("keep", value, pages, only)

    m = _ANONYMIZE.match(rest)
    if m:
        value = _clean_value(page_words.sub("", m.group("v")))
        if not value or _ALL_PII.match(value):
            return Command("page_anonymize", pages=pages, only=only)
        return _value_command("anonymize", value, pages, only)

    if pages is not None and _NON_PII.search(t):
        return Command("fix_non_pii", pages=pages, only=only)
    return None


def _value_command(action: str, value: str, pages, only) -> Optional[Command]:
    if not value:
        return None
    types = _types_in(value)
    return Command(action, value="" if types else value, pages=pages, only=only, types=types)


# -- doing it ----------------------------------------------------------------------

HELP_TEXT = (
    "Tell me what to change, for example:\n"
    "• change all Jane Roe to John Doe\n"
    "• black out 512-48-7391   • black out all SSNs\n"
    "• anonymize Brindlewood Fabrication   • don't anonymize Federal\n"
    "• anonymize all PII on page 3   • remove the anonymization on page 5\n"
    "• page 4 has a lot of non-PII redacted, fix it\n"
    "• re-check everything   • undo\n"
    "A change to a value applies to every place it appears unless you name pages "
    "(“only on page 3”). You see what will change before anything is applied."
)


@dataclass
class _Snapshot:
    candidates: list
    fields: dict
    decisions: dict
    reviewed: set
    records: dict
    taken: set


class Assistant:
    """Turns requests into proposals on one review session, and undoes them."""

    def __init__(self, session, interpreter: Optional[Callable[[str], Optional[Command]]] = None):
        self.session = session
        self.interpreter = interpreter
        self._history: list[_Snapshot] = []

    # -- entry point ---------------------------------------------------------------

    def propose(self, text: str) -> Proposal:
        command = parse(text)
        if command is None and self.interpreter is not None:
            try:
                command = self.interpreter(text)
            except Exception:  # noqa: BLE001 - interpretation is a convenience
                command = None
            if command is not None:
                command.source = "ai"
        if command is None:
            return Proposal("I did not understand that as a change I can make.\n\n" + HELP_TEXT)
        return self.proposal_for(command)

    def proposal_for(self, command: Command) -> Proposal:
        session = self.session
        if session is None or session.detection is None or session.document is None:
            return Proposal("Open and analyse a document first.")
        if command.pages is not None:
            count = session.document.page_count
            command.pages = {count - 1 if p == LAST_PAGE else p for p in command.pages}
            bad = sorted(p + 1 for p in command.pages if p >= count)
            command.pages = {p for p in command.pages if p < count}
            if not command.pages:
                return Proposal(f"This document has {count} page(s); there is no page {', '.join(map(str, bad))}.")
        handler = getattr(self, f"_propose_{command.action}", None)
        if handler is None:
            return Proposal("I did not understand that as a change I can make.\n\n" + HELP_TEXT)
        proposal = handler(command)
        proposal.command = command
        if command.source == "ai" and proposal.apply is not None:
            proposal.summary = "I read your request as: " + proposal.summary
        return proposal

    # -- undo ----------------------------------------------------------------------

    def _snapshot(self) -> None:
        s = self.session
        registry = s.registry
        self._history.append(_Snapshot(
            candidates=list(s.detection.candidates),
            fields={c.id: (c.pii_type, c.blackout, c.needs_review, c.ambiguous, c.review_reason)
                    for c in s.detection.candidates},
            decisions={k: copy.copy(v) for k, v in s.decisions.decisions.items()},
            reviewed=set(s.decisions.reviewed),
            records={k: copy.copy(v) for k, v in registry._records.items()} if registry is not None else {},
            taken=set(registry._taken) if registry is not None else set(),
        ))
        del self._history[:-20]

    def can_undo(self) -> bool:
        return bool(self._history)

    def _propose_undo(self, command: Command) -> Proposal:
        if not self._history:
            return Proposal("There is nothing from this chat to undo. (Changes made with the buttons "
                            "are undone with the buttons.)")
        return Proposal("Undo the last change made from this chat.", apply=self._undo)

    def _undo(self) -> str:
        snap = self._history.pop()
        s = self.session
        s.detection.candidates[:] = snap.candidates
        for c in s.detection.candidates:
            if c.id in snap.fields:
                c.pii_type, c.blackout, c.needs_review, c.ambiguous, c.review_reason = snap.fields[c.id]
        s.decisions.decisions.clear()
        s.decisions.decisions.update(snap.decisions)
        s.decisions.reviewed.clear()
        s.decisions.reviewed.update(snap.reviewed)
        if s.registry is not None:
            s.registry._records.clear()
            s.registry._records.update(snap.records)
            s.registry._taken.clear()
            s.registry._taken.update(snap.taken)
        s.decisions._notify()
        return "Undone. The document is back to how it was before that request."

    def _run(self, fn: Callable[[], str]) -> Callable[[], str]:
        def apply() -> str:
            self._snapshot()
            try:
                return fn()
            except Exception:
                self._undo()
                raise
        return apply

    # -- finding what a request refers to -----------------------------------------------

    def _plan_targets(self) -> list:
        try:
            return list(self.session.plan().targets)
        except Exception:  # noqa: BLE001
            return []

    def _resolve(self, value: str) -> tuple[list[str], str]:
        """The ORIGINAL value(s) `value` refers to: the value itself where it is in
        the document, or the originals behind a replacement the person sees
        (\"change Patricia Lewis to John Doe\" names the pseudonym)."""
        s = self.session
        key = fold(value)
        if not key:
            return [], ""
        if s.search_occurrences(value):
            return [value], ""
        originals = sorted({t.original.strip() for t in self._plan_targets()
                            if t.replacement and fold(t.replacement) == key})
        if originals:
            return originals, f"“{value}” is the replacement shown for “{', '.join(originals)}”"
        return [], ""

    def _same_value(self, text: str) -> list[Candidate]:
        key = fold(text)
        return [c for c in self.session.detection.candidates if fold(c.text) == key]

    def _in_scope(self, cands, pages) -> list:
        return [c for c in cands if pages is None or c.page_no in pages]

    @staticmethod
    def _pages_text(pages) -> str:
        pages = sorted({p + 1 for p in pages})
        if not pages:
            return ""
        if len(pages) > 8:
            return f"{len(pages)} pages ({', '.join(map(str, pages[:6]))}, …)"
        return ("page " if len(pages) == 1 else "pages ") + ", ".join(map(str, pages))

    def _not_found(self, value: str) -> Proposal:
        return Proposal(
            f"I could not find “{value}” in this document's text, or as a replacement shown in it. "
            "Check the spelling (copy it from the page if you can). A scanned page has no text to search."
        )

    def _occurrences(self, text: str, pages) -> list:
        return [h for h in self.session.search_occurrences(text) if pages is None or h.page_no in pages]

    # -- creating candidates for occurrences nothing detected ----------------------------

    def _infer_type(self, text: str) -> PiiType:
        s = self.session
        same = [c for c in self._same_value(text) if c.pii_type is not PiiType.UNCLASSIFIED_GROUP_VALUE]
        if same:
            return same[0].pii_type
        if s.registry is not None:
            normalized = s.registry.normalize(text)
            for record in s.registry.records:
                if record.key.normalized == normalized:
                    return record.key.pii_type
            names = s.registry.names
            if names is not None and any(names.known(w) for w in text.split()):
                return PiiType.PERSON
        return PiiType.UNCLASSIFIED_GROUP_VALUE

    def _ensure(self, text: str, pages, kind: Optional[PiiType] = None, blackout: bool = False) -> list:
        """Every occurrence of `text` on `pages` as a candidate: the existing one
        where a detector found it, a user-added one where nothing did."""
        s = self.session
        kind = kind or self._infer_type(text)
        by_span = {(c.line.key(), c.start, c.end): c for c in s.detection.candidates}
        out: list = []
        index = s._search_index()
        lines = {(p, ln.key()): ln for p, ln, _f, _m in index["lines"]}
        for hit in s._hits(text, index):
            if pages is not None and hit.page_no not in pages:
                continue
            line = next((ln for (p, k), ln in lines.items()
                         if p == hit.page_no and ln.text == hit.line_text and ln.rect_for(hit.start, hit.end) == hit.rect),
                        None)
            if line is None:
                continue
            exact = by_span.get((line.key(), hit.start, hit.end))
            if exact is not None:
                out.append(exact)
                continue
            if hit.candidate is not None and hit.candidate.start <= hit.start and hit.end <= hit.candidate.end:
                out.append(hit.candidate)       # inside a longer value already covered
                continue
            if hit.status == "protected" and blackout is False and kind is PiiType.UNCLASSIFIED_GROUP_VALUE:
                # The form's own words: never turned into a value by a guess.
                continue
            c = Candidate(
                pii_type=kind, text=line.text[hit.start:hit.end], page_no=hit.page_no, rect=hit.rect,
                line=line, start=hit.start, end=hit.end, confidence=1.0, source=Source.MANUAL,
                evidence=[Evidence(Source.MANUAL, "asked for in the chat", 1.0)], blackout=blackout,
            )
            s.detection.candidates.append(c)
            s.decisions.add_manual(c)
            by_span[(line.key(), hit.start, hit.end)] = c
            out.append(c)
        seen: set = set()
        return [c for c in out if not (c.id in seen or seen.add(c.id))]

    # -- value actions ---------------------------------------------------------------

    def _propose_change(self, cmd: Command) -> Proposal:
        if cmd.types:
            return Proposal("Tell me the value to change, e.g. “change Jane Roe to John Doe”. "
                            "To change every value of a kind, use “anonymize all SSNs”.")
        originals, note = self._resolve(cmd.value)
        if not originals:
            return self._not_found(cmd.value)
        hits = [h for o in originals for h in self._occurrences(o, cmd.pages)]
        if not hits:
            return Proposal(f"“{cmd.value}” does not appear on {self._pages_text(cmd.pages)}.")
        pages = {h.page_no for h in hits}
        scope = (f"only on {self._pages_text(pages)}" if cmd.pages is not None
                 else f"everywhere it appears ({self._pages_text(pages)}), including other ways the same "
                      "person or value is written")
        summary = (f"Change “{' / '.join(originals)}” to “{cmd.replacement}” in "
                   f"{len(hits)} place(s), {scope}.")
        warning = ""
        if cmd.pages is not None:
            elsewhere = [h for o in originals for h in self._occurrences(o, None) if h.page_no not in cmd.pages]
            if elsewhere:
                warning = (f"It also appears on {self._pages_text({h.page_no for h in elsewhere})}, which keep "
                           "their current treatment - the same person would then have two different names.")

        def apply() -> str:
            s = self.session
            shown = {t.candidate_id: t.replacement for t in self._plan_targets()} if cmd.pages is not None else {}
            done = 0
            for original in originals:
                cands = self._ensure(original, cmd.pages)
                if not cands:
                    continue
                if cmd.pages is None:
                    result = s.apply_to_entity(cands[0], DecisionState.EDITED, replacement=cmd.replacement,
                                               explicit=(original,), also=cands)
                    done += len(result.applied)
                else:
                    # One value has one replacement in the plan; occurrences on the
                    # other pages keep the one they show now, pinned.
                    for c in self._same_value(original):
                        if c.page_no not in cmd.pages and c.id in shown and not c.blackout:
                            s.decisions.edit([c], shown[c.id])
                    s.decisions.edit(cands, cmd.replacement)
                    s.decisions.mark_reviewed(cands, True)
                    done += len(cands)
                for c in cands:
                    c.blackout = False
                    c.needs_review = False
                    c.ambiguous = False
                if cmd.pages is None and s.registry is not None:
                    s.registry.override(cands[0].pii_type, original, cmd.replacement)
            return f"Done: {done} place(s) now read “{cmd.replacement}”."

        return Proposal(summary, details=[note] if note else [], apply=self._run(apply), warning=warning)

    def _propose_blackout(self, cmd: Command) -> Proposal:
        if cmd.value == "*":
            return self._page_wide(cmd, blackout=True)
        return self._value_action(cmd, "blackout")

    def _propose_anonymize(self, cmd: Command) -> Proposal:
        return self._value_action(cmd, "anonymize")

    def _propose_keep(self, cmd: Command) -> Proposal:
        return self._value_action(cmd, "keep")

    def _value_action(self, cmd: Command, action: str) -> Proposal:
        verb = {"blackout": "Black out", "anonymize": "Replace (pseudonymize)", "keep": "Leave readable"}[action]
        if cmd.types:
            return self._type_action(cmd, action, verb)
        originals, note = self._resolve(cmd.value)
        if not originals:
            return self._not_found(cmd.value)
        hits = [h for o in originals for h in self._occurrences(o, cmd.pages)]
        if not hits:
            return Proposal(f"“{cmd.value}” does not appear on {self._pages_text(cmd.pages)}.")
        pages = {h.page_no for h in hits}
        scope = (f"only on {self._pages_text(pages)}" if cmd.pages is not None
                 else f"everywhere it appears ({self._pages_text(pages)})")
        summary = f"{verb} “{' / '.join(originals)}” in {len(hits)} place(s), {scope}."
        details = [note] if note else []
        warning = ""
        if action == "keep":
            protected = [h for h in hits if h.status == "protected"]
            if len(protected) == len(hits):
                return Proposal(f"“{cmd.value}” is the form's own text and is already left as it is.")
            if cmd.pages is not None:
                elsewhere = [h for o in originals for h in self._occurrences(o, None)
                             if h.page_no not in cmd.pages and h.status == "redacted"]
                if elsewhere:
                    warning = (f"It stays replaced on {self._pages_text({h.page_no for h in elsewhere})}; "
                               "readable here, it can reveal what the replacement elsewhere stands for.")
        kind = self._infer_type(originals[0])
        if action == "anonymize" and kind is PiiType.UNCLASSIFIED_GROUP_VALUE:
            details.append("Nothing says what kind of value this is, so it gets a generic replacement of the "
                           "same shape. Say “change it to …” to choose the replacement yourself.")

        def apply() -> str:
            s = self.session
            total = 0
            for original in originals:
                if action == "keep":
                    cands = self._in_scope(self._same_value(original), cmd.pages)
                    if not cands:
                        continue
                    if cmd.pages is None:
                        result = s.apply_to_entity(cands[0], DecisionState.SKIPPED, also=cands)
                        cands = result.applied
                    else:
                        s.decisions.set_state(cands, DecisionState.SKIPPED)
                    s.decisions.mark_reviewed(cands, True)
                    total += len(cands)
                    continue
                cands = self._ensure(original, cmd.pages, blackout=action == "blackout")
                if not cands:
                    continue
                if cmd.pages is None and action == "anonymize":
                    result = s.apply_to_entity(cands[0], DecisionState.ACCEPTED, explicit=(original,), also=cands)
                    cands = list({c.id: c for c in list(result.applied) + cands}.values())
                for c in cands:
                    c.blackout = action == "blackout"
                    c.ambiguous = False
                    c.needs_review = False
                live = [c for c in cands if s.decisions.state(c) is not DecisionState.MANUALLY_ADDED]
                if live:
                    s.decisions.set_state(live, DecisionState.ACCEPTED)
                s.decisions.mark_reviewed(cands, True)
                total += len(cands)
            done = {"blackout": "blacked out", "anonymize": "replaced", "keep": "left readable"}[action]
            return f"Done: {total} place(s) {done}."

        return Proposal(summary, details=details, apply=self._run(apply), warning=warning)

    def _type_action(self, cmd: Command, action: str, verb: str) -> Proposal:
        s = self.session
        cands = [c for c in self._in_scope(s.detection.candidates, cmd.pages) if c.pii_type in cmd.types]
        if action == "keep":
            cands = [c for c in cands if s.decisions.is_actionable(c)]
        names = ", ".join(sorted(t.value.replace("_", " ").lower() for t in cmd.types))
        where = f" on {self._pages_text(cmd.pages)}" if cmd.pages is not None else ""
        if not cands:
            return Proposal(f"I found no {names} value{where} to change.")
        values = sorted({" ".join(c.text.split()) for c in cands})
        summary = f"{verb} every {names} value{where}: {len(values)} value(s) in {len(cands)} place(s)."
        details = [", ".join(values[:12]) + (" …" if len(values) > 12 else "")]

        def apply() -> str:
            if action == "keep":
                s.decisions.set_state(cands, DecisionState.SKIPPED)
            else:
                for c in cands:
                    c.blackout = action == "blackout"
                    c.ambiguous = False
                    c.needs_review = False
                s.decisions.set_state(cands, DecisionState.ACCEPTED)
            s.decisions.mark_reviewed(cands, True)
            extra = 0
            if action != "keep" and cmd.pages is None:
                # Consistency: the same values where no detector put a candidate.
                for value in values:
                    for c in self._ensure(value, None, kind=next(x.pii_type for x in cands if " ".join(x.text.split()) == value),
                                          blackout=action == "blackout"):
                        if c not in cands:
                            c.blackout = action == "blackout"
                            extra += 1
            return f"Done: {len(cands) + extra} place(s) changed."

        return Proposal(summary, details=details, apply=self._run(apply))

    # -- page actions -------------------------------------------------------------------

    def _propose_page_keep(self, cmd: Command) -> Proposal:
        s = self.session
        if cmd.pages is None:
            return Proposal("Which page? For example “remove the anonymization on page 5”. "
                            "To undo my last change, say “undo”.")
        cands = [c for c in self._in_scope(s.detection.candidates, cmd.pages) if s.decisions.is_actionable(c)]
        if not cands:
            return Proposal(f"Nothing is being changed on {self._pages_text(cmd.pages)}.")
        values = sorted({" ".join(c.text.split()) for c in cands})
        elsewhere = {c.page_no for c in s.detection.candidates
                     if c.page_no not in cmd.pages and s.decisions.is_actionable(c)
                     and fold(c.text) in {fold(v) for v in values}}
        warning = ""
        if elsewhere:
            warning = (f"Some of these values are also replaced on {self._pages_text(elsewhere)} and stay replaced "
                       f"there; left readable on {self._pages_text(cmd.pages)}, they reveal what those "
                       "replacements stand for.")

        def apply() -> str:
            s.decisions.set_state(cands, DecisionState.SKIPPED)
            s.decisions.mark_reviewed(cands, True)
            return f"Done: {len(cands)} change(s) removed on {self._pages_text(cmd.pages)}."

        return Proposal(
            f"Remove every change on {self._pages_text(cmd.pages)}: {len(values)} value(s) in "
            f"{len(cands)} place(s) will be left as they are in the original.",
            details=[", ".join(values[:12]) + (" …" if len(values) > 12 else "")],
            apply=self._run(apply), warning=warning,
        )

    def _propose_page_anonymize(self, cmd: Command) -> Proposal:
        return self._page_wide(cmd, blackout=False)

    def _page_wide(self, cmd: Command, blackout: bool) -> Proposal:
        s = self.session
        # A request naming pages is the person's newest word on those pages: it
        # covers values they kept there earlier. Without pages, their keeps stand.
        named = cmd.pages is not None
        held = [c for c in self._in_scope(s.detection.candidates, cmd.pages)
                if (blackout or not s.decisions.is_actionable(c))
                and (named or s.decisions.origin(c) != "USER_KEPT")]
        typed = [c for c in held if blackout or c.pii_type is not PiiType.UNCLASSIFIED_GROUP_VALUE]
        untyped = [c for c in held if c not in typed]
        where = f"on {self._pages_text(cmd.pages)}" if cmd.pages is not None else "in the document"
        kept_by_you = [] if named else [c for c in s.detection.candidates if s.decisions.origin(c) == "USER_KEPT"]
        if not typed:
            msg = f"Every value found {where} is already being changed."
            if untyped:
                msg += (f" {len(untyped)} value(s) nothing could identify are left readable - say "
                        f"“black out …” or “change … to …” for those.")
            return Proposal(msg + " To look for values that were missed, say “re-check”.")
        values = sorted({" ".join(c.text.split()) for c in typed})
        carry = cmd.pages is not None and not cmd.only
        verb = "Black out" if blackout else "Replace"
        summary = f"{verb} {len(values)} value(s) {where} that were waiting for review or kept ({len(typed)} place(s))"
        summary += (", and the same values wherever else they appear." if carry else ".")
        details = [", ".join(values[:12]) + (" …" if len(values) > 12 else "")]
        if untyped:
            details.append(f"{len(untyped)} value(s) nothing could identify stay readable (no fitting replacement); "
                           "name them with “change … to …” or black them out.")
        if kept_by_you:
            details.append(f"{len(kept_by_you)} place(s) you chose to keep stay as they are.")

        def apply() -> str:
            for c in typed:
                c.ambiguous = False
                c.needs_review = False
                if blackout:
                    c.blackout = True
            s.decisions.set_state(typed, DecisionState.ACCEPTED)
            s.decisions.mark_reviewed(typed, True)
            extra = 0
            if carry or cmd.pages is None:
                for value in values:
                    kind = next(c.pii_type for c in typed if " ".join(c.text.split()) == value)
                    for c in self._ensure(value, None, kind=kind, blackout=blackout):
                        if c in typed or (not named and s.decisions.origin(c) == "USER_KEPT"):
                            continue
                        c.ambiguous = False
                        c.needs_review = False
                        c.blackout = blackout or c.blackout
                        s.decisions.set_state([c], DecisionState.ACCEPTED)
                        s.decisions.mark_reviewed([c], True)
                        extra += 1
            return f"Done: {len(typed)} place(s) {where}" + (f" and {extra} elsewhere" if extra else "") + " changed."

        return Proposal(summary, details=details, apply=self._run(apply))

    # -- "page 4 has non-PII redacted, fix it" ---------------------------------------------

    def non_pii_reasons(self, c: Candidate) -> str:
        """Why an applied value looks like the form's own text, or "" if it does not."""
        from ..decisions.authorization import is_amount_shaped
        from ..detection.heuristics import FORM_VOCABULARY

        s = self.session
        text = " ".join(c.text.split())
        protection = getattr(s.detection, "protection", None)
        if protection is not None and c.line is not None:
            for region in protection.regions_for(c.line):
                if region.overlaps(c.start, c.end) and region.hard:
                    return f"it is the form's {region.kind.value.replace('_', ' ').lower()}"
        styles = getattr(s.detection, "form_styles", None)
        if styles and c.line is not None:
            from ..detection.layout_style import in_form_style

            if in_form_style(c.line, styles) and not any(ch.isdigit() for ch in text):
                return "it is printed in the form's own typeface"
        if is_amount_shaped(text):
            return "it is an amount"
        if re.fullmatch(r"\(?\d{1,2}[a-z]?\)?|[A-Za-z]", text):
            return "it is a line or box number"
        words = re.findall(r"[A-Za-z']+", text)
        if words and not any(ch.isdigit() for ch in text) and all(
                w.lower() in FORM_VOCABULARY or w.lower().strip("'") in FORM_VOCABULARY for w in words):
            return "it is made only of ordinary form words"
        evidence = {e.source for e in c.evidence} | {c.source}
        if (not c.label_confirmed and evidence <= {Source.NER, Source.AUDIT}
                and not any(ch.isdigit() for ch in text)):
            return "only a language model suggested it, and no label confirms it"
        return ""

    def _propose_fix_non_pii(self, cmd: Command) -> Proposal:
        s = self.session
        applied = [c for c in self._in_scope(s.detection.candidates, cmd.pages)
                   if s.decisions.is_actionable(c) and c.source is not Source.MANUAL
                   and not s.decisions.origin(c).startswith("USER")]
        suspects = [(c, why) for c in applied if (why := self.non_pii_reasons(c))]
        where = self._pages_text(cmd.pages) if cmd.pages is not None else "the document"
        if not suspects:
            shown = sorted({(" ".join(c.text.split()), c.pii_type.value.replace('_', ' ').lower()) for c in applied})
            listing = "; ".join(f"{v} ({t})" for v, t in shown[:15])
            return Proposal(
                f"Nothing changed on {where} looks like form text to me. These are the values being replaced there"
                + (f": {listing}" if listing else " (none)")
                + ". Tell me which to leave alone, e.g. “don't anonymize Federal”."
            )
        values = sorted({" ".join(c.text.split()): why for c, why in suspects}.items())
        carry = not cmd.only
        summary = (f"Leave {len(values)} value(s) on {where} as they are in the original"
                   + (" (and wherever else the same words are being replaced)" if carry else "") + ":")
        details = [f"“{v}” - {why}" for v, why in values[:15]]
        if len(values) > 15:
            details.append(f"… and {len(values) - 15} more")
        details.append("Anything still wrong after this: name it (“don't anonymize …”).")

        def apply() -> str:
            targets = [c for c, _ in suspects]
            if carry:
                keys = {fold(v) for v, _ in values}
                targets += [c for c in s.detection.candidates
                            if fold(c.text) in keys and c not in targets and c.source is not Source.MANUAL
                            and not s.decisions.origin(c).startswith("USER")]
            s.decisions.set_state(targets, DecisionState.SKIPPED)
            s.decisions.mark_reviewed(targets, True)
            return f"Done: {len(targets)} place(s) restored to the original text."

        return Proposal(summary, details=details, apply=self._run(apply))

    # -- re-check ---------------------------------------------------------------------

    def _propose_recheck(self, cmd: Command) -> Proposal:
        where = f" on {self._pages_text(cmd.pages)}" if cmd.pages is not None else ""
        return Proposal(
            f"Re-check the document{where}: look again at the redacted result for anything still readable, "
            "and replace every remaining occurrence of a value that is already being changed elsewhere. "
            "New findings that are not certain go to the review list.",
            apply=self._run(lambda: self.recheck(cmd.pages)),
        )

    def recheck(self, pages=None) -> str:
        s = self.session
        found = 0
        try:
            found = s.run_second_pass()
        except Exception:  # noqa: BLE001 - advisory
            found = 0
        replaced = held = 0
        for leftover in s.find_leftovers():
            for hit in leftover.hits:
                if pages is not None and hit.page_no not in pages:
                    continue
                c = hit.candidate
                if c is not None and (c.ambiguous or s.decisions.origin(c) == "USER_KEPT"):
                    held += 1
                    continue
                kind = next((PiiType[x] for x in PiiType.__members__ if PiiType[x].value == leftover.pii_type),
                            PiiType.UNCLASSIFIED_GROUP_VALUE)
                for made in self._ensure(hit.line_text[hit.start:hit.end], {hit.page_no}, kind=kind):
                    if made.line.text != hit.line_text or made.start != hit.start:
                        continue
                    if made.ambiguous or s.decisions.origin(made) == "USER_KEPT":
                        held += 1
                        continue
                    made.needs_review = False
                    if s.decisions.state(made) is not DecisionState.MANUALLY_ADDED:
                        s.decisions.set_state([made], DecisionState.ACCEPTED)
                    s.decisions.mark_reviewed([made], True)
                    replaced += 1
        parts = [f"Re-check done: {replaced} more occurrence(s) of values already being changed are now replaced"]
        if found:
            parts.append(f"{found} new possible value(s) were added to the review list")
        if held:
            parts.append(f"{held} occurrence(s) were left for you because their context is unclear "
                         "or you chose to keep them")
        if not (replaced or found or held):
            return "Re-check done: nothing further found."
        return "; ".join(parts) + "."
