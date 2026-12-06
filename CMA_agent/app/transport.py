"""Development-only hub envelope, incompatible until verified by the team SDK."""
import base64
import json
import os
import time
from uuid import uuid4
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()


def encode(value):
    return base64.b64encode(value).decode("ascii")


def decode(value):
    return base64.b64decode(value,validate=True)


def derive(private,public,header):
    return HKDF(algorithm=hashes.SHA256(),length=32,salt=header["id"].encode(),
                info=b"PRISM-local-v1"+canonical(header)).derive(private.exchange(public))


def seal(payload,sender,recipient,tenant,signing_key,exchange_key,recipient_public):
    if (sender,recipient) not in {("ORCHESTRATOR","CMA"),("CMA","ORCHESTRATOR")}:
        raise PermissionError("Disallowed route")
    nonce=os.urandom(12)
    header=dict(profile="PRISM-local-v1",id=str(uuid4()),sender=sender,recipient=recipient,
                tenant=tenant,timestamp=int(time.time()),nonce=encode(nonce))
    aad=canonical(header)
    encrypted=AESGCM(derive(exchange_key,recipient_public,header)).encrypt(nonce,canonical(payload),aad)
    return dict(header=header,ciphertext=encode(encrypted),signature=encode(signing_key.sign(aad+encrypted)))


def receive(envelope,recipient,tenant,verify_key,exchange_key,sender_public,reserve_authenticated_id):
    header=envelope["header"]
    aad=canonical(header)
    cipher=decode(envelope["ciphertext"])
    if len(cipher)>1024*1024:
        raise ValueError("Oversize envelope")
    verify_key.verify(decode(envelope["signature"]),aad+cipher)
    sender="ORCHESTRATOR" if recipient=="CMA" else "CMA"
    if recipient not in ("ORCHESTRATOR","CMA") or header["profile"]!="PRISM-local-v1" or (header["sender"],header["recipient"],header["tenant"])!=(sender,recipient,tenant):
        raise PermissionError("Unauthorized envelope")
    if abs(time.time()-header["timestamp"])>120:
        raise ValueError("Expired envelope")
    body=json.loads(AESGCM(derive(exchange_key,sender_public,header)).decrypt(decode(header["nonce"]),cipher,aad))
    if body.get("tenant_id")!=tenant:
        raise PermissionError("Tenant binding mismatch")
    if not reserve_authenticated_id(sender,header["id"]):
        raise ValueError("Replay")
    return body
