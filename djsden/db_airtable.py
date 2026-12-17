from dataclasses import dataclass, field


@dataclass
class BasePersistence:
    """Common outcome tracking for persisting a batch of records."""

    dry_run: bool
    attempted: int = 0
    created: int = 0
    skipped_existing_id: int = 0
    errors: list[tuple[str, str]] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return bool(self.errors)


@dataclass
class ClientPersistence(BasePersistence):
    """Persistence outcome for new Client records."""

    created_ids: list[str] = field(default_factory=list)

@dataclass
class RabbitPersistence(BasePersistence):
    """Persistence outcome for new Rabbit records."""

    created_ids: list[str] = field(default_factory=list)

from djsden.clients import Client


def client_to_airtable_fields(
    client: Client,
    *,
    include_empty: bool = False,
) -> dict[str, object]:
    """Map a Client instance to Airtable 'Clients' field names."""
    fields: dict[str, object] = {
        "Email address": client.raw_email or client.canon_email,
        "Owner's Name": client.name,
        "Timestamp": client.timestamp,
        "Address": client.address,
        "Telephone": client.telephone,
        "Preferred Contact Method": client.preferred_contact,
        "Which veterinarian does your bunny go to?": client.vet,
        "Any health concerns we should know about?": client.health_concerns,
        "Any other notes about or requirements for your bunnies?": client.bunny_notes,
        "How did you find out about DJ's Den?": client.referral_source,
        "Notes": client.notes,
    }

    if include_empty:
        return fields

    return {
        col: val
        for col, val in fields.items()
        if val is not None and (not isinstance(val, str) or val.strip() != "")
    }


def persist_new_clients(
    new_clients: list[Client],
    api_token: str,
    base_id: str,
    table_name: str = "Clients",
    *,
    dry_run: bool = True,
    include_empty_fields: bool = False,
) -> ClientPersistence:
    """Create new Client records in Airtable, or dump payloads when dry_run=True.

    Populates client.airtable_id in-place on successful live writes so downstream
    steps (such as Rabbits) can link to the newly created Client record.
    """
    result = ClientPersistence(dry_run=dry_run, attempted=len(new_clients))

    if not new_clients:
        print("[clients] No new clients to persist.")
        return result

    table = Api(api_token).table(base_id, table_name) if not dry_run else None

    for idx, client in enumerate(new_clients, start=1):
        assert client.canon_email, f"Client at index {idx} missing canon_email"

        if client.airtable_id:
            result.skipped_existing_id += 1
            print(
                f"[clients] [{idx}/{len(new_clients)}] Skip {client.canon_email} "
                f"(already has airtable_id={client.airtable_id})"
            )
            continue

        payload = client_to_airtable_fields(client, include_empty=include_empty_fields)

        if dry_run:
            print(f"[DRY RUN] [{idx}/{len(new_clients)}] Would create Client: {client.canon_email}")
            for col, val in payload.items():
                print(f"    {col}: {val!r}")
            continue

        try:
            created_rec = table.create(payload)
            rec_id = created_rec.get("id")
            if not rec_id:
                raise RuntimeError(f"Airtable response missing 'id': {created_rec!r}")
            client.airtable_id = rec_id
            result.created += 1
            result.created_ids.append(rec_id)
            print(
                f"[clients] [{idx}/{len(new_clients)}] Created {client.canon_email} "
                f"-> {client.airtable_id}"
            )
        except Exception as exc:
            result.errors.append((client.canon_email, str(exc)))
            print(f"[clients] [{idx}/{len(new_clients)}] ERROR {client.canon_email}: {exc}")

    if dry_run:
        print(
            f"[DRY RUN] Clients: {result.attempted} staged "
            f"(0 created, {result.skipped_existing_id} skipped)."
        )
    else:
        print(
            f"[clients] Done: {result.created}/{result.attempted} created, "
            f"{result.skipped_existing_id} skipped, {len(result.errors)} error(s)."
        )

    return result

from pyairtable import Api
from djsden.rabbits import Rabbit


def _get_attr_or_key(item: Rabbit | dict[str, object], attr: str, default: object = None) -> object:
    if isinstance(item, dict):
        return item.get(attr, default)
    return getattr(item, attr, default)


def _set_attr_or_key(item: Rabbit | dict[str, object], attr: str, value: object) -> None:
    if isinstance(item, dict):
        item[attr] = value
    else:
        setattr(item, attr, value)


def _resolve_owner_record_id(
    rabbit_item: Rabbit | dict[str, object],
    clients_by_email: dict[str, Client] | None = None,
    clients_by_id: dict[str, Client] | None = None,
) -> str | None:
    owner_id = _get_attr_or_key(rabbit_item, "owner_airtable_id") or _get_attr_or_key(
        rabbit_item, "client_airtable_id"
    )
    if isinstance(owner_id, str) and owner_id.strip():
        return owner_id.strip()

    owner_email = _get_attr_or_key(rabbit_item, "owner_email")
    if isinstance(owner_email, str) and owner_email.strip() and clients_by_email:
        client = clients_by_email.get(owner_email.strip().lower())
        if client and client.airtable_id:
            return client.airtable_id

    # If owner_email holds a record ID directly
    if isinstance(owner_email, str) and owner_email.startswith("rec") and clients_by_id:
        if owner_email in clients_by_id:
            return owner_email

    return None


