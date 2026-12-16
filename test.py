from djsden.utils import normalize_rabbit_name
from djsden.utils import parse_rabbit_names
from djsden.utils import make_rabbit_key
from djsden.utils import make_stay_id
from djsden.clients import load_clients_from_airtable
from djsden.rabbits import load_rabbits_from_airtable
from djsden.guests import load_guests_from_airtable
from djsden.stays import load_stays_from_airtable

import sys
from pprint import pprint


from datetime import date


if __name__ == "__main__":

    import os
    from dotenv import load_dotenv

    load_dotenv()

    api_token = os.environ.get("AIRTABLE_API_TOKEN", "").strip()
    base_id = os.environ.get("DJSDEN_BASE_ID", "").strip()

    if not api_token:
        raise RuntimeError("Missing AIRTABLE_API_TOKEN in environment or .env")
    if not base_id:
        raise RuntimeError("Missing DJSDEN_BASE_ID in environment or .env")

    # Clients
    airtable_clients, airtable_clients_errors = load_clients_from_airtable(api_token, base_id)
    pprint(airtable_clients, width=100, sort_dicts=False)
    assert not airtable_clients_errors

    clients = list(airtable_clients.values())
    assert len(clients) == 1
    assert clients[0].canon_email == "raymilkey@gmail.com"

    # Rabbits
    airtable_rabbits_by_key, airtable_rabbits_by_id, airtable_rabbits_errors = load_rabbits_from_airtable(api_token, base_id)
    pprint(airtable_rabbits_by_id, width=100, sort_dicts=False)
    assert not airtable_rabbits_errors

    DJ_record = airtable_rabbits_by_key["raymilkey@gmail.com | DJ"]
    assert DJ_record.owner_email == "raymilkey@gmail.com"
    deanna_record = airtable_rabbits_by_key["raymilkey@gmail.com | Deanna"]
    assert deanna_record.owner_email == "raymilkey@gmail.com"

    dj = next((r for r in airtable_rabbits_by_id.values() if r.rabbit_name == "DJ"), None)
    assert dj is not None, "Expected a rabbit named 'DJ' in rabbits_by_id"
    assert dj.pellets_schedule == "Morning"
    assert dj.greens_schedule == "Evening"
    assert dj.pellets == "Oxbow"
    assert "Orchard Grass" in dj.hay, f"Expected 'Orchard Grass' in DJ's hay list: {dj.hay}"

    deanna = next((r for r in airtable_rabbits_by_id.values() if r.rabbit_name == "Deanna"), None)
    assert deanna is not None, "Expected a rabbit named 'Deanna' in rabbits_by_id"
    assert deanna.greens_schedule == "Both"
    assert deanna.pellets_schedule == "Both"
    assert deanna.pellets == "Supreme Selective"
    assert "Oat" in deanna.hay, f"Expected 'Oat' in Deanna's hay list: {deanna.hay}"
    assert "Timothy" in deanna.hay, f"Expected 'Timothy' in Deanna's hay list: {deanna.hay}"

    # Guests
    airtable_guests_by_key, airtable_guests_by_id, errors = load_guests_from_airtable(api_token, base_id)
    pprint(airtable_guests_by_key, width=100, sort_dicts=False)
    assert not airtable_clients_errors

    dj_and_deanna = next((r for r in airtable_guests_by_id.values() if r.name == "DJ & Deanna"), None)
    assert dj_and_deanna is not None, "Expected a rabbit named 'DJ' in rabbits_by_id"
    assert dj_and_deanna.name == "DJ & Deanna"
    assert dj_and_deanna.notes == "The OGs"


    # Stays
    airtable_stays_by_key, airtable_stays_by_id, airtable_stays_errors = load_stays_from_airtable(api_token, base_id)
    pprint(airtable_stays_by_key, width=100, sort_dicts=False)
    assert not airtable_stays_errors
    dj_and_deanna_stay = next((r for r in airtable_stays_by_id.values() if r.guest_name == "DJ & Deanna"), None)
    assert dj_and_deanna_stay is not None
    assert dj_and_deanna_stay.client_name == "Ray Milkey"
    assert "Administer Medications ($5/night)" in dj_and_deanna_stay.extras
