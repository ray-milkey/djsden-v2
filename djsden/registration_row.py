import csv
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from djsden.utils import normalize_email, normalize_phone, split_bunny_names, clean_text
from djsden.clients import Client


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
    hay: str
    feed_pellets_time: str
    feed_greens_time: str
    referral_source: str
    entry_date: str
    bunny_names: list[str] = field(default_factory=list)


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

        for idx, raw_row in enumerate(reader, start=2):  # line 2 is first data row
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
                errors.append(f"Row {idx} ({canon_email}): {exc}")
                continue

            pen1 = fields.get("Pen #1 - Bunny Name", "")
            pen2 = fields.get("Pen #2 - Bunny Name", "")
            pen3 = fields.get("Pen #3 - Bunny Name", "")
            fallback_id = fields.get("Rabbit ID", "").split("|")[0].strip()

            bunny_names = split_bunny_names(pen1, pen2, pen3)
            if not bunny_names and fallback_id:
                bunny_names = split_bunny_names(fallback_id)

            if not bunny_names:
                errors.append(f"Row {idx} ({canon_email}): no bunny names found")
                continue

            pellet_when = fields.get("When do you usually feed pellets?", "")
            greens_when = fields.get("When do you usually feed greens?", "")
            feeding_parts = [
                f"pellets: {pellet_when}" if pellet_when else "",
                f"greens: {greens_when}" if greens_when else "",
            ]
            feeding_summary = "; ".join(p for p in feeding_parts if p)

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
                    greens=fields.get("What greens do your bunnies like?", ""),
                    pellets=fields.get("What pellets do your bunnies eat?", ""),
                    hay=fields.get("What kind of hay does your bunny eat?", ""),
                    feed_pellets_time=pellet_when,
                    feed_greens_time=greens_when,
                    referral_source=fields.get("How did you find out about DJ's Den?", ""),
                    entry_date=_extract_date_stamp(fields.get("Timestamp", "")),
                    bunny_names=bunny_names,
                )
            )

    return rows, errors

@dataclass
class RecordUpdate:
    entity_type: str       # "Client" or "Rabbit"
    key: str               # canonical email or rabbit key
    airtable_id: str | None
    changes: dict[str, tuple[str, str]]  # field -> (old_val, new_val)
    appended_logs: dict[str, str]        # field -> stamped entry added


@dataclass
class ImportPlan:
    new_clients: list[Client] = field(default_factory=list)
    updated_clients: list[RecordUpdate] = field(default_factory=list)
    new_rabbits: list[dict] = field(default_factory=list)  # swap to Rabbit(...) once your Rabbit dataclass fields match
    updated_rabbits: list[RecordUpdate] = field(default_factory=list)
    parse_errors: list[str] = field(default_factory=list)


def _stamp_note(date_stamp: str, text: str, existing_log: str) -> str | None:
    """Return a new date-stamped line if non-empty and not already present."""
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
    rabbits_by_key: dict[str, object],
) -> ImportPlan:
    plan = ImportPlan()
    staged_clients: dict[str, Client] = dict(clients_by_email)
    staged_rabbit_keys: set[str] = set(rabbits_by_key.keys())

    for row in reg_rows:
        stamp = row.entry_date

        # --- 1. Client: create if missing, otherwise collect field/log updates ---
        if row.canon_email not in staged_clients:
            new_client = Client(
                canon_email=row.canon_email,
                raw_email=row.raw_email,
                name=row.owner_name,
                timestamp=row.raw_fields.get("Timestamp", ""),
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
            changes: dict[str, tuple[str, str]] = {}
            appended: dict[str, str] = {}

            # Address & phone: fill if blank, or record diff if changed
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

        # --- 2. Rabbits: fan out multi-bunny names into individual records ---
        feeding_summary = "; ".join(
            part
            for part in (
                f"pellets: {row.feed_pellets_time}" if row.feed_pellets_time else "",
                f"greens: {row.feed_greens_time}" if row.feed_greens_time else "",
            )
            if part
        )

        for bunny_name in row.bunny_names:
            r_key = f"{row.canon_email} | {bunny_name.lower()}"
            if r_key not in staged_rabbit_keys:
                plan.new_rabbits.append(
                    {
                        "key": r_key,
                        "name": bunny_name,
                        "owner_email": row.canon_email,
                        "health_concerns": _stamp_note(stamp, row.health_concerns, "") or "",
                        "other_notes": _stamp_note(stamp, row.other_notes, "") or "",
                        "greens_preferences": _stamp_note(stamp, row.greens, "") or "",
                        "pellet_preferences": _stamp_note(stamp, row.pellets, "") or "",
                        "feeding_times": _stamp_note(stamp, feeding_summary, "") or "",
                    }
                )
                staged_rabbit_keys.add(r_key)
            else:
                existing_rabbit = rabbits_by_key[r_key]
                r_changes: dict[str, tuple[str, str]] = {}
                r_appended: dict[str, str] = {}

                log_sources = {
                    "health_concerns": row.health_concerns,
                    "other_notes": row.other_notes,
                    "greens_preferences": row.greens,
                    "pellet_preferences": row.pellets,
                    "feeding_times": feeding_summary,
                }
                for attr, raw_val in log_sources.items():
                    current_val = str(getattr(existing_rabbit, attr, "") or "")
                    stamped = _stamp_note(stamp, raw_val, current_val)
                    if stamped:
                        updated_text = f"{current_val}\n{stamped}".strip()
                        setattr(existing_rabbit, attr, updated_text)
                        r_appended[attr] = stamped

                if r_changes or r_appended:
                    plan.updated_rabbits.append(
                        RecordUpdate(
                            entity_type="Rabbit",
                            key=r_key,
                            airtable_id=getattr(existing_rabbit, "airtable_id", None),
                            changes=r_changes,
                            appended_logs=r_appended,
                        )
                    )

    return plan