"""Helpers for talking to the ITRA API."""
# Standard library
import base64
import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

# Third-party
import requests
from dotenv import load_dotenv

# Read the login details from a local .env file (kept out of git) into environment variables
# Needed keys: ITRA_CLIENT_ID, ITRA_USERNAME, ITRA_PASSWORD, ITRA_HMAC_SECRET
load_dotenv()

# ---- Constants ----
# AWS Cognito endpoint that handles the login
COGNITO_URL = "https://cognito-idp.us-east-1.amazonaws.com/"
# Base address of the ITRA data API
BASE_URL = "https://zp8qqqg50l.execute-api.us-east-1.amazonaws.com/prod"
# Raw downloads are saved in data/raw, two folders above this script
RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"


def login():
    """Log in to ITRA (through AWS Cognito) and return the tokens."""
    # Headers that tell Cognito this is a username/password login request
    headers = {
        "Content-Type": "application/x-amz-json-1.1",
        "X-Amz-Target": "AWSCognitoIdentityProviderService.InitiateAuth",
    }
    # Login details come from environment variables, so no passwords are stored in the code
    body = {
        "AuthFlow": "USER_PASSWORD_AUTH",
        "ClientId": os.getenv("ITRA_CLIENT_ID"),
        "AuthParameters": {
            "USERNAME": os.getenv("ITRA_USERNAME"),
            "PASSWORD": os.getenv("ITRA_PASSWORD"),
        },
    }
    # Send the login request
    response = requests.post(COGNITO_URL, headers=headers, json=body, timeout=30)
    if not response.ok:
        print(response.status_code, response.text)
    response.raise_for_status()  # stop with an error if the login failed
    # The result holds the ID, access and refresh tokens used for later requests
    return response.json()["AuthenticationResult"]


def build_headers(tokens, body=""):
    """Build the headers every ITRA data request needs, including the signature."""
    # Current time in seconds; the server uses it to reject old or replayed requests
    timestamp = str(int(time.time()))
    # Sign the request body plus timestamp with the shared secret (HMAC-SHA256), then encode as text
    message = (body + timestamp).encode()
    secret = os.getenv("ITRA_HMAC_SECRET").encode()
    digest = hmac.new(secret, message, hashlib.sha256).digest()
    signature = base64.b64encode(digest).decode()
    # The API checks the login tokens, the signature and the timestamp on every request
    return {
        "Authorization": "Bearer " + tokens["IdToken"],
        "X-Access-Token": tokens["AccessToken"],
        "X-HMAC-Signature": signature,
        "X-Timestamp": timestamp,
        "Content-Type": "application/json",
    }


def get(path, tokens, params=None):
    """Send a signed GET request to the ITRA API and return the JSON reply."""
    # Combine the base address with the endpoint path, and attach the signed headers
    response = requests.get(
        BASE_URL + path,
        headers=build_headers(tokens),
        params=params,
        timeout=30,
    )
    if not response.ok:
        print(response.status_code, response.text)
    response.raise_for_status()  # stop with an error if the request failed
    return response.json()


def fetch_results(raceyear_id, tokens):
    """Download every page of results for one race edition and save the raw JSON."""
    # Results are saved as one JSON file per edition
    out_dir = RAW_DIR / "itra_results"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{raceyear_id}.json"

    # If this edition was already downloaded, skip it instead of calling the API again
    if out_file.exists():
        print("Already saved:", out_file.name)
        return out_file

    # Results arrive in pages of up to 1000 runners; keep requesting until there are no more
    pages = []
    offset = 0
    while True:
        page = get(
            f"/api/v1/races/{raceyear_id}/results",
            tokens,
            params={"limit": 1000, "offset": offset},
        )
        pages.append(page)
        if not page["data"]["pagination"]["has_more"]:
            break
        offset += 1000
        time.sleep(0.5)  # short pause between pages

    # Save the raw pages with a timestamp so the download can be traced
    record = {
        "raceyear_id": raceyear_id,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "pages": pages,
    }
    out_file.write_text(json.dumps(record, indent=2))
    # Count the runner rows across all pages as a quick check
    n_rows = sum(len(p["data"]["results"]) for p in pages)
    print(f"Saved {n_rows} rows to {out_file.name}")
    return out_file


# Quick test when this file is run directly: log in and download one example edition
if __name__ == "__main__":
    tokens = login()
    fetch_results(106248, tokens)