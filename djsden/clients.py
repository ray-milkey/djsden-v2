from dataclasses import dataclass, field
from pyairtable import Api
from djsden.utils import normalize_email


@dataclass
class Client:
    canon_email: str
    raw_email: str
    name: str = ""
    timestamp: str = ""
    notes: str = ""
    address: str = ""
    telephone: str = ""
    preferred_contact: str = ""
    vet: str = ""
    health_concerns: str = ""
    bunny_notes: str = ""
    referral_source: str = ""
    rabbits_raw: str = ""
    stay_record_ids: list[str] = field(default_factory=list)
    airtable_id: str | None = None

    @classmethod
    def from_airtable(cls, record: dict) -> "Client":
        fields = record.get("fields", {})
        raw_email = str(fields.get("Email address", "")).strip()
        canon_email = normalize_email(raw_email)

        stays = fields.get("Stays", [])
        stay_ids = stays if isinstance(stays, list) else []

        return cls(
            canon_email=canon_email,
            raw_email=raw_email,
            name=str(fields.get("Owner's Name", "")).strip(),
            timestamp=str(fields.get("Timestamp", "")).strip(),
            notes=str(fields.get("Notes", "")).strip(),
            address=str(fields.get("Address", "")).strip(),
            telephone=str(fields.get("Telephone", "")).strip(),
            preferred_contact=str(fields.get("Preferred Contact Method", "")).strip(),
            vet=str(fields.get("Which veterinarian does your bunny go to?", "")).strip(),
            health_concerns=str(
                fields.get("Any health concerns we should know about?", "")
            ).strip(),
            bunny_notes=str(
                fields.get("Any other notes about or requirements for your bunnies?", "")
            ).strip(),
            referral_source=str(
                fields.get("How did you find out about DJ's Den?", "")
            ).strip(),
            rabbits_raw=str(fields.get("Rabbits", "")).strip(),
            stay_record_ids=stay_ids,
            airtable_id=record.get("id"),
        )


def load_clients_from_airtable(
    api_token: str,
    base_id: str,
    table_name: str = "Clients",
) -> tuple[dict[str, Client], list[tuple[str, str, str]]]:
    """Read Clients from Airtable into a dict keyed by canonical email.

    Returns (clients_by_email, errors), where errors contains
    (record_id, raw_email, reason) for any rows that failed normalization.
    """
    api = Api(api_token)
    table = api.table(base_id, table_name)
    records = table.all()

    clients: dict[str, Client] = {}
    errors: list[tuple[str, str, str]] = []

    for rec in records:
        rec_id = rec.get("id", "<unknown>")
        raw_email = str(rec.get("fields", {}).get("Email address", "")).strip()
        try:
            client = Client.from_airtable(rec)
        except ValueError as exc:
            errors.append((rec_id, raw_email, str(exc)))
            continue

        if client.canon_email in clients:
            errors.append(
                (
                    rec_id,
                    raw_email,
                    f"Duplicate canonical email {client.canon_email!r} "
                    f"(already seen in {clients[client.canon_email].airtable_id})",
                )
            )
            continue

        clients[client.canon_email] = client

    return clients, errors
