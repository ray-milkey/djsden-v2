from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol

from pyairtable import Api

from djsden.utils import (
    clean_text,
    make_guest_id,
    make_rabbit_key,
    make_stay_id,
    normalize_email,
    parse_rabbit_names,
)

BATCH_SIZE = 10
SOCIAL_MEDIA_FIELD = "May we use images of your bunny on our social media accounts?"


class AirtableTableClient(Protocol):
    def batch_create(self, records: list[dict[str, Any]]) -> list[dict[str, Any]]: ...
    def batch_update(self, records: list[dict[str, Any]]) -> list[dict[str, Any]]: ...


@dataclass
class ContractRow:
    row_number: int
    raw_fields: dict[str, str]
    canon_email: str
    client_name: str
    bunny_names: list[str]
    start_date: date
    end_date: date
    extras: list[str]
    social_media_ok: str
    timestamp: str


@dataclass
class StayGuestPlan:
    new_guests: list[dict[str, Any]] = field(default_factory=list)
    updated_guests: list[dict[str, Any]] = field(default_factory=list)
    new_stays: list[dict[str, Any]] = field(default_factory=list)
    updated_stays: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _chunked(items: list[Any], size: int = BATCH_SIZE) -> list[list[Any]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def _parse_date(raw: str) -> date | None:
    s = clean_text(raw)
    if not s:
        return None
    date_part = s.split(" ")[0]
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(date_part, fmt).date()
        except ValueError:
            continue
    return None


def _split_extras(raw: str) -> list[str]:
    """Split multi-select Extras without breaking '($10/night)' or '($20)' labels."""
    s = clean_text(raw)
    if not s:
        return []
    parts = re.split(r",\s*(?=[A-Z])", s)
    return [clean_text(p) for p in parts if clean_text(p)]


def _rec_id(rec: Any) -> str | None:
    if isinstance(rec, str):
        return rec
    if isinstance(rec, dict):
        return rec.get("record_id") or rec.get("airtable_id") or rec.get("id")
    return (
        getattr(rec, "record_id", None)
        or getattr(rec, "airtable_id", None)
        or getattr(rec, "id", None)
    )


def _rec_key(raw_key: str, rec: Any, attr: str, field_name: str) -> str:
    val = getattr(rec, attr, None)
    if not val and isinstance(rec, dict):
        val = rec.get(attr) or (rec.get("fields") or {}).get(field_name)
    return (val or raw_key).strip().lower()


def _rec_fields(rec: Any) -> dict[str, Any]:
    if isinstance(rec, dict):
        return rec.get("fields", rec)
    if getattr(rec, "stay_id", None) is not None:
        fields: dict[str, Any] = {
            "Stay ID": rec.stay_id,
            "Start Date": rec.start_date.isoformat() if getattr(rec, "start_date", None) else None,
            "End Date": rec.end_date.isoformat() if getattr(rec, "end_date", None) else None,
            "Extras": list(getattr(rec, "extras", None) or []),
            "Cancelled": bool(getattr(rec, "cancelled", False)),
        }
        if getattr(rec, "owner_email_ids", None):
            fields["Owner Email"] = list(rec.owner_email_ids)
        if getattr(rec, "photo_permission", None):
            fields[SOCIAL_MEDIA_FIELD] = rec.photo_permission
        return fields
    return getattr(rec, "fields", {}) or {}


def load_contracts_csv(csv_path: str) -> tuple[list[ContractRow], list[str]]:
    rows: list[ContractRow] = []
    errors: list[str] = []

    with open(csv_path, mode="r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for idx, raw_row in enumerate(reader, start=2):
            fields = {
                clean_text(k): clean_text(v)
                for k, v in raw_row.items()
                if k and not clean_text(k).startswith("Unnamed:")
            }

            raw_email = fields.get("Client Email Address", "")
            try:
                canon_email = normalize_email(raw_email)
            except ValueError as exc:
                errors.append(f"Row {idx}: {exc}")
                continue

            bunny_names = parse_rabbit_names(fields.get("Bunny Name(s)", ""))
            if not bunny_names:
                errors.append(f"Row {idx} ({canon_email}): no Bunny Name(s) found")
                continue

            start_date = _parse_date(fields.get("Drop Off", ""))
            end_date = _parse_date(fields.get("Pick Up", ""))
            if not start_date or not end_date:
                errors.append(f"Row {idx} ({canon_email}): missing or invalid Drop Off / Pick Up date")
                continue

            rows.append(
                ContractRow(
                    row_number=idx,
                    raw_fields=fields,
                    canon_email=canon_email,
                    client_name=fields.get("Client Name(s)", ""),
                    bunny_names=bunny_names,
                    start_date=start_date,
                    end_date=end_date,
                    extras=_split_extras(fields.get("Extras", "")),
                    social_media_ok=fields.get(SOCIAL_MEDIA_FIELD, ""),
                    timestamp=fields.get("Timestamp", ""),
                )
            )

    return rows, errors


def build_stays_guests_import_plan(
    contracts: list[ContractRow],
    clients_by_email: dict[str, Any],
    rabbits_by_key: dict[str, Any],
    existing_guests_by_id: dict[str, Any],
    existing_stays_by_id: dict[str, Any],
) -> StayGuestPlan:
    plan = StayGuestPlan()
    staged_guests: dict[str, dict[str, Any]] = {
        _rec_key(k, v, "guest_id", "Guest ID"): {
            "airtable_id": _rec_id(v),
            "fields": dict(_rec_fields(v)),
        }
        for k, v in existing_guests_by_id.items()
    }
    staged_stays: dict[str, dict[str, Any]] = {
        _rec_key(k, v, "stay_id", "Stay ID"): {
            "airtable_id": _rec_id(v),
            "fields": dict(_rec_fields(v)),
        }
        for k, v in existing_stays_by_id.items()
    }

    for row in contracts:
        canon_bunnies = [name.lower() for name in row.bunny_names]
        guest_id = make_guest_id(row.canon_email, canon_bunnies, sort_names=True)
        guest_key = guest_id.lower()

        stay_id = make_stay_id(row.canon_email, sorted(canon_bunnies), row.start_date)
        stay_key = stay_id.lower()

        rabbit_ids: list[str] = []
        missing_rabbits: list[str] = []
        for name in row.bunny_names:
            r_key = make_rabbit_key(row.canon_email, name)
            r_rec = rabbits_by_key.get(r_key)
            r_id = _rec_id(r_rec) if r_rec else None
            if r_id:
                rabbit_ids.append(r_id)
            else:
                missing_rabbits.append(r_key)
        if missing_rabbits:
            plan.warnings.append(
                f"Row {row.row_number} ({stay_id}): missing Rabbit IDs for {missing_rabbits}"
            )

        client_rec = clients_by_email.get(row.canon_email)
        client_id = _rec_id(client_rec) if client_rec else None
        if not client_id:
            plan.warnings.append(
                f"Row {row.row_number} ({stay_id}): missing Client ID for {row.canon_email}"
            )

        # --- 1. Guests ---
        guest_label = f"{', '.join(row.bunny_names)} ({row.client_name})".strip()
        guest_fields: dict[str, Any] = {
            "Name": guest_label,
            "Guest ID": guest_id,
        }
        if rabbit_ids:
            guest_fields["Rabbits"] = sorted(set(rabbit_ids))

        if guest_key not in staged_guests:
            guest_entry = {
                "_key": guest_key,
                "airtable_id": None,
                "fields": guest_fields,
            }
            plan.new_guests.append(guest_entry)
            staged_guests[guest_key] = guest_entry
        else:
            existing_guest = staged_guests[guest_key]
            prev_rabbits = set(existing_guest["fields"].get("Rabbits") or [])
            merged_rabbits = sorted(prev_rabbits | set(rabbit_ids))
            diff: dict[str, Any] = {}
            if merged_rabbits and merged_rabbits != sorted(prev_rabbits):
                diff["Rabbits"] = merged_rabbits
            if existing_guest["airtable_id"] and diff:
                existing_guest["fields"].update(diff)
                plan.updated_guests.append(
                    {"id": existing_guest["airtable_id"], "fields": diff}
                )

        # --- 2. Stays (writable fields only; skip Invoice/Status/lookup columns) ---
        stay_fields: dict[str, Any] = {
            "Stay ID": stay_id,
            "Start Date": row.start_date.isoformat(),
            "End Date": row.end_date.isoformat(),
        }
        if client_id:
            stay_fields["Owner Email"] = [client_id]
        if row.extras:
            stay_fields["Extras"] = row.extras
        if row.social_media_ok:
            stay_fields[SOCIAL_MEDIA_FIELD] = row.social_media_ok

        if stay_key not in staged_stays:
            stay_entry = {
                "_key": stay_key,
                "_guest_key": guest_key,
                "airtable_id": None,
                "fields": {"Cancelled": False, **stay_fields},
            }
            plan.new_stays.append(stay_entry)
            staged_stays[stay_key] = stay_entry
        else:
            existing_stay = staged_stays[stay_key]
            if existing_stay["airtable_id"]:
                diff = {
                    k: v
                    for k, v in stay_fields.items()
                    if existing_stay["fields"].get(k) != v
                }
                if diff:
                    existing_stay["fields"].update(diff)
                    plan.updated_stays.append(
                        {"id": existing_stay["airtable_id"], "fields": diff}
                    )

    return plan


def apply_stays_guests_import_plan(
    plan: StayGuestPlan,
    guests_table: AirtableTableClient,
    stays_table: AirtableTableClient,
    *,
    dry_run: bool = False,
) -> dict[str, int]:
    guest_id_by_key: dict[str, str] = {}
    counts = {
        "guests_created": 0,
        "guests_updated": 0,
        "stays_created": 0,
        "stays_updated": 0,
    }

    if plan.new_guests:
        if dry_run:
            for i, g in enumerate(plan.new_guests):
                guest_id_by_key[g["_key"]] = f"dry_guest_{i}"
        else:
            offset = 0
            for chunk in _chunked([g["fields"] for g in plan.new_guests]):
                created = guests_table.batch_create(chunk)
                for g, rec in zip(plan.new_guests[offset : offset + len(created)], created):
                    rec_id = rec["id"]
                    g["airtable_id"] = rec_id
                    guest_id_by_key[g["_key"]] = rec_id
                offset += len(created)
        counts["guests_created"] = len(plan.new_guests)

    if plan.updated_guests:
        if not dry_run:
            for chunk in _chunked(plan.updated_guests):
                guests_table.batch_update(chunk)
        counts["guests_updated"] = len(plan.updated_guests)

    stay_payloads: list[dict[str, Any]] = []
    for s in plan.new_stays:
        fields = dict(s["fields"])
        guest_rec_id = guest_id_by_key.get(s["_guest_key"])
        if guest_rec_id:
            fields["Guest"] = [guest_rec_id]
        stay_payloads.append(fields)

    if stay_payloads:
        if not dry_run:
            offset = 0
            for chunk in _chunked(stay_payloads):
                created_stays = stays_table.batch_create(chunk)
                for s, rec in zip(plan.new_stays[offset : offset + len(created_stays)], created_stays):
                    s["airtable_id"] = rec["id"]
                offset += len(created_stays)
        counts["stays_created"] = len(stay_payloads)

    if plan.updated_stays:
        if not dry_run:
            for chunk in _chunked(plan.updated_stays):
                stays_table.batch_update(chunk)
        counts["stays_updated"] = len(plan.updated_stays)

    return counts


def persist_stays_and_guests(
    plan: StayGuestPlan,
    api_token: str,
    base_id: str,
    *,
    guests_table_name: str = "Guests",
    stays_table_name: str = "Stays",
    dry_run: bool = False,
) -> dict[str, int]:
    api = Api(api_token)
    guests_table = api.table(base_id, guests_table_name)
    stays_table = api.table(base_id, stays_table_name)
    return apply_stays_guests_import_plan(plan, guests_table, stays_table, dry_run=dry_run)