#!/usr/bin/env python3
"""Re-encrypt the committed news payload for one-off local inspection."""

from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from crypto_utils import decrypt_json_payload


def _b64encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("usage: reencrypt_news_for_inspection.py <input.enc> <output.json>")

    input_path = Path(sys.argv[1])
    output_path = Path(sys.argv[2])
    access_key = os.environ.get("APP_ACCESS_KEY", "").strip()
    public_key_b64 = os.environ.get("INSPECT_PUBLIC_KEY_B64", "").strip()
    if not access_key:
        raise SystemExit("APP_ACCESS_KEY is required")
    if not public_key_b64:
        raise SystemExit("INSPECT_PUBLIC_KEY_B64 is required")

    envelope = json.loads(input_path.read_text(encoding="utf-8"))
    if envelope.get("encrypted"):
        payload = decrypt_json_payload(envelope, access_key)
    else:
        payload = envelope.get("data")
    if not isinstance(payload, dict):
        raise SystemExit("news payload is missing or invalid")

    plaintext = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    public_key = serialization.load_pem_public_key(base64.b64decode(public_key_b64))

    aes_key = os.urandom(32)
    iv = os.urandom(12)
    ciphertext = AESGCM(aes_key).encrypt(iv, plaintext, None)
    encrypted_key = public_key.encrypt(
        aes_key,
        padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA256()),
            algorithm=hashes.SHA256(),
            label=None,
        ),
    )

    output = {
        "alg": "RSA-OAEP-SHA256+AES-256-GCM",
        "encrypted_key": _b64encode(encrypted_key),
        "iv": _b64encode(iv),
        "ciphertext": _b64encode(ciphertext),
    }
    output_path.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(f"Re-encrypted news payload for inspection ({len(plaintext)} plaintext bytes).")


if __name__ == "__main__":
    main()
