"""Helpers for talking to the ITRA API."""
import os

import requests
from dotenv import load_dotenv

load_dotenv()

COGNITO_URL = "https://cognito-idp.us-east-1.amazonaws.com/"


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


if __name__ == "__main__":
    tokens = login()
    print("Login worked. Tokens expire in", tokens["ExpiresIn"], "seconds.")