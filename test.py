from djsden.utils import normalize_rabbit_name
from djsden.utils import parse_rabbit_names
from djsden.utils import make_rabbit_key
from djsden.utils import make_stay_id
from djsden.clients import load_clients_from_airtable
import sys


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

    clients = load_clients_from_airtable(api_token, base_id)
    print(clients)