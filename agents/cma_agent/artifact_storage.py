import hashlib
import json
import os
from uuid import UUID

import httpx

from workflow_events import emit


REA_BUCKET = "rea-handoff"


class PublicationError(Exception):
    pass


def storage_session(client):
    base = os.environ["SUPABASE_URL"].rstrip("/")
    key = os.environ["CMA_SUPABASE_PUBLISHABLE_KEY"]
    response = client.post(base + "/auth/v1/token", params={"grant_type": "password"},
                           headers={"apikey": key}, json={
                               "email": os.environ["CMA_AUTH_EMAIL"],
                               "password": os.environ["CMA_AUTH_PASSWORD"],
                           })
    response.raise_for_status()
    session = response.json()
    if UUID(session["user"]["id"]) != UUID(os.environ["CMA_AUTH_USER_ID"]):
        raise ValueError("Unexpected CMA Auth identity")
    return base, {"apikey": key, "Authorization": "Bearer " + session["access_token"]}


def publish_rea_handoff(ref, task):
    parts = [part["data"] for artifact in task["artifacts"]
             for part in artifact["parts"] if part["kind"] == "data"]
    if (len(parts) != 1 or parts[0].get("workflow_id") != str(ref.workflow_id)
            or parts[0].get("sha256") != ref.sha256 or not parts[0].get("obligations")):
        raise ValueError("CMA mapping does not match its approved handoff")
    artifact = {"schema_version": "1.0", "source_agent": "CMA", "mapping": parts[0]}
    data = json.dumps(artifact, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()
    path = f"{ref.workflow_id}/v1/{digest}.json"
    emit("CMA", "storage", key=ref.workflow_id)
    try:
        with httpx.Client(timeout=30, trust_env=False) as client:
            base, headers = storage_session(client)
            url = f"{base}/storage/v1/object"
            response = client.post(f"{url}/{REA_BUCKET}/{path}", content=data, headers={
                **headers, "Content-Type": "application/json", "x-upsert": "false",
            })
            if response.status_code in {400, 409}:
                existing = client.get(f"{url}/authenticated/{REA_BUCKET}/{path}", headers=headers)
                if existing.is_success and existing.content == data:
                    return {"bucket": REA_BUCKET, "object_path": path, "sha256": digest}
            response.raise_for_status()
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise PublicationError("CMA mapping is saved. Retry to publish the REA handoff.") from exc
    return {"bucket": REA_BUCKET, "object_path": path, "sha256": digest}
