"""Strip store and payment details from receipt text before any LLM call.

Proposal: "keep data local and strip store and payment details before any LLM call".
"""

import re

_PATTERNS = [
    re.compile(r"\b(?:\d[ -]*?){13,19}\b"),  # card numbers
    re.compile(r"\*{2,}\d{2,4}"),  # masked cards like ****1234
    re.compile(
        r"\b(?:VISA|MASTERCARD|MC|AMEX|DEBIT|INTERAC|APPROVED|AUTH(?:ORIZATION)?)\b.*", re.I
    ),
    re.compile(r"\b(?:TC#|TR#|TERMINAL|REF#|SEQ#|ST#|OP#|TE#)\s*\S+", re.I),
    re.compile(r"\(?\d{3}\)?[ -.]?\d{3}[ -.]\d{4}"),  # phone numbers
]


def strip_sensitive(text: str) -> str:
    for pattern in _PATTERNS:
        text = pattern.sub("[removed]", text)
    return text
