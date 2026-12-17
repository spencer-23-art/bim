from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any

from bim_ai_studio.cad.text_normalize import normalize_cad_text
from bim_ai_studio.config import StudioConfig
from bim_ai_studio.schema.models import SectionSpec


_RECT_SEC_RE = re.compile(r"(?<!\d)(\d{3,4})\s*[xX×\*]\s*(\d{3,4})(?!\s*[xX×\*]\s*\d)")
_H_STEEL_RE = re.compile(
    r"\b(H[WMN]?)\s*(\d{2,4})\s*[xX×\*]\s*(\d{2,4})\s*[xX×\*]\s*(\d{1,3}(?:\.\d+)?)\s*[xX×\*]\s*(\d{1,3}(?:\.\d+)?)\b",
    re.I,
)
_CIRC_SEC_RE = re.compile(r"(?:[DΦ]\s*=?\s*|直径\s*)(\d{3,4})\b", re.I)

_BEAM_TAG_RE = re.compile(
    r"\b(?P<prefix>WKL|KZL|JZL|JKL|JLL|KL|LL|AL|QL|DL|JL|XL|GL|CL|L)"
    r"(?P<num>\d+[a-zA-Z]?)"
    r"(?:\((?P<span>\d+)(?P<cant>[ABab]?)\))?"
    r"(?:\s+(?P<sec>(?:H[WMN]?\s*)?\d{2,4}\s*[xX×\*]\s*\d{2,4}(?:\s*[xX×\*]\s*\d+(?:\.\d+)?\s*[xX×\*]\s*\d+(?:\.\d+)?)?))?"
    r"(?:.*?\((?P<offset>[+-]\d+\.\d+)\))?",
    re.I,
)

_COL_TAG_RE = re.compile(
    r"\b(?P<prefix>ZHZ|YBZ|GBZ|GJZ|MTZ|KZ|GZ|XZ|LZ|QZ|Z)"
    r"(?P<num>\d+[a-zA-Z]?)?\b"
    r"(?:\s*(?P<sec>(?:H[WMN]?\s*)?\d{2,4}\s*[xX×\*]\s*\d{2,4}(?:\s*[xX×\*]\s*\d+(?:\.\d+)?\s*[xX×\*]\s*\d+(?:\.\d+)?)?|[DΦ]\d{3,4}))?",
    re.I,
)

_ELEV_KEYWORD_RE = re.compile(
    r"(?:标高|底|顶|面|层|EL\.?|±)\s*[:：=]?\s*(?P<val>[+-±]?\d+\.\d{2,3})\s*m?",
    re.I,
)
_ELEV_PURE_RE = re.compile(r"^(?P<val>(?:[+-]|±)\d+\.\d{2,3})\s*m?$", re.I)
_BEAM_ABS_TOP_ELEV_RE = re.compile(r"\(梁顶标高\s*(?P<abs_elev>[+-]?\d+\.\d{2,3})\s*m?\)")
_AXIS_LABEL_RE = re.compile(
    r"^(?:\d{1,2}[a-zA-Z]?|[A-HJ-NP-Y]{1,2}|[1-9]/[A-HJ-NP-Y0-9]{1,2})$"
)


@lru_cache(maxsize=4)
def load_structural_rules(rules_path: str | None = None) -> dict[str, Any]:
    path = Path(rules_path) if rules_path else StudioConfig().rules_path
    with path.open("r", encoding="utf-8") as fp:
        return json.load(fp)


@dataclass(slots=True)
class ParsedBeamTag:
    code: str
    prefix: str
    category: str
    material: str
    span_count: int
    cantilever_flag: str
    section: SectionSpec | None
    elevation_offset_mm: float | None
    raw_text: str
    absolute_top_elevation_mm: float | None = None


@dataclass(slots=True)
class ParsedColumnTag:
    code: str
    prefix: str
    category: str
    material: str
    section: SectionSpec | None
    raw_text: str


def parse_section_text(text: str) -> SectionSpec | None:
    cleaned = normalize_cad_text(text)
    if not cleaned:
        return None
    m_h = _H_STEEL_RE.search(cleaned)
    if m_h:
        d, w, tw, tf = float(m_h.group(2)), float(m_h.group(3)), float(m_h.group(4)), float(m_h.group(5))
        return SectionSpec(
            shape="h_steel",
            depth_mm=d,
            width_mm=w,
            web_thickness_mm=tw,
            flange_thickness_mm=tf,
            raw_text=m_h.group(0),
        )
    m_rect = _RECT_SEC_RE.search(cleaned)
    if m_rect:
        b, h = float(m_rect.group(1)), float(m_rect.group(2))
        if 100.0 <= b <= 3500.0 and 100.0 <= h <= 4500.0:
            return SectionSpec(shape="rectangular", width_mm=b, depth_mm=h, raw_text=m_rect.group(0))
    m_circ = _CIRC_SEC_RE.search(cleaned)
    if m_circ:
        d = float(m_circ.group(1))
        if 150.0 <= d <= 5000.0:
            return SectionSpec(shape="circular", diameter_mm=d, raw_text=m_circ.group(0))
    return None


