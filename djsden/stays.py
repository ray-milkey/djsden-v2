from dataclasses import dataclass, field
from datetime import date, datetime
from pyairtable import Api


STAY_FIELDS = {
    "stay_id": "Stay ID",
    "invoice": "Invoice",
    "guest": "Guest",
    "guest_name": "Name (from Guest)",
    "rabbits_from_guest": "Rabbits (from Guest)",
    "status": "Status",
    "cancelled": "Cancelled",
    "client_name": "Client Name",
    "extras": "Extras",
    "owner_email": "Owner Email",
    "start_date": "Start Date",
    "end_date": "End Date",
    "photo_permission": "May we use images of your bunny on our social media accounts?",
    "notes": "Notes",
    "agreed_terms": "By checking this box, I agree to the terms and conditions",
}


@dataclass
class Stay:
    airtable_id: str
    stay_id: str
    guest_ids: list[str] = field(default_factory=list)
    owner_email_ids: list[str] = field(default_factory=list)
    client_name: str = ""
    guest_name: str = ""
    status: str = ""
    cancelled: bool = False
    extras: list[str] = field(default_factory=list)
    start_date: date | None = None
    end_date: date | None = None
    photo_permission: str = ""
    notes: str = ""
    agreed_terms: str = ""
    invoice: str = ""
    # Populated during the link-resolution pass
    guests: list = field(default_factory=list)
    owners: list = field(default_factory=list)


def _clean_str(val: object) -> str:
    if val is None:
        return ""
    return " ".join(str(val).split())


def _parse_airtable_date(val: object) -> date | None:
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    if not val:
        return None
    s = str(val).strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unrecognized date format: {val!r}")


def stay_from_airtable(record: dict) -> tuple[Stay | None, str | None]:
    rec_id = record.get("id", "<missing-id>")
    fields = record.get("fields", {})

    # Guard against trailing blank rows in Airtable
    if not fields:
        return None, None

    stay_id = _clean_str(fields.get(STAY_FIELDS["stay_id"]))
    if not stay_id:
        return None, f"Record {rec_id} is missing 'Stay ID'"

    raw_guest = fields.get(STAY_FIELDS["guest"]) or []
    guest_ids = list(raw_guest) if isinstance(raw_guest, list) else []

    raw_owner = fields.get(STAY_FIELDS["owner_email"]) or []
    owner_email_ids = list(raw_owner) if isinstance(raw_owner, list) else []

    raw_extras = fields.get(STAY_FIELDS["extras"]) or []
    extras = (
        [_clean_str(x) for x in raw_extras if _clean_str(x)]
        if isinstance(raw_extras, list)
        else []
    )

    # Lookup fields in Airtable come back as lists when populated
    raw_guest_name = fields.get(STAY_FIELDS["guest_name"])
    if isinstance(raw_guest_name, list):
        guest_name = _clean_str(raw_guest_name[0]) if raw_guest_name else ""
    else:
        guest_name = _clean_str(raw_guest_name)

    try:
        start_dt = _parse_airtable_date(fields.get(STAY_FIELDS["start_date"]))
        end_dt = _parse_airtable_date(fields.get(STAY_FIELDS["end_date"]))
    except ValueError as exc:
        return None, f"Record {rec_id} (stay_id={stay_id!r}): {exc}"

    return (
        Stay(
            airtable_id=rec_id,
            stay_id=stay_id,
            guest_ids=guest_ids,
            owner_email_ids=owner_email_ids,
            client_name=_clean_str(fields.get(STAY_FIELDS["client_name"])),
            guest_name=guest_name,
            status=_clean_str(fields.get(STAY_FIELDS["status"])),
            cancelled=bool(fields.get(STAY_FIELDS["cancelled"], False)),
            extras=extras,
            start_date=start_dt,
            end_date=end_dt,
            photo_permission=_clean_str(fields.get(STAY_FIELDS["photo_permission"])),
            notes=str(fields.get(STAY_FIELDS["notes"]) or "").strip(),
            agreed_terms=_clean_str(fields.get(STAY_FIELDS["agreed_terms"])),
            invoice=str(fields.get(STAY_FIELDS["invoice"]) or "").strip(),
        ),
        None,
    )


def load_stays_from_airtable(
    api_token: str,
    base_id: str,
    table_name: str = "Stays",
) -> tuple[dict[str, Stay], dict[str, Stay], list[str]]:
    table = Api(api_token).table(base_id, table_name)
    records = table.all()

    stays_by_id_key: dict[str, Stay] = {}
    stays_by_airtable_id: dict[str, Stay] = {}
    errors: list[str] = []

    for rec in records:
        stay, err = stay_from_airtable(rec)
        if err:
            errors.append(err)
            continue
        if stay is None:
            continue

        if stay.stay_id in stays_by_id_key:
            errors.append(
                f"Duplicate Stay ID {stay.stay_id!r} on record {stay.airtable_id}"
            )
            continue

        stays_by_id_key[stay.stay_id] = stay
        stays_by_airtable_id[stay.airtable_id] = stay

    return stays_by_id_key, stays_by_airtable_id, errors
