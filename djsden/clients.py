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
    rabbit_ids: list[str] = field(default_factory=list)
    stay_record_ids: list[str] = field(default_factory=list)
    airtable_id: str | None = None
    # Populated during link resolution
    rabbits: list = field(default_factory=list)
    stays: list = field(default_factory=list)

    @classmethod
    def from_airtable(cls, record: dict) -> "Client":
        fields = record.get("fields", {})
        raw_email = str(fields.get("Email address", "")).strip()
        canon_email = normalize_email(raw_email)

        rabbits = fields.get("Rabbits", [])
        rabbit_ids = rabbits if isinstance(rabbits, list) else []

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
            rabbit_ids=rabbit_ids,
            stay_record_ids=stay_ids,
            airtable_id=record.get("id"),
        )


def load_clients_from_airtable(
    api_token: str,
    base_id: str,
    table_name: str = "Clients",
) -> tuple[dict[str, Client], dict[str, Client], list[tuple[str, str, str]]]:
    """Read Clients from Airtable into dicts keyed by canonical email and Airtable record ID.

    Returns (clients_by_email, clients_by_id, errors), where errors contains
    (record_id, raw_email, reason) for any rows that failed normalization.
    """
    api = Api(api_token)
    table = api.table(base_id, table_name)
    records = table.all()

    clients_by_email: dict[str, Client] = {}
    clients_by_id: dict[str, Client] = {}
    errors: list[tuple[str, str, str]] = []

    for rec in records:
        rec_id = rec.get("id", "<unknown>")
        raw_email = str(rec.get("fields", {}).get("Email address", "")).strip()
        try:
            client = Client.from_airtable(rec)
        except ValueError as exc:
            errors.append((rec_id, raw_email, str(exc)))
            continue

        if client.canon_email in clients_by_email:
            errors.append(
                (
                    rec_id,
                    raw_email,
                    f"Duplicate canonical email {client.canon_email!r} "
                    f"(already seen in {clients_by_email[client.canon_email].airtable_id})",
                )
            )
            continue

        clients_by_email[client.canon_email] = client
        if client.airtable_id:
            clients_by_id[client.airtable_id] = client

    return clients_by_email, clients_by_id, errors