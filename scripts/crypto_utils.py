#!/usr/bin/env python3
"""
AES-256-GCM encryption helper compatible with browser/WebView Web Crypto API (crypto.subtle).
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

PBKDF2_ITERATIONS = 100_000


def encrypt_json_payload(payload: dict[str, Any], access_key: str) -> dict[str, Any]:
    """Encrypt a JSON-serializable dict with PBKDF2-HMAC-SHA256 + AES-256-GCM."""
    salt = os.urandom(16)
    iv = os.urandom(12)
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=PBKDF2_ITERATIONS,
    )
    derived_key = kdf.derive(access_key.encode("utf-8"))
    aesgcm = AESGCM(derived_key)
    plaintext = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    ciphertext = aesgcm.encrypt(iv, plaintext, None)

    return {
        "encrypted": True,
        "alg": "PBKDF2-SHA256+AES-256-GCM",
        "iter": PBKDF2_ITERATIONS,
        "salt": base64.b64encode(salt).decode("ascii"),
        "iv": base64.b64encode(iv).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
    }


def write_payload_envelope(
    output_path: Path,
    payload: dict[str, Any],
    access_key: str | None = None,
) -> bool:
    """
    Write payload to `output_path`.
    - If `access_key` is non-empty, writes an AES-256-GCM encrypted envelope and returns True.
    - Otherwise writes an unencrypted envelope `{"encrypted": false, "data": payload}` and returns False.
    """
    key = (access_key or "").strip()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if key:
        envelope = encrypt_json_payload(payload, key)
        output_path.write_text(
            json.dumps(envelope, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return True

    envelope = {
        "encrypted": False,
        "data": payload,
    }
    output_path.write_text(
        json.dumps(envelope, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return False
