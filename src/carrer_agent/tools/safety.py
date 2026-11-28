"""Fast safety escalation pre-router and official contact finder."""

from typing import Optional

from carrer_agent.models.schemas import (
    EmergencyCheckResult,
    LanguageCode,
    OfficialContact,
)
from carrer_agent.repositories.base import SafeMigrateRepository

# High-signal distress keywords in English, Sinhala, and Tamil.
_EMERGENCY_PATTERNS: dict[str, list[str]] = {
    "passport_held_abroad": [
        "took my passport",
        "holding my passport",
        "passport confiscated",
        "kept my passport",
        "won't give passport",
        "wont give passport",
        "පාස්පෝට් එක ගත්තා",
        "ගමන් බලපත්‍රය",
        "பாஸ்போர்ட்",
        "கடவுச்சீட்டு",
    ],
    "abroad_distress": [
        "locked in",
        "locked inside",
        "beating me",
        "hitting me",
        "not paying",
        "unpaid wages",
        "no food",
        "help me",
        "trafficking",
        "stuck abroad",
        "සිරකර",
        "පහර",
        "වැටුප් නෑ",
        "உதவி",
        "சம்பளம் இல்லை",
    ],
}


def detect_emergency_signal(
    text: str,
    language: LanguageCode = "en",
) -> EmergencyCheckResult:
    """Detect urgent distress or trafficking signals before normal intake.

    Args:
        text: Incoming worker message text.
        language: Detected or preferred language code ('si', 'ta', 'en').

    Returns:
        EmergencyCheckResult indicating whether Help Mode must trigger immediately.
    """
    _ = language  # Reserved for language-specific weighting if needed later.
    normalized = text.strip().lower()
    if not normalized:
        return EmergencyCheckResult(is_emergency=False)

    matched: list[str] = []
    detected_type: Optional[str] = None

    for situation_type, phrases in _EMERGENCY_PATTERNS.items():
        for phrase in phrases:
            if phrase.lower() in normalized:
                matched.append(phrase)
                if detected_type is None:
                    detected_type = situation_type

    return EmergencyCheckResult(
        is_emergency=bool(matched),
        situation_type=detected_type,
        matched_signals=matched,
    )


_COUNTRY_ALIASES: dict[str, str] = {
    "united arab emirates": "uae",
    "u.a.e": "uae",
    "u a e": "uae",
    "dubai": "uae",
    "abu dhabi": "uae",
    "united states": "usa",
    "united states of america": "usa",
    "u.s.a": "usa",
    "us": "usa",
    "united kingdom": "uk",
    "great britain": "uk",
    "britain": "uk",
    "england": "uk",
    "saudi": "saudi arabia",
    "ksa": "saudi arabia",
    "korea": "south korea",
    "republic of korea": "south korea",
}


def find_contact(
    repository: SafeMigrateRepository,
    situation: str,
    location: Optional[str] = None,
) -> list[OfficialContact]:
    """Return verified official contacts for the worker's situation and location.

    Args:
        repository: Data repository containing verified official contacts.
        situation: Situation key (e.g., 'verify_agency', 'passport_held_abroad').
        location: Optional destination country (e.g., 'UAE', 'Saudi Arabia').

    Returns:
        Ordered list of matching OfficialContact records (SLBFE 1989 always included
        as fallback if no specific match is found).
    """
    contacts = repository.list_contacts()
    situation_key = situation.strip().lower()
    raw_country = location.strip().lower() if location else None
    country_key = _COUNTRY_ALIASES.get(raw_country, raw_country) if raw_country else None

    exact_matches: list[OfficialContact] = []
    general_matches: list[OfficialContact] = []

    for contact in contacts:
        situations = {s.lower() for s in contact.situations}
        if situation_key not in situations:
            continue

        if country_key and contact.country and contact.country.lower() == country_key:
            exact_matches.append(contact)
        elif contact.country is None:
            general_matches.append(contact)

    combined = exact_matches + general_matches
    if combined:
        return combined

    # Always fall back to SLBFE 1989 if available.
    return [c for c in contacts if c.phone == "1989"]