def rabbit_to_airtable_fields(
    rabbit_item: Rabbit | dict[str, object],
    owner_record_id: str | None,
    *,
    include_empty: bool = False,
) -> dict[str, object]:
    """Map a Rabbit record/dict to the form-owned Airtable 'Rabbits' columns."""
    fields: dict[str, object] = {
        "Rabbit ID": _get_attr_or_key(rabbit_item, "rabbit_id", ""),
        "Name": _get_attr_or_key(rabbit_item, "name", ""),
        "Timestamp": _get_attr_or_key(rabbit_item, "timestamp", ""),
        "Owner Name": _get_attr_or_key(rabbit_item, "owner_name", ""),
        "Most Recent RHDV2 Vaccine Date": _get_attr_or_key(rabbit_item, "rhdv2_vax_date", ""),
        "What pellets do your bunnies eat?": _get_attr_or_key(rabbit_item, "pellets", ""),
        "What kind of hay does your bunny eat? ": _get_attr_or_key(rabbit_item, "hay", []),
        "What greens do your bunnies like?": _get_attr_or_key(rabbit_item, "greens", ""),
        "When do you usually feed pellets?": _get_attr_or_key(rabbit_item, "feed_pellets_time", ""),
        "When do you usually feed greens?": _get_attr_or_key(rabbit_item, "feed_greens_time", ""),
        "Clients": [owner_record_id] if owner_record_id else [],
    }

    if include_empty:
        return fields

    cleaned: dict[str, object] = {}
    for col, val in fields.items():
        if val is None:
            continue
        if isinstance(val, str) and val.strip() == "":
            continue
        if isinstance(val, list) and len(val) == 0:
            continue
        cleaned[col] = val
    return cleaned

def persist_new_rabbits(
    new_rabbits: list[Rabbit | dict[str, object]],
    api_token: str,
    base_id: str,
    table_name: str = "Rabbits",
    *,
    clients_by_email: dict[str, Client] | None = None,
    clients_by_id: dict[str, Client] | None = None,
    dry_run: bool = True,
    include_empty_fields: bool = False,
) -> RabbitPersistence:
    """Create new Rabbit records in Airtable, or dump payloads when dry_run=True.

    Populates airtable_id on each rabbit item on live writes so downstream
    steps (like Guest / Stay linking) can reference it immediately.
    """
    result = RabbitPersistence(dry_run=dry_run, attempted=len(new_rabbits))

    if not new_rabbits:
        print("[rabbits] No new rabbits to persist.")
        return result

    table = Api(api_token).table(base_id, table_name) if not dry_run else None

    for idx, rabbit in enumerate(new_rabbits, start=1):
        label = str(
            _get_attr_or_key(rabbit, "key")
            or _get_attr_or_key(rabbit, "name")
            or f"rabbit#{idx}"
        )
        name = str(_get_attr_or_key(rabbit, "name") or "").strip()
        assert name, f"Rabbit at index {idx} ({label}) missing name"

        existing_id = _get_attr_or_key(rabbit, "airtable_id")
        if isinstance(existing_id, str) and existing_id.strip():
            result.skipped_existing_id += 1
            print(
                f"[rabbits] [{idx}/{len(new_rabbits)}] Skip {label} "
                f"(already has airtable_id={existing_id})"
            )
            continue

        owner_id = _resolve_owner_record_id(
            rabbit,
            clients_by_email=clients_by_email,
            clients_by_id=clients_by_id,
        )

        if not dry_run and not owner_id:
            err_msg = f"Missing resolved owner Airtable record ID for {label}"
            result.errors.append((label, err_msg))
            print(f"[rabbits] [{idx}/{len(new_rabbits)}] ERROR {label}: {err_msg}")
            continue

        payload = rabbit_to_airtable_fields(
            rabbit,
            owner_id,
            include_empty=include_empty_fields,
        )

        if dry_run:
            owner_hint = owner_id or f"<pending owner for {_get_attr_or_key(rabbit, 'owner_email', '')}>"
            print(
                f"[DRY RUN] [{idx}/{len(new_rabbits)}] Would create Rabbit: {label} "
                f"(owner={owner_hint})"
            )
            for col, val in payload.items():
                print(f"    {col}: {val!r}")
            continue

        try:
            created_rec = table.create(payload)
            rec_id = created_rec.get("id")
            if not rec_id:
                raise RuntimeError(f"Airtable response missing 'id': {created_rec!r}")
            _set_attr_or_key(rabbit, "airtable_id", rec_id)
            if owner_id:
                _set_attr_or_key(rabbit, "owner_airtable_id", owner_id)
            result.created += 1
            result.created_ids.append(rec_id)
            print(
                f"[rabbits] [{idx}/{len(new_rabbits)}] Created {label} -> {rec_id}"
            )
        except Exception as exc:
            result.errors.append((label, str(exc)))
            print(f"[rabbits] [{idx}/{len(new_rabbits)}] ERROR {label}: {exc}")

    if dry_run:
        print(
            f"[DRY RUN] Rabbits: {result.attempted} staged "
            f"(0 created, {result.skipped_existing_id} skipped)."
        )
    else:
        print(
            f"[rabbits] Done: {result.created}/{result.attempted} created, "
            f"{result.skipped_existing_id} skipped, {len(result.errors)} error(s)."
        )

    return result