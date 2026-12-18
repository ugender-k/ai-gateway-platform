"""Content-free policy outcomes for opt-in text screening."""

import re
import unicodedata

from .contracts import Chat, Failure

# Bounded patterns for common email addresses and credential shapes.
SENSITIVE = re.compile(
    r"(?<![\w.+%-])[\w.+%-]{1,64}@[\w.-]{1,253}\.[a-z]{2,63}\b"
    r"|\bbearer\s+\S{8,}"
    r"|\b(?:sk-|ghp_|github_pat_|hf_)[a-z0-9_-]{12,}"
    r"|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
    re.IGNORECASE,
)


def sensitive(content: str) -> bool:
    return bool(SENSITIVE.search(unicodedata.normalize("NFKC", content)))


def screen_input(chat: Chat, mode: str) -> None:
    if mode == "off":
        return
    if chat.stream and mode == "full":
        raise Failure(400, "stream_screening_unsupported")
    if any(sensitive(m.content) for m in chat.messages):
        raise Failure(400, "input_blocked")
