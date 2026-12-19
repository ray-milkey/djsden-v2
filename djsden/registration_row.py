from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from djsden.clients import Client
from djsden.utils import clean_text, normalize_email, normalize_phone, split_bunny_names, make_rabbit_key


@dataclass(frozen=True)
class FieldSpec:
    attr: str
    csv_name: str
    airtable_col: str


RABBIT_FIELD_SPECS: tuple[FieldSpec, ...] = (
    FieldSpec("rabbit_id", "Rabbit ID", "Rabbit ID"),
    FieldSpec("name", "Bunny Name", "Name"),
    FieldSpec("timestamp", "Timestamp", "Timestamp"),
    FieldSpec(
        "rhdv2_vax_date",
        "Most Recent RHDV2 Vaccine Date",
        "Most Recent RHDV2 Vaccine Date",
    ),
    FieldSpec(
        "pellets",
        "What pellets do your bunnies eat?",
        "What pellets do your bunnies eat?",
    ),
    FieldSpec(
        "hay",
        "What kind of hay does your bunny eat? ",
        "What kind of hay does your bunny eat? ",
    ),
    FieldSpec(
        "greens",
        "What greens do your bunnies like?",
        "What greens do your bunnies like?",
    ),
    FieldSpec(
        "feed_pellets_time",
        "When do you usually feed pellets?",
        "When do you usually feed pellets?",
    ),
    FieldSpec(
        "feed_greens_time",
        "When do you usually feed greens?",
        "When do you usually feed greens?",
    ),
)

RABBIT_ATTR_TO_COL: dict[str, str] = {
    spec.attr: spec.airtable_col for spec in RABBIT_FIELD_SPECS
}
RABBIT_COL_TO_ATTR: dict[str, str] = {
    spec.airtable_col: spec.attr for spec in RABBIT_FIELD_SPECS
}


