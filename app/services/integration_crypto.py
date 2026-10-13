"""Encrypt locally stored integration credentials."""

import base64
import hashlib

from cryptography.fernet import Fernet

from app.config import get_settings


def credential_cipher() -> Fernet:
    secret = get_settings().app_secret_key
    if not secret or secret == "replace_me":
        raise ValueError("Set APP_SECRET_KEY before connecting an external calendar")
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())
    return Fernet(key)
