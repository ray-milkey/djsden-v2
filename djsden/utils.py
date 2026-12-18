import re
from typing import TypeVar


def normalize_rabbit_name(rabbit_name: str) -> str:
    """Normalize a rabbit name into a clean, capitalized single-spaced string."""
    # Keep Unicode letters/digits and whitespace; strip everything else.
    cleaned = re.sub(r"[^\w\s]", "", rabbit_name, flags=re.UNICODE)
    # Collapse all whitespace (spaces, tabs, newlines) to a single space and trim ends.
    collapsed = re.sub(r"\s+", " ", cleaned).strip()
    return collapsed.title()

def normalize_whitespace(value: str | None) -> str:
    """Collapse runs of whitespace (spaces, tabs, newlines) and strip ends."""
    if not value:
        return ""
    return " ".join(value.split())

def parse_rabbit_names(raw_names: str) -> list[str]:
    """Split a form name string on commas, '&', or 'and', canonicalizing each entry."""
    if not raw_names:
        return []

    # Split on commas, ampersands, or standalone 'and' (case-insensitive).
    parts = re.split(r"\s*(?:,|&|\band\b)\s*", raw_names, flags=re.IGNORECASE)

    normalized: list[str] = []
    for part in parts:
        cleaned = normalize_rabbit_name(part)
        if cleaned:
            normalized.append(cleaned)
    return normalized

def normalize_email(email: str) -> str:
    """Normalize an email address by lowercasing and stripping dots from the local part."""
    if not isinstance(email, str):
        raise ValueError("Email must be a string")

    cleaned = email.strip().lower()
    if not cleaned:
        raise ValueError("Email cannot be empty")

    # Must contain a single '@' separating a non-empty local part and domain.
    parts = cleaned.split("@")
    if len(parts) != 2:
        raise ValueError(f"Invalid email format (expected single '@'): {email!r}")

    local_part, domain = parts
    if not local_part or not domain:
        raise ValueError(f"Invalid email format (missing local part or domain): {email!r}")

    # Require a dot in the domain so single-label hosts like 'mike@microsoft' fail.
    if "." not in domain or domain.startswith(".") or domain.endswith("."):
        raise ValueError(f"Invalid email domain: {email!r}")

    # Reject spaces or consecutive dots in the domain.
    if any(ch.isspace() for ch in cleaned) or ".." in domain:
        raise ValueError(f"Invalid characters in email: {email!r}")

    canonical_local = local_part.replace(".", "")
    if not canonical_local:
        raise ValueError(f"Invalid email local part (only dots): {email!r}")

    return f"{canonical_local}@{domain}"

def make_rabbit_key(canon_owner_name: str, canon_rabbit_name: str) -> str:
    """Build a canonical composite key for a rabbit record: '<owner> | <rabbit>'."""
    owner = canon_owner_name.strip().lower()
    rabbit = canon_rabbit_name.strip().lower()

    if not owner:
        raise ValueError("Canonical owner name cannot be empty")
    if not rabbit:
        raise ValueError("Canonical rabbit name cannot be empty")

    return f"{owner} | {rabbit}"

from datetime import date


def make_stay_id(
    canon_owner_id: str,
    canon_rabbit_names: list[str],
    start_date: date,
) -> str:
    """Build a canonical Stay ID: '<rabbit1, rabbit2> (<owner_id>) | <MM/DD/YYYY>'."""
    if not isinstance(start_date, date):
        raise TypeError(f"Expected datetime.date, got {type(start_date).__name__}")

    owner_id = canon_owner_id.strip()
    if not owner_id:
        raise ValueError("Canonical owner ID cannot be empty")

    cleaned_names = [name.strip() for name in canon_rabbit_names if name and name.strip()]
    if not cleaned_names:
        raise ValueError("At least one canonical rabbit name is required")

    names_csl = ", ".join(cleaned_names)
    date_str = start_date.strftime("%m/%d/%Y")
    return f"{names_csl} ({owner_id}) | {date_str}"

def make_guest_id(
    canon_owner_email: str,
    canon_rabbit_names: list[str],
    *,
    sort_names: bool = False,
) -> str:
    """Build a canonical Guest ID: '<rabbit1, rabbit2> | <canon_owner_email>'."""
    owner_email = canon_owner_email.strip()
    if not owner_email:
        raise ValueError("Canonical owner email cannot be empty")

    cleaned_names = [name.strip() for name in canon_rabbit_names if name and name.strip()]
    if not cleaned_names:
        raise ValueError("At least one canonical rabbit name is required")

    if sort_names:
        cleaned_names = sorted(cleaned_names, key=str.lower)

    names_csl = ", ".join(cleaned_names)
    return f"{names_csl} | {owner_email}"

T = TypeVar("T")


def resolve_ids(
    record_ids: list[str],
    by_id: dict[str, T],
    *,
    owner_desc: str,
    field_name: str,
    errors: list[str],
) -> list[T]:
    """
    Resolve Airtable record IDs into model instances, preserving order and
    deduplicating while recording any missing target IDs in `errors`.
    """
    resolved: list[T] = []
    seen_ids: set[str] = set()

    for rec_id in record_ids:
        if rec_id in seen_ids:
            continue
        seen_ids.add(rec_id)

        target = by_id.get(rec_id)
        if target is None:
            errors.append(
                f"{owner_desc}: unresolved {field_name} ID {rec_id!r}"
            )
            continue

        resolved.append(target)

    return resolved

def normalize_phone(raw: str | None) -> str:
    """Normalize a 10-digit (or leading-1 11-digit) phone number to '(555) 555-1212'.

    Returns an empty string when input is empty/None, or raises ValueError
    when digits cannot form a standard 10-digit NANP number.
    """
    if not raw:
        return ""

    digits = "".join(ch for ch in str(raw) if ch.isdigit())

    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]

    if len(digits) != 10:
        raise ValueError(f"Invalid phone number {raw!r}: expected 10 digits, got {len(digits)}")

    area = digits[:3]
    exchange = digits[3:6]
    subscriber = digits[6:]
    return f"({area}) {exchange}-{subscriber}"

def clean_text(val: object) -> str:
    if val is None:
        return ""
    text = str(val).strip()
    if not text or text.lower() in {"nan", "none"}:
        return ""
    return " ".join(text.split())

def split_bunny_names(*raw_name_sources: str) -> list[str]:
    """Split multi-bunny strings on commas, 'and', or '&' into individual names."""
    names: list[str] = []
    seen_lower: set[str] = set()

    for src in raw_name_sources:
        cleaned = clean_text(src)
        if not cleaned:
            continue
        # Normalize ' and ' / ' & ' (case-insensitive) to commas, then split
        parts = re.split(r"\s*,\s*|\s+(?:and|&)\s+", cleaned, flags=re.IGNORECASE)
        for part in parts:
            name = clean_text(part)
            if not name:
                continue
            key = name.lower()
            if key not in seen_lower:
                seen_lower.add(key)
                names.append(name)

    return names

