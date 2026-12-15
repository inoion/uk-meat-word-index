"""The 31 reserved meat terms and whole-word matching (with plurals)."""
from __future__ import annotations

import re

ANIMALS = ["beef", "veal", "pork", "poultry", "chicken", "turkey", "duck", "goose", "lamb", "mutton", "ovine", "goat"]
CUTS = ["drumstick", "tenderloin", "sirloin", "flank", "loin", "ribs", "shoulder", "shank", "chop", "wing",
        "breast", "thigh", "brisket", "ribeye", "t-bone", "rump"]
OTHER = ["bacon", "steak", "liver"]
TERMS = ANIMALS + CUTS + OTHER
assert len(TERMS) == 31

# Regex body per term (plural / spelling variants). Matched case-insensitively on whole words.
PATTERNS = {
    "beef": r"beef(?:s)?",
    "veal": r"veals?",
    "pork": r"porks?",
    "poultry": r"poultry",
    "chicken": r"chickens?",
    "turkey": r"turkeys?",
    "duck": r"ducks?",
    "goose": r"goose|geese",
    "lamb": r"lambs?",
    "mutton": r"mutton",
    "ovine": r"ovine",
    "goat": r"goats?",
    "drumstick": r"drumsticks?",
    "tenderloin": r"tenderloins?",
    "sirloin": r"sirloins?",
    "flank": r"flanks?",
    "loin": r"loins?",
    "ribs": r"ribs?",
    "shoulder": r"shoulders?",
    "shank": r"shanks?",
    "chop": r"chops?",
    "wing": r"wings?",
    "breast": r"breasts?",
    "thigh": r"thighs?",
    "brisket": r"briskets?",
    "ribeye": r"rib[\s-]?eyes?",
    "t-bone": r"t[\s-]?bones?",
    "rump": r"rumps?",
    "bacon": r"bacons?",
    "steak": r"steaks?",
    "liver": r"livers?",
}

# Terms often used in non-meat senses: flagged for hand review, never dropped.
AMBIGUOUS = {"turkey", "duck", "goose", "wing", "chop", "shoulder", "flank", "loin", "rump", "liver", "goat", "lamb"}

# Search query variants per term (plurals where they help the retailer's search).
SEARCH_QUERIES = {t: [t] for t in TERMS}
SEARCH_QUERIES.update({
    "wing": ["wing", "wings"], "chop": ["chop", "chops"], "thigh": ["thigh", "thighs"],
    "steak": ["steak", "steaks"], "drumstick": ["drumstick", "drumsticks"], "ribs": ["ribs"],
    "t-bone": ["t-bone", "t bone"], "ribeye": ["ribeye", "rib eye"], "breast": ["breast", "breasts"],
})

_RX = {t: re.compile(rf"(?<![a-z0-9])(?:{p})(?![a-z0-9])", re.I) for t, p in PATTERNS.items()}


def match_terms(text: str) -> list[str]:
    """Return reserved terms found as whole words in text (order of TERMS)."""
    if not text:
        return []
    # "rib eye" should count as ribeye only, not also "ribs"
    found = [t for t in TERMS if _RX[t].search(text)]
    if "ribeye" in found and "ribs" in found:
        stripped = _RX["ribeye"].sub(" ", text)
        if not _RX["ribs"].search(stripped):
            found.remove("ribs")
    return found


def flags_for(terms: list[str]) -> list[str]:
    return ["ambiguous_term"] if any(t in AMBIGUOUS for t in terms) else []


def slug_to_text(slug: str) -> str:
    return slug.replace("-", " ")


def slug_match_terms(slug: str) -> list[str]:
    """Sitemap slugs lose hyphens; t-bone/rib-eye become 't bone'/'rib eye', which the patterns allow."""
    return match_terms(slug_to_text(slug))
