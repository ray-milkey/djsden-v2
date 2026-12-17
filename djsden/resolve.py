from djsden.utils import resolve_ids

def resolve_links(
    clients_by_id: dict,
    rabbits_by_id: dict,
    guests_by_id: dict,
    stays_by_id: dict,
) -> list[str]:
    errors: list[str] = []

    # 1. Clients -> Rabbits (and optional back-reference Rabbit -> Client)
    for client in clients_by_id.values():
        client.rabbits = resolve_ids(
            getattr(client, "rabbit_ids", []),
            rabbits_by_id,
            owner_desc=f"Client {client.airtable_id}",
            field_name="rabbit_ids",
            errors=errors,
        )
        for rabbit in client.rabbits:
            if hasattr(rabbit, "client") and rabbit.client is None:
                rabbit.client = client

    # 2. Guests -> Rabbits & Guests -> Stays
    for guest in guests_by_id.values():
        guest.rabbits = resolve_ids(
            guest.rabbit_ids,
            rabbits_by_id,
            owner_desc=f"Guest {guest.airtable_id} ({guest.guest_id})",
            field_name="rabbit_ids",
            errors=errors,
        )
        guest.stays = resolve_ids(
            guest.stay_ids,
            stays_by_id,
            owner_desc=f"Guest {guest.airtable_id} ({guest.guest_id})",
            field_name="stay_ids",
            errors=errors,
        )

    # 3. Stays -> Guests & Stays -> Owners (Clients)
    for stay in stays_by_id.values():
        stay.guests = resolve_ids(
            stay.guest_ids,
            guests_by_id,
            owner_desc=f"Stay {stay.airtable_id} ({stay.stay_id})",
            field_name="guest_ids",
            errors=errors,
        )
        stay.owners = resolve_ids(
            stay.owner_email_ids,
            clients_by_id,
            owner_desc=f"Stay {stay.airtable_id} ({stay.stay_id})",
            field_name="owner_email_ids",
            errors=errors,
        )

    return errors