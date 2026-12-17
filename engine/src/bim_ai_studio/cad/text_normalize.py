from __future__ import annotations

import re

_MTEXT_CTRL_RE = re.compile(r"\\[A-Za-z][^;]*;|\\[A-Za-z]|[\{\}]")
_WS_RE = re.compile(r"\s+")


def normalize_cad_text(text: str | None) -> str:
    """Normalize CAD escape sequences, SHX symbols, MTEXT codes, and whitespace."""
    if not text:
        return ""
    s = str(text)
    # Remove MTEXT inline formatting codes such as \fSimSun|b0|i0; or {\H0.8x;...}
    s = s.replace("\\P", " ").replace("\\p", " ")
    s = _MTEXT_CTRL_RE.sub("", s)
    # Standard AutoCAD %% escape codes
    s = (
        s.replace("%%P", "±")
        .replace("%%p", "±")
        .replace("%%C", "Φ")
        .replace("%%c", "Φ")
        .replace("%%D", "°")
        .replace("%%d", "°")
        .replace("%%130", "Φ")
        .replace("%%131", "Φ")
        .replace("%%132", "Φ")
    )
    # Common TSSD / PKPM private-use / extended GBK glyphs for steel bar grades
    for ch in ("\x82", "\x84", "\ue532", "\ue001", "\ue002"):
        s = s.replace(ch, "Φ")
    s = s.replace("×", "x").replace("X", "X")
    s = _WS_RE.sub(" ", s).strip()
    return s
