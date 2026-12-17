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

from pyairtable import Api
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