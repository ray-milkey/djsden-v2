from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from pyairtable import Api

from djsden.utils import normalize_email, normalize_whitespace, make_rabbit_key


def parse_airtable_date(value: Any) -> date | None:
    """Parse Airtable date field ('YYYY-MM-DD' or ISO timestamp) into a date object."""
    if not value:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _as_str(value: Any) -> str:
    return normalize_whitespace(str(value)) if value is not None else ""


def _as_str_tuple(value: Any) -> tuple[str, ...]:
    if not value:
        return ()
    if isinstance(value, (list, tuple)):
        return tuple(str(item).strip() for item in value if str(item).strip())
    text = str(value).strip()
    return (text,) if text else ()


def _as_attachment_urls(value: Any) -> tuple[str, ...]:
    if not value or not isinstance(value, (list, tuple)):
        return ()
    urls: list[str] = []
    for item in value:
        if isinstance(item, dict) and item.get("url"):
            urls.append(str(item["url"]))
    return tuple(urls)


@dataclass
class Rabbit:
    record_id: str
    rabbit_id: str
    rabbit_name: str
    owner_name: str = ""
    owner_email: str = ""
    notes: str = ""
    timestamp: str = ""
    rhdv2_vaccine_date: date | None = None
    pellets: str = ""
    hay: tuple[str, ...] = ()
    greens: str = ""
    pellets_schedule: str = ""
    greens_schedule: str = ""
    photo_urls: tuple[str, ...] = ()
    vaccine_certificate_urls: tuple[str, ...] = ()
    clients_raw: tuple[str, ...] = ()
    guests_raw: tuple[str, ...] = ()
    # Populated in Pass 2 after Clients/Guests are linked:
    client_keys: list[str] = field(default_factory=list)

    @property
    def lookup_key(self) -> str:
        if self.owner_email and self.rabbit_name:
            return make_rabbit_key(self.owner_email, self.rabbit_name)
        if "|" in self.rabbit_id:
            left, right = self.rabbit_id.split("|", 1)
            return make_rabbit_key(left, right)
        return normalize_whitespace(self.rabbit_id).lower()


def parse_rabbit_record(record: dict[str, Any]) -> Rabbit:
    record_id = record.get("id", "")
    fields = record.get("fields", {})

    rabbit_id = _as_str(fields.get("Rabbit ID"))
    rabbit_name = _as_str(fields.get("Rabbit Name"))

    owner_email = ""
    if "|" in rabbit_id:
        owner_email = normalize_email(rabbit_id.split("|", 1)[0])

    return Rabbit(
        record_id=record_id,
        rabbit_id=rabbit_id,
        rabbit_name=rabbit_name,
        owner_name=_as_str(fields.get("Owner's Name")),
        owner_email=owner_email,
        notes=str(fields.get("Notes") or "").strip(),
        timestamp=_as_str(fields.get("Timestamp")),
        rhdv2_vaccine_date=parse_airtable_date(
            fields.get("Most Recent RHDV2 Vaccine Date")
        ),
        pellets=_as_str(fields.get("What pellets do your bunnies eat?")),
        hay=_as_str_tuple(fields.get("What kind of hay does your bunny eat? ")),
        greens=_as_str(fields.get("What greens do your bunnies like?")),
        pellets_schedule=_as_str(fields.get("When do you usually feed pellets?")),
        greens_schedule=_as_str(fields.get("When do you usually feed greens?")),
        photo_urls=_as_attachment_urls(fields.get("Photo")),
        vaccine_certificate_urls=_as_attachment_urls(
            fields.get("Vaccine Certificates")
        ),
        clients_raw=_as_str_tuple(fields.get("Clients")),
        guests_raw=_as_str_tuple(fields.get("Guests")),
    )


def load_rabbits_from_airtable(
    api_token: str,
    base_id: str,
    table_name: str = "Rabbits",
) -> tuple[dict[str, Rabbit], dict[str, Rabbit], list[str]]:
    """
    Load all records from Airtable's Rabbits table.

    Returns:
        rabbits_by_key: dict mapping deterministic lookup_key -> Rabbit
        rabbits_by_id: dict mapping Airtable record_id ('rec...') -> Rabbit
        errors: list of human-readable warning/error messages
    """
    api = Api(api_token)
    table = api.table(base_id, table_name)

    rabbits_by_key: dict[str, Rabbit] = {}
    rabbits_by_id: dict[str, Rabbit] = {}
    errors: list[str] = []

    for record in table.all():
        rec_id = record.get("id", "<missing-id>")
        try:
            rabbit = parse_rabbit_record(record)
        except Exception as exc:
            errors.append(f"Rabbit {rec_id}: failed to parse record ({exc})")
            continue

        if not rabbit.rabbit_name:
            errors.append(f"Rabbit {rec_id}: missing 'Rabbit Name'")
            continue

        key = rabbit.lookup_key
        if not key:
            errors.append(
                f"Rabbit {rec_id} ({rabbit.rabbit_name}): could not derive lookup key"
            )
            continue

        if key in rabbits_by_key:
            existing = rabbits_by_key[key]
            errors.append(
                f"Duplicate rabbit key '{key}': {rec_id} conflicts with {existing.record_id}"
            )
            continue

        rabbits_by_key[key] = rabbit
        rabbits_by_id[rec_id] = rabbit

    return rabbits_by_key, rabbits_by_id, errors