def _get_attr_or_key(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _clean_hay(raw_hay: Any) -> list[str]:
    if isinstance(raw_hay, (list, tuple, set)):
        items = [clean_text(str(x)) for x in raw_hay]
    else:
        text = clean_text(str(raw_hay or ""))
        items = [clean_text(part) for part in text.split(",")] if text else []
    return [item for item in items if item]


@dataclass
class RegistrationRow:
    row_number: int
    raw_fields: dict[str, str]
    canon_email: str
    raw_email: str
    owner_name: str
    address: str
    phone: str
    preferred_contact: str
    vet: str
    health_concerns: str
    other_notes: str
    greens: str
    pellets: str
    hay: list[str]
    rhdv2_vax_date: str
    feed_pellets_time: str
    feed_greens_time: str
    referral_source: str
    entry_date: str
    timestamp: str
    bunny_names: list[str] = field(default_factory=list)
    vax_dates_by_bunny: dict[str, str] = field(default_factory=dict)


def _build_bunny_vax_map(
    pens_and_vax: tuple[tuple[str, str], ...],
) -> dict[str, str]:
    vax_by_bunny: dict[str, str] = {}
    for pen_names_raw, vax_raw in pens_and_vax:
        vax_date = clean_text(vax_raw)
        if not vax_date:
            continue
        for name in split_bunny_names(pen_names_raw):
            key = clean_text(name).lower()
            if key and key not in vax_by_bunny:
                vax_by_bunny[key] = vax_date
    return vax_by_bunny

def _extract_date_stamp(timestamp_str: str) -> str:
    cleaned = clean_text(timestamp_str)
    if not cleaned:
        return datetime.now().strftime("%Y-%m-%d")
    for fmt in ("%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return cleaned.split()[0]


def load_registrations_csv(csv_path: str | Path) -> tuple[list[RegistrationRow], list[str]]:
    path = Path(csv_path)
    rows: list[RegistrationRow] = []
    errors: list[str] = []

    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            return [], [f"{path}: CSV has no header row"]

        for idx, raw_row in enumerate(reader, start=2):
            fields = {
                clean_text(k).replace("\n", " "): clean_text(v)
                for k, v in raw_row.items()
                if k is not None
            }
            if not any(fields.values()):
                continue

            raw_email = fields.get("Email address", "")
            try:
                canon_email = normalize_email(raw_email)
            except ValueError as exc:
                errors.append(f"Row {idx} ({raw_email!r}): {exc}")
                continue

            raw_phone = fields.get("Telephone", "")
            try:
                phone = normalize_phone(raw_phone)
            except ValueError as exc:
                phone = "(000) 000-0000"
                errors.append(
                    f"Row {idx} ({canon_email}): invalid phone {raw_phone!r} ({exc}); defaulted to {phone}"
                )

            pen1 = fields.get("Pen #1 - Bunny Name", "")
            pen2 = fields.get("Pen #2 - Bunny Name", "")
            pen3 = fields.get("Pen #3 - Bunny Name", "")
            vax1 = fields.get("Pen #1 Most Recent RHDV2 Vaccine Date", "")
            vax2 = fields.get("Pen #2 Most Recent RHDV2 Vaccine Date", "")
            vax3 = fields.get("Pen #3 Most Recent RHDV2 Vaccine Date", "")

            fallback_id = fields.get("Rabbit ID", "").split("|")[-1].strip()

            bunny_names = split_bunny_names(pen1, pen2, pen3)
            if not bunny_names and fallback_id:
                bunny_names = split_bunny_names(fallback_id)

            if not bunny_names:
                errors.append(f"Row {idx} ({canon_email}): no bunny names found")
                continue

            vax_dates_by_bunny = _build_bunny_vax_map(
                (
                    (pen1, vax1),
                    (pen2, vax2),
                    (pen3, vax3),
                )
            )

            timestamp = fields.get("Timestamp", "")
            rows.append(
                RegistrationRow(
                    row_number=idx,
                    raw_fields=fields,
                    canon_email=canon_email,
                    raw_email=raw_email,
                    owner_name=fields.get("Owner's Name", ""),
                    address=fields.get("Address", ""),
                    phone=phone,
                    preferred_contact=fields.get("Preferred Contact Method", ""),
                    vet=fields.get("Which veterinarian does your bunny go to?", ""),
                    health_concerns=fields.get(
                        "Any health concerns we should know about?", ""
                    ),
                    other_notes=fields.get(
                        "Any other notes about or requirements for your bunnies?", ""
                    ),
                    greens=clean_text(fields.get("What greens do your bunnies like?", "")),
                    pellets=clean_text(fields.get("What pellets do your bunnies eat?", "")),
                    hay=_clean_hay(fields.get("What kind of hay does your bunny eat?", "")),
                    rhdv2_vax_date=clean_text(
                        fields.get("Most Recent RHDV2 Vaccine Date", "")
                    ),
                    feed_pellets_time=clean_text(
                        fields.get("When do you usually feed pellets?", "")
                    ),
                    feed_greens_time=clean_text(
                        fields.get("When do you usually feed greens?", "")
                    ),
                    referral_source=fields.get("How did you find out about DJ's Den?", ""),
                    entry_date=_extract_date_stamp(timestamp),
                    timestamp=timestamp,
                    bunny_names=bunny_names,
                    vax_dates_by_bunny=vax_dates_by_bunny,
                )
            )

    return rows, errors


@dataclass
class RecordUpdate:
    entity_type: str
    key: str
    airtable_id: str | None
    changes: dict[str, tuple[Any, Any]]
    appended_logs: dict[str, str]


@dataclass
class ImportPlan:
    new_clients: list[Client] = field(default_factory=list)
    updated_clients: list[RecordUpdate] = field(default_factory=list)
    new_rabbits: list[dict[str, Any]] = field(default_factory=list)
    updated_rabbits: list[RecordUpdate] = field(default_factory=list)
    parse_errors: list[str] = field(default_factory=list)


def _stamp_note(date_stamp: str, text: str, existing_log: str) -> str | None:
    cleaned = clean_text(text)
    if not cleaned or cleaned.lower() in {"no", "n/a", "none"}:
        return None
    entry = f"[{date_stamp}] {cleaned}"
    if entry in (existing_log or ""):
        return None
    return entry


def build_registration_import_plan(
    reg_rows: list[RegistrationRow],
    clients_by_email: dict[str, Client],
    rabbits_by_key: dict[str, Any],
) -> ImportPlan:
    plan = ImportPlan()
    staged_clients: dict[str, Client] = dict(clients_by_email)
    staged_rabbit_keys: set[str] = set(rabbits_by_key.keys())
    staged_rabbits: dict[str, Any] = dict(rabbits_by_key)

    staged_clients: dict[str, Client] = dict(clients_by_email)
    staged_rabbits: dict[str, Any] = dict(rabbits_by_key)

    for row in reg_rows:
        stamp = row.entry_date

        # --- 1. Client ---
        if row.canon_email not in staged_clients:
            new_client = Client(
                canon_email=row.canon_email,
                raw_email=row.raw_email,
                name=row.owner_name,
                timestamp=row.timestamp,
                address=row.address,
                telephone=row.phone,
                preferred_contact=row.preferred_contact,
                vet=row.vet,
                health_concerns=_stamp_note(stamp, row.health_concerns, "") or "",
                bunny_notes=_stamp_note(stamp, row.other_notes, "") or "",
                referral_source=row.referral_source,
                rabbits_raw=", ".join(row.bunny_names),
            )
            plan.new_clients.append(new_client)
            staged_clients[row.canon_email] = new_client
        else:
            existing_client = staged_clients[row.canon_email]
            changes: dict[str, tuple[Any, Any]] = {}
            appended: dict[str, str] = {}

            if row.address:
                old_addr = clean_text(existing_client.address)
                if not old_addr:
                    existing_client.address = row.address
                    changes["address"] = ("", row.address)
                elif old_addr != row.address:
                    changes["address"] = (old_addr, row.address)

            if row.phone:
                old_phone = clean_text(existing_client.telephone)
                if not old_phone:
                    existing_client.telephone = row.phone
                    changes["telephone"] = ("", row.phone)
                elif old_phone != row.phone:
                    changes["telephone"] = (old_phone, row.phone)

            if row.vet and not clean_text(existing_client.vet):
                existing_client.vet = row.vet
                changes["vet"] = ("", row.vet)

            if row.preferred_contact and not clean_text(existing_client.preferred_contact):
                existing_client.preferred_contact = row.preferred_contact
                changes["preferred_contact"] = ("", row.preferred_contact)

            hc_entry = _stamp_note(stamp, row.health_concerns, existing_client.health_concerns)
            if hc_entry:
                existing_client.health_concerns = (
                    f"{existing_client.health_concerns}\n{hc_entry}".strip()
                )
                appended["health_concerns"] = hc_entry

            notes_entry = _stamp_note(stamp, row.other_notes, existing_client.bunny_notes)
            if notes_entry:
                existing_client.bunny_notes = (
                    f"{existing_client.bunny_notes}\n{notes_entry}".strip()
                )
                appended["bunny_notes"] = notes_entry

            if changes or appended:
                plan.updated_clients.append(
                    RecordUpdate(
                        entity_type="Client",
                        key=row.canon_email,
                        airtable_id=existing_client.airtable_id,
                        changes=changes,
                        appended_logs=appended,
                    )
                )

        # --- 2. Rabbits ---
        for bunny_name in row.bunny_names:
            r_key = make_rabbit_key(row.canon_email, bunny_name)
            vax_date = row.vax_dates_by_bunny.get(
                clean_text(bunny_name).lower(), ""
            )

            if r_key not in staged_rabbits:
                new_rabbit = {
                    "key": r_key,
                    "rabbit_id": r_key,
                    "name": bunny_name,
                    "owner_email": row.canon_email,
                    "timestamp": row.timestamp,
                    "rhdv2_vax_date": vax_date,
                    "pellets": row.pellets,
                    "hay": list(row.hay),
                    "greens": row.greens,
                    "feed_pellets_time": row.feed_pellets_time,
                    "feed_greens_time": row.feed_greens_time,
                }
                plan.new_rabbits.append(new_rabbit)
                staged_rabbits[r_key] = new_rabbit
            elif r_key in rabbits_by_key:
                existing_rabbit = rabbits_by_key[r_key]
                r_changes: dict[str, tuple[Any, Any]] = {}

                for attr, new_val in (
                        ("rhdv2_vax_date", vax_date or row.rhdv2_vax_date),
                        ("pellets", row.pellets),
                        ("greens", row.greens),
                        ("feed_pellets_time", row.feed_pellets_time),
                        ("feed_greens_time", row.feed_greens_time),
                ):
                    if not new_val:
                        continue
                    old_val = clean_text(str(_get_attr_or_key(existing_rabbit, attr, "") or ""))
                    if old_val != new_val:
                        if isinstance(existing_rabbit, dict):
                            existing_rabbit[attr] = new_val
                        else:
                            setattr(existing_rabbit, attr, new_val)
                        r_changes[attr] = (old_val, new_val)

                new_hay = _clean_hay(row.hay)
                if new_hay:
                    old_hay = _clean_hay(_get_attr_or_key(existing_rabbit, "hay", []))
                    if old_hay != new_hay:
                        if isinstance(existing_rabbit, dict):
                            existing_rabbit["hay"] = new_hay
                        else:
                            setattr(existing_rabbit, "hay", new_hay)
                        r_changes["hay"] = (old_hay, new_hay)

                if r_changes:
                    plan.updated_rabbits.append(
                        RecordUpdate(
                            entity_type="Rabbit",
                            key=r_key,
                            airtable_id=_get_attr_or_key(existing_rabbit, "airtable_id", None),
                            changes=r_changes,
                            appended_logs={},
                        )
                    )
            else:
                # Same-batch duplicate already queued in plan.new_rabbits:
                # fill in missing fields without creating a RecordUpdate (no airtable_id).
                staged_rabbit = staged_rabbits[r_key]
                if vax_date and not staged_rabbit.get("rhdv2_vax_date"):
                    staged_rabbit["rhdv2_vax_date"] = vax_date
                for key in ("pellets", "greens", "feed_pellets_time", "feed_greens_time"):
                    val = getattr(row, key, "")
                    if val and not staged_rabbit.get(key):
                        staged_rabbit[key] = val
                if row.hay and not staged_rabbit.get("hay"):
                    staged_rabbit["hay"] = list(row.hay)
    return plan


def rabbit_to_airtable_fields(
    rabbit_item: Any,
    owner_record_id: str | None = None,
    *,
    include_empty: bool = False,
) -> dict[str, Any]:
    """Map a planned rabbit dict or Rabbit record to exact Airtable 'Rabbits' columns."""
    fields: dict[str, Any] = {}

    for spec in RABBIT_FIELD_SPECS:
        val = _get_attr_or_key(rabbit_item, spec.attr, None)
        if spec.attr == "hay":
            val = _clean_hay(val)
        elif isinstance(val, str):
            val = clean_text(val)
        fields[spec.airtable_col] = val

    if owner_record_id:
        fields["Clients"] = [owner_record_id]

    if include_empty:
        return fields

    cleaned: dict[str, Any] = {}
    for col, val in fields.items():
        if val is None:
            continue
        if isinstance(val, str) and val.strip() == "":
            continue
        if isinstance(val, (list, tuple, set, dict)) and len(val) == 0:
            continue
        cleaned[col] = val
    return cleaned