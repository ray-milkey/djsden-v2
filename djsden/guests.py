from dataclasses import dataclass, field
from pyairtable import Api


GUEST_FIELDS = {
    "name": "Name",
    "guest_id": "Guest ID",
    "notes": "Notes",
    "rabbits": "Rabbits",
    "stays": "Stays",
}


@dataclass
class Guest:
    airtable_id: str
    guest_id: str
    name: str
    notes: str = ""
    rabbit_ids: list[str] = field(default_factory=list)
    stay_ids: list[str] = field(default_factory=list)
    # Populated during the link-resolution pass
    rabbits: list = field(default_factory=list)
    stays: list = field(default_factory=list)


def _clean_str(val: object) -> str:
    if val is None:
        return ""
    return " ".join(str(val).split())


def guest_from_airtable(record: dict) -> tuple[Guest | None, str | None]:
    rec_id = record.get("id", "<missing-id>")
    fields = record.get("fields", {})

    # Guard against trailing blank rows in Airtable
    if not fields:
        return None, None

    raw_guest_id = _clean_str(fields.get(GUEST_FIELDS["guest_id"]))
    name = _clean_str(fields.get(GUEST_FIELDS["name"]))

    if not raw_guest_id:
        return None, f"Record {rec_id} (name={name!r}) is missing 'Guest ID'"

    if not name:
        return None, f"Record {rec_id} (guest_id={raw_guest_id!r}) is missing 'Name'"

    notes = str(fields.get(GUEST_FIELDS["notes"]) or "").strip()

    raw_rabbits = fields.get(GUEST_FIELDS["rabbits"]) or []
    rabbit_ids = list(raw_rabbits) if isinstance(raw_rabbits, list) else []

    raw_stays = fields.get(GUEST_FIELDS["stays"]) or []
    stay_ids = list(raw_stays) if isinstance(raw_stays, list) else []

    return (
        Guest(
            airtable_id=rec_id,
            guest_id=raw_guest_id,
            name=name,
            notes=notes,
            rabbit_ids=rabbit_ids,
            stay_ids=stay_ids,
        ),
        None,
    )


def load_guests_from_airtable(
    api_token: str,
    base_id: str,
    table_name: str = "Guests",
) -> tuple[dict[str, Guest], dict[str, Guest], list[str]]:
    table = Api(api_token).table(base_id, table_name)
    records = table.all()

    guests_by_key: dict[str, Guest] = {}
    guests_by_id: dict[str, Guest] = {}
    errors: list[str] = []

    for rec in records:
        guest, err = guest_from_airtable(rec)
        if err:
            errors.append(err)
            continue
        if guest is None:
            # Blank row skipped
            continue

        if guest.guest_id in guests_by_key:
            errors.append(
                f"Duplicate Guest ID {guest.guest_id!r} on record {guest.airtable_id}"
            )
            continue

        guests_by_key[guest.guest_id] = guest
        guests_by_id[guest.airtable_id] = guest

    return guests_by_key, guests_by_id, errors