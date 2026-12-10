"""Helpers for talking to the ITRA API."""
import base64
import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()

COGNITO_URL = "https://cognito-idp.us-east-1.amazonaws.com/"
BASE_URL = "https://zp8qqqg50l.execute-api.us-east-1.amazonaws.com/prod"
RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"


def login():
    """Log in to ITRA (through AWS Cognito) and return the tokens."""
    headers = {
        "Content-Type": "application/x-amz-json-1.1",
        "X-Amz-Target": "AWSCognitoIdentityProviderService.InitiateAuth",
    }
    body = {
        "AuthFlow": "USER_PASSWORD_AUTH",
        "ClientId": os.getenv("ITRA_CLIENT_ID"),
        "AuthParameters": {
            "USERNAME": os.getenv("ITRA_USERNAME"),
            "PASSWORD": os.getenv("ITRA_PASSWORD"),
        },
    }
    response = requests.post(COGNITO_URL, headers=headers, json=body, timeout=30)
    if not response.ok:
        print(response.status_code, response.text)
    response.raise_for_status()
    return response.json()["AuthenticationResult"]


def build_headers(tokens, body=""):
    """Build the headers every ITRA data request needs, including the signature."""
    timestamp = str(int(time.time()))
    message = (body + timestamp).encode()
    secret = os.getenv("ITRA_HMAC_SECRET").encode()
    digest = hmac.new(secret, message, hashlib.sha256).digest()
    signature = base64.b64encode(digest).decode()
    return {
        "Authorization": "Bearer " + tokens["IdToken"],
        "X-Access-Token": tokens["AccessToken"],
        "X-HMAC-Signature": signature,
        "X-Timestamp": timestamp,
        "Content-Type": "application/json",
    }


def get(path, tokens, params=None):
    """Send a signed GET request to the ITRA API and return the JSON reply."""
    response = requests.get(
        BASE_URL + path,
        headers=build_headers(tokens),
        params=params,
        timeout=30,
    )
    if not response.ok:
        print(response.status_code, response.text)
    response.raise_for_status()
    return response.json()


def fetch_results(raceyear_id, tokens):
    """Download every page of results for one race edition and save the raw JSON."""
    out_dir = RAW_DIR / "itra_results"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{raceyear_id}.json"

    if out_file.exists():
        print("Already saved:", out_file.name)
        return out_file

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
        time.sleep(0.5)

    record = {
        "raceyear_id": raceyear_id,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "pages": pages,
    }
    out_file.write_text(json.dumps(record, indent=2))
    n_rows = sum(len(p["data"]["results"]) for p in pages)
    print(f"Saved {n_rows} rows to {out_file.name}")
    return out_file


if __name__ == "__main__":
    tokens = login()
    fetch_results(106248, tokens)
display(editions)
