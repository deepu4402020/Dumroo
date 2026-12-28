"""Tiny in-process client. Only the demo setup has local admin access."""

import json
import time
from base64 import b64encode

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.crypto import identity, signing_bytes
from app.models import Enrollment


class DemoAgent:
    def __init__(
        self, client: TestClient, engine, name, owner, capabilities, permissions
    ):
        self.client = client
        self.key = Ed25519PrivateKey.generate()
        public = b64encode(self.key.public_key().public_bytes_raw()).decode()
        self.id = identity(public)
        with Session(engine) as db, db.begin():
            db.add(
                Enrollment(public_key=public, owner_id=owner, permissions=permissions)
            )
        self.call(
            "/agents",
            {
                "name": name,
                "owner_id": owner,
                "public_key": public,
                "capabilities": capabilities,
            },
        )

    def send(self, path, payload=None, method="POST"):
        body = b"" if payload is None else json.dumps(payload).encode()
        stamp = str(int(time.time()))
        signature = self.key.sign(signing_bytes(method, path, body, stamp))
        return self.client.request(
            method,
            path,
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Agent-ID": self.id,
                "X-Timestamp": stamp,
                "X-Signature": b64encode(signature).decode(),
            },
        )

    def call(self, path, payload=None, method="POST"):
        response = self.send(path, payload, method)
        if response.is_error:
            raise RuntimeError(
                f"{path} returned {response.status_code}: {response.text}"
            )
        return response.json()
