import hmac

from flask import current_app


def hash_credential(secret: str) -> str:
    return hmac.digest(
        current_app.config["HMAC_SECRET_KEY"], secret.encode("utf-8"), "sha256"
    ).hex()


def verify_credential(stored_hash: str, secret: str) -> bool:
    expected = hash_credential(secret)
    return hmac.compare_digest(stored_hash.encode("utf-8"), expected.encode("ascii"))
