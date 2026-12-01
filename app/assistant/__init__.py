"""Ask for a change in plain words ("change all Jane Roe to John Doe",
"black out the SSNs", "page 4 has non-PII redacted - fix it").

Every request becomes one of a small set of ACTIONS on the review session -
the same operations the review buttons perform - and is shown as a proposal
(what will change, where) before anything is applied. One request, one undo.
"""

from .commands import Assistant, Command, Proposal, parse

__all__ = ["Assistant", "Command", "Proposal", "parse"]
