"""Definitions shared by every evaluation script, so all configs are scored alike."""

from __future__ import annotations

import re

# Phrases an answer uses when it declines ("not found in the documents",
# "I don't know", ...). A heuristic: good enough to compare configs, not exact.
ABSTAIN_RE = re.compile(
    r"not (?:be )?(?:found|present|available|mentioned|provided|contain|stated|specified|included)"
    r"|(?:doesn't|does not|do not|don't) (?:contain|mention|provide|include|specify|state)"
    r"|(?:i )?(?:don't|do not) know|no (?:relevant )?information|cannot (?:be )?(?:determined|answer)"
    r"|no relevant documents",
    re.IGNORECASE,
)
