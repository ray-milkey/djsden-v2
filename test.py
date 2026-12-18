from djsden.clients import load_clients_from_airtable
from djsden.rabbits import load_rabbits_from_airtable
from djsden.guests import load_guests_from_airtable
from djsden.stays import load_stays_from_airtable
from djsden.resolve import resolve_links
from djsden.registration_row import RegistrationRow, load_registrations_csv, build_registration_import_plan
from djsden.db_airtable import persist_new_clients, persist_new_rabbits
from djsden.db_stays import load_contracts_csv, persist_stays_and_guests, build_stays_guests_import_plan


if __name__ == "__main__":

    import os
    from dotenv import load_dotenv

    load_dotenv()

    api_token = os.environ.get("AIRTABLE_API_TOKEN", "").strip()
    base_id = os.environ.get("DJSDEN_BASE_ID", "").strip()

    registrations_file = "test_registrations.csv"
    contracts_file = "test_contracts.csv"

    if not api_token:
        raise RuntimeError("Missing AIRTABLE_API_TOKEN in environment or .env")
    if not base_id:
        raise RuntimeError("Missing DJSDEN_BASE_ID in environment or .env")


    # Clients
    airtable_clients_by_key, airtable_clients_by_id, airtable_clients_errors = load_clients_from_airtable(api_token, base_id)
    assert not airtable_clients_errors

    clients = list(airtable_clients_by_key.values())
    #assert len(clients) == 1
    #assert clients[0].canon_email == "raymilkey@gmail.com"

    # Rabbits
    airtable_rabbits_by_key, airtable_rabbits_by_id, airtable_rabbits_errors = load_rabbits_from_airtable(api_token, base_id)
    #assert not airtable_rabbits_errors

    #DJ_record = airtable_rabbits_by_key["raymilkey@gmail.com | DJ"]
    #assert DJ_record.owner_email == "raymilkey@gmail.com"
    #deanna_record = airtable_rabbits_by_key["raymilkey@gmail.com | Deanna"]
    #assert deanna_record.owner_email == "raymilkey@gmail.com"

    #dj = next((r for r in airtable_rabbits_by_id.values() if r.rabbit_name == "DJ"), None)
    #assert dj is not None, "Expected a rabbit named 'DJ' in rabbits_by_id"
    #assert dj.pellets_schedule == "Morning"
    #assert dj.greens_schedule == "Evening"
    #assert dj.pellets == "Oxbow"
    #assert "Orchard Grass" in dj.hay, f"Expected 'Orchard Grass' in DJ's hay list: {dj.hay}"

    #deanna = next((r for r in airtable_rabbits_by_id.values() if r.rabbit_name == "Deanna"), None)
    #assert deanna is not None, "Expected a rabbit named 'Deanna' in rabbits_by_id"
    #assert deanna.greens_schedule == "Both"
    #assert deanna.pellets_schedule == "Both"
    #assert deanna.pellets == "Supreme Selective"
    #assert "Oat" in deanna.hay, f"Expected 'Oat' in Deanna's hay list: {deanna.hay}"
    #assert "Timothy" in deanna.hay, f"Expected 'Timothy' in Deanna's hay list: {deanna.hay}"

    # Guests
    airtable_guests_by_key, airtable_guests_by_id, errors = load_guests_from_airtable(api_token, base_id)
    assert not airtable_clients_errors

    #dj_and_deanna = next((r for r in airtable_guests_by_id.values() if r.name == "DJ & Deanna"), None)
    #assert dj_and_deanna is not None, "Expected a rabbit named 'DJ' in rabbits_by_id"
    #assert dj_and_deanna.name == "DJ & Deanna"
    #assert dj_and_deanna.notes == "The OGs"


    # Stays
    airtable_stays_by_key, airtable_stays_by_id, airtable_stays_errors = load_stays_from_airtable(api_token, base_id)
    #assert not airtable_stays_errors
    #dj_and_deanna_stay = next((r for r in airtable_stays_by_id.values() if r.guest_name == "DJ & Deanna"), None)
    #assert dj_and_deanna_stay is not None
    #assert dj_and_deanna_stay.client_name == "Ray Milkey"
    #assert "Administer Medications ($5/night)" in dj_and_deanna_stay.extras

    # establish linkages
    link_errors = resolve_links(
        airtable_clients_by_id,
        airtable_rabbits_by_id,
        airtable_guests_by_id,
        airtable_stays_by_id,
    )
    assert not link_errors, f"Link errors found: {link_errors}"

    # Example traversal checks:
    # - Guest -> Rabbits
    #assert len(dj_and_deanna.rabbits) == 2
    #assert {r.rabbit_name for r in dj_and_deanna.rabbits} == {"DJ", "Deanna"}

    # - Stay -> Guests
    #stay = next(iter(airtable_stays_by_id.values()))
    #assert stay.guests
    #assert stay.guests[0].name == "DJ & Deanna"

    clients_by_email, clients_by_id, client_errors = load_clients_from_airtable(
        api_token, base_id
    )
    rabbits_by_key, rabbits_by_id, rabbit_errors = load_rabbits_from_airtable(
        api_token, base_id
    )

    reg_rows, reg_errors = load_registrations_csv(registrations_file)
    plan = build_registration_import_plan(reg_rows, clients_by_email, rabbits_by_key)
    plan.parse_errors.extend(reg_errors)

    for c in plan.new_clients:
        print("New client:", c.canon_email, c)
    for r in plan.new_rabbits:
        print("New rabbit:", r["key"], r)

    dry_result = persist_new_clients(plan.new_clients, api_token, base_id, dry_run=False)

    clients_by_email, clients_by_id, client_errors = load_clients_from_airtable(
        api_token, base_id
    )

    dry_result = persist_new_rabbits(plan.new_rabbits, api_token, base_id, clients_by_email=clients_by_email, clients_by_id=clients_by_id, dry_run=False)

    rabbits_by_key, rabbits_by_id, rabbit_errors = load_rabbits_from_airtable(
        api_token, base_id
    )
    existing_guests_by_key, existing_guests_by_id, guest_errors = load_guests_from_airtable(
        api_token, base_id
    )
    existing_stays_by_key, existing_stays_by_id, stay_errors = load_stays_from_airtable(
        api_token, base_id
    )

    contracts, contract_errors = load_contracts_csv(contracts_file)

    print(
        "stays:", len(existing_stays_by_id),
        "sample:", next(iter(existing_stays_by_id.items()), None),
        "type:", type(next(iter(existing_stays_by_id.values()), None)),
    )

    sg_plan = build_stays_guests_import_plan(
        contracts=contracts,
        clients_by_email=clients_by_email,
        rabbits_by_key=rabbits_by_key,
        existing_guests_by_id=existing_guests_by_id,
        existing_stays_by_id=existing_stays_by_id,
    )

    for err in contract_errors + client_errors + rabbit_errors + guest_errors + stay_errors:
        print("Warning/Error:", err)
    for warn in sg_plan.warnings:
        print("Link warning:", warn)

    sg_counts = persist_stays_and_guests(
        sg_plan,
        api_token,
        base_id,
        dry_run=False,
    )
    print("Stays/Guests counts:", sg_counts)
    print("Stays/Guests counts:", sg_counts)
