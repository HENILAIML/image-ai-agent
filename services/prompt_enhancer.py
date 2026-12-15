"""Deterministic template-based prompt enhancement staying within a concise token budget for Flux.2 Klein."""
from __future__ import annotations

import re
from typing import Any

import config

_DEFAULT_STYLE_SUFFIX = "high detail, crisp focus, balanced lighting"


def _clean_phrase(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip(" ,.;:")


def _join_unique(items: list[str], limit: int = 4) -> str:
    seen: set[str] = set()
    picked: list[str] = []
    for raw in items:
        clean = _clean_phrase(raw)
        key = clean.lower()
        if clean and key not in seen:
            seen.add(key)
            picked.append(clean)
        if len(picked) >= limit:
            break
    return ", ".join(picked)


def _truncate_words(text: str, max_words: int) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text
    trimmed = " ".join(words[:max_words]).rstrip(",;:")
    return trimmed


def enhance_prompt(original_prompt: str, analysis: dict[str, Any] | None = None, max_words: int | None = None) -> dict[str, str]:
    """Build a concise, CLIP-friendly enhanced prompt without modifying original_prompt.

    Priority order:
    1. User's original intent
    2. Subject / products / objects (or concise description)
    3. Main colors
    4. Background
    5. Visual composition & product characteristics
    6. Style/quality keywords
    """
    raw_original = original_prompt if original_prompt is not None else ""
    clean_intent = _clean_phrase(raw_original)
    word_budget = max(12, int(max_words or config.ENHANCED_PROMPT_MAX_WORDS))
    info = analysis if isinstance(analysis, dict) else {}

    products = info.get("products") if isinstance(info.get("products"), list) else []
    objects = info.get("objects") if isinstance(info.get("objects"), list) else []
    colors = info.get("main_colors") if isinstance(info.get("main_colors"), list) else []
    characteristics = info.get("product_characteristics") if isinstance(info.get("product_characteristics"), list) else []
    description = _clean_phrase(info.get("description", ""))
    background = _clean_phrase(info.get("background", ""))
    composition = _clean_phrase(info.get("visual_composition", ""))

    # Prioritize subject/products first, falling back to objects or description
    subject_str = _join_unique([str(x) for x in products] + [str(x) for x in objects], limit=4)
    if not subject_str and description:
        subject_str = description
    elif description and len(subject_str.split()) < 6:
        # Include concise description context if subject list is very short
        if subject_str.lower() not in description.lower():
            subject_str = f"{subject_str}, {description}"
        else:
            subject_str = description

    sections: list[str] = []
    if clean_intent:
        sections.append(clean_intent)
    if subject_str:
        sections.append(f"featuring {subject_str}" if clean_intent else subject_str)

    color_str = _join_unique([str(x) for x in colors], limit=3)
    if color_str:
        sections.append(f"{color_str} color palette")

    if background:
        sections.append(f"against {background}" if not background.lower().startswith(("in ", "on ", "against ")) else background)

    if composition:
        sections.append(composition)

    char_str = _join_unique([str(x) for x in characteristics], limit=3)
    if char_str:
        sections.append(char_str)

    sections.append(_DEFAULT_STYLE_SUFFIX)

    # Assemble incrementally within word_budget so highest-priority clauses stay intact
    chosen: list[str] = []
    used_words = 0
    for idx, section in enumerate(sections):
        sec_words = section.split()
        if not sec_words:
            continue
        if idx == 0 and len(sec_words) > word_budget:
            chosen.append(_truncate_words(section, word_budget))
            used_words = word_budget
            break
        if used_words + len(sec_words) <= word_budget:
            chosen.append(section)
            used_words += len(sec_words)
        elif idx == 0:
            chosen.append(_truncate_words(section, word_budget))
            break

    enhanced = ", ".join(chosen)
    if not enhanced:
        enhanced = clean_intent or _DEFAULT_STYLE_SUFFIX

    return {
        "original_prompt": raw_original,
        "enhanced_prompt": _truncate_words(enhanced, word_budget),
    }
