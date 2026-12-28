import base64
import hashlib
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def decode(value: str, size: int) -> bytes:
    raw = base64.b64decode(value, validate=True)
    if len(raw) != size or base64.b64encode(raw).decode() != value:
        raise ValueError("Invalid length or noncanonical base64")
    return raw


def identity(public_key: str) -> str:
    return hashlib.sha256(decode(public_key, 32)).hexdigest()


def signing_bytes(method: str, path: str, body: bytes, timestamp: str) -> bytes:
    return b"\n".join(
        (method.upper().encode(), path.encode(), body, timestamp.encode())
    )


def verify(public_key: str, message: bytes, timestamp: str, signature: str) -> None:
    if not timestamp.isascii() or not timestamp.isdecimal() or len(timestamp) != 10:
        raise ValueError("Invalid Unix timestamp")
    if abs(int(time.time()) - int(timestamp)) > 60:
        raise ValueError("Timestamp outside 60-second window")
    try:
        key = Ed25519PublicKey.from_public_bytes(decode(public_key, 32))
        key.verify(decode(signature, 64), message)
    except (InvalidSignature, ValueError) as error:
        raise ValueError("Invalid signature") from error