def parse_beam_tag(text: str) -> ParsedBeamTag | None:
    cleaned = normalize_cad_text(text)
    if not cleaned:
        return None
    # Reject clause prose such as "当编号为KL的楼层框架梁..."
    if len(cleaned) > 64 or any(ch in cleaned for ch in ("。", "；", "当", "应按", "详见")):
        return None
    m = _BEAM_TAG_RE.search(cleaned)
    if not m:
        return None
    prefix = m.group("prefix").upper()
    num = m.group("num")
    span = int(m.group("span")) if m.group("span") else 1
    cant = (m.group("cant") or "").upper()
    sec = parse_section_text(m.group("sec") or "")
    if sec is None:
        sec = parse_section_text(cleaned[m.end("num") :])
    offset_mm = None
    if m.group("offset"):
        offset_mm = round(float(m.group("offset")) * 1000.0, 2)
    abs_top_mm = None
    m_abs = _BEAM_ABS_TOP_ELEV_RE.search(cleaned)
    if m_abs:
        abs_top_mm = round(float(m_abs.group("abs_elev")) * 1000.0, 2)

    rules = load_structural_rules()
    meta = rules["beam_prefixes"].get(prefix, {"category": "beam", "material": "RC"})
    code = f"{prefix}{num}"
    if sec and sec.shape == "h_steel":
        material = "STEEL"
    else:
        material = "C30" if meta["material"] == "RC" else meta["material"]

    return ParsedBeamTag(
        code=code,
        prefix=prefix,
        category=meta["category"],
        material=material,
        span_count=span,
        cantilever_flag=cant,
        section=sec,
        elevation_offset_mm=offset_mm,
        raw_text=cleaned,
        absolute_top_elevation_mm=abs_top_mm,
    )


def parse_column_tag(text: str) -> ParsedColumnTag | None:
    cleaned = normalize_cad_text(text)
    if not cleaned or len(cleaned) > 40:
        return None
    if any(word in cleaned for word in ("详见", "详图", "刚架柱", "柱脚", "柱间", "说明")):
        return None
    m = _COL_TAG_RE.search(cleaned)
    if not m:
        return None
    prefix = m.group("prefix").upper()
    num = m.group("num") or ""
    # Pure 'Z' without number is too ambiguous unless explicitly paired with section
    if prefix == "Z" and not num:
        return None
    sec = parse_section_text(m.group("sec") or "")
    if sec is None:
        sec = parse_section_text(cleaned[m.end() :])
    rules = load_structural_rules()
    meta = rules["column_prefixes"].get(prefix, {"category": "column", "material": "RC"})
    code = f"{prefix}{num}"
    material = "STEEL" if (sec and sec.shape == "h_steel") or meta["material"] == "STEEL" else "C30"
    return ParsedColumnTag(
        code=code,
        prefix=prefix,
        category=meta["category"],
        material=material,
        section=sec,
        raw_text=cleaned,
    )


def parse_elevation_text(text: str) -> float | None:
    """Parse CAD elevation annotation in meters and return millimeters.

    Explicitly rejects clause numbers such as '4.3.10' or construction notes.
    """
    cleaned = normalize_cad_text(text)
    if not cleaned or len(cleaned) > 48:
        return None
    # Reject multi-dot clause numbers like 4.3.10
    if re.search(r"\d+\.\d+\.\d+", cleaned):
        return None
    m = _ELEV_PURE_RE.match(cleaned)
    if not m:
        m = _ELEV_KEYWORD_RE.search(cleaned)
    if not m:
        return None
    raw = m.group("val").replace("±", "+")
    try:
        meters = float(raw)
    except ValueError:
        return None
    if -100.0 <= meters <= 300.0:
        return round(meters * 1000.0, 2)
    return None


def is_valid_axis_label(text: str) -> bool:
    cleaned = normalize_cad_text(text)
    if not cleaned or len(cleaned) > 5:
        return False
    return bool(_AXIS_LABEL_RE.match(cleaned))
