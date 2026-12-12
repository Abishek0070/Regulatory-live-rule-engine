"""The bank instance's connection to ARA (ported from the backup): pull the signed deployment package
for the configured release, then post this instance's measured evidence. Operations never use this
connection, and no transaction or customer record is ever sent to ARA.

A refusal ends the installed deployment's offline grace only when ARA signed it (P6 follow-up); an
unsigned 4xx answer is handled like an outage, bounded by the signed grace.

Enrollment and recovery (bank migration 006): while the enforcement layer is in RECOVERY, a sync first asks ARA
for its signed record of this instance with the recovery's nonce (POST /ara/instances/{id}/record) and applies it;
nothing else happens until that record verifies. The first-time enrollment asks for the same record.

The ingestor token stays in the bank server's environment and is never sent to a browser.
"""
import re
import threading
from urllib.parse import urlparse

import httpx

from .enforcement import BaselineMismatch

RELEASE_ID = re.compile(r"^[a-zA-Z0-9_-]{1,120}$")
REPORTED = ("generation", "sequence", "observed_at", "enforced", "shadow_samples", "shadow_incomplete",
            "incomplete_input_holds", "window_samples", "engine_samples", "current_engine_samples", "engine_percentage")


def detail(response):
    try:
        value = response.json().get("detail")
    except (ValueError, AttributeError):
        value = None
    return value if isinstance(value, str) else f"HTTP {response.status_code}"


class AraLink:
    def __init__(self, crel, url, token, release_id=None, http=None, on_release=None):
        self.crel, self.url, self.token, self.release_id = crel, url.rstrip("/"), token or "", release_id or ""
        self.http, self.on_release = http, on_release or (lambda release_id: None)
        self.lock = threading.Lock()
        self.error = self.last_sync = self.last_report = self.pending = self.waiting = None
        self.last_contact = self.refusal_status = None  # last authenticated answer from ARA (package or signed refusal)
        self.recovered = None  # the last ARA instance record this link applied
        self.disconnected = None  # P7 demo control: a simulated network partition between the bank and ARA

    def configured(self):
        return bool(self.token and self.release_id and self.crel.public_key)

    def client(self):
        if self.http is None:
            local = urlparse(self.url).hostname in {"127.0.0.1", "localhost", "::1"}
            self.http = httpx.Client(base_url=self.url, timeout=8, follow_redirects=False, trust_env=not local)
        return self.http

    def set_release(self, release_id):
        if not RELEASE_ID.fullmatch(release_id or ""):
            raise ValueError("Invalid release ID")
        with self.lock:
            self.release_id = release_id
            self.last_report = None
        self.on_release(release_id)

    def instance_record(self, nonce):
        """ARA's signed record of this instance answering `nonce` (raises ValueError or httpx.HTTPError)."""
        if not (self.token and self.crel.public_key):
            raise ValueError("Set the ARA ingestor token and pinned ARA key on the bank server")
        response = self.client().post(f"/ara/instances/{self.crel.instance_id}/record", json={"nonce": nonce},
                                      headers={"Authorization": "Bearer " + self.token})
        if response.status_code != 200:
            raise ValueError(f"ARA did not issue its instance record: {detail(response)}")
        self.last_contact = self.crel.clock()
        return response.json()

    def recover(self):
        """Recovery step of a sync (lock held): fetch and apply ARA's record for the pending recovery's nonce."""
        envelope = self.instance_record(self.crel.recovery["nonce"])
        recovered = self.crel.recover(envelope)
        self.recovered = {k: recovered[k] for k in ("record_sha256", "nonce", "issued_at", "applied_at")}
        follow = recovered["accounted"]["from_record"]["follow"]
        if not self.release_id and follow and RELEASE_ID.fullmatch(follow):
            self.release_id = follow
            self.on_release(follow)

    def sync(self):
        """One pull-and-report round. Errors are recorded; while ARA is unreachable the installed signed
        authorization stays in force until its approved offline grace period ends."""
        with self.lock:
            if self.disconnected:
                # Exactly what an unreachable ARA looks like to the bank: no request is sent, the installed signed
                # authorization stays in force until its approved offline grace ends.
                self.error = "ARA unreachable (network to ARA disconnected by the demo operator)"
                return False
            if self.crel.recovery:
                try:
                    self.recover()
                except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                    self.error = ("Recovery pending: " + (f"ARA unreachable ({type(exc).__name__})"
                                                          if isinstance(exc, httpx.HTTPError) else str(exc)))
                    return False
            if not self.configured():
                self.error = "Set the ARA ingestor token, pinned ARA key and release ID on the bank server"
                return False
            release, headers = self.release_id, {"Authorization": "Bearer " + self.token}
            active = self.crel.package["release_id"] if self.crel.package else None
            self.waiting = None
            try:
                http = self.client()
                response = http.get(f"/ara/releases/{release}/deployment", headers=headers)
                if 400 <= response.status_code < 500 and active and active != release:
                    # The followed release is not deployable yet: keep renewing the installed one.
                    self.waiting = {"release_id": release, "detail": detail(response)}
                    release = active
                    response = http.get(f"/ara/releases/{release}/deployment", headers=headers)
                if response.status_code != 200:
                    if 400 <= response.status_code < 500 and active in (release, None):
                        self.refusal(response)
                    raise ValueError(f"ARA did not issue a deployment package: {detail(response)}")
                self.last_contact = self.crel.clock()
                envelope = response.json()
                try:
                    self.crel.install(envelope)
                except BaselineMismatch:
                    self.pending = envelope  # verified; kept only for an explicit adoption
                    raise
                self.pending = None
                report = self.crel.report()  # acknowledges the command at once, with or without traffic
                response = http.post(f"/ara/releases/{release}/instance-reports", json=report, headers=headers)
                accepted = response.status_code == 200
                self.last_report = {key: report[key] for key in REPORTED}
                self.last_report.update(accepted=accepted, ara_state=response.json().get("state") if accepted else None,
                                        detail=None if accepted else detail(response))
                if accepted:
                    self.crel.acknowledge(report["generation"], report["sequence"], self.last_report["ara_state"])
                self.error = None if accepted else "ARA rejected the instance report: " + detail(response)
                self.last_sync = self.crel.clock()
                return accepted
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                self.error = (f"ARA unreachable ({type(exc).__name__})" if isinstance(exc, httpx.HTTPError)
                              else str(exc) if isinstance(exc, ValueError) else "Malformed response from ARA")
                return False

    def set_connected(self, connected):
        with self.lock:
            self.disconnected = None if connected else {"since": self.crel.clock()}
        return self.status()

    def reset_transient(self):
        """Demo reset: the link's transient status only (last error, waiting release, last refusal status, the
        pending unadopted package). The release followed, last contact and the enforcement state stay."""
        with self.lock:
            cleared = [k for k in ("error", "waiting", "refusal_status", "pending") if getattr(self, k)]
            self.error = self.waiting = self.refusal_status = self.pending = None
        return cleared

    def refusal(self, response):
        """Only a refusal ARA signed for this instance's installed deployment ends its offline grace; any other
        4xx answer (unsigned, forged, or for another release or instance) is treated like an outage."""
        try:
            envelope = response.json().get("refusal")
        except (ValueError, AttributeError):
            envelope = None
        if not isinstance(envelope, dict):
            self.refusal_status = {"verified": False, "detail": "ARA's answer carries no signed refusal: offline grace continues"}
            return
        try:
            revoked = self.crel.refused(envelope)
        except (ValueError, KeyError, TypeError) as exc:
            self.refusal_status = {"verified": False, "detail": f"Unverified refusal ignored ({exc}): offline grace continues"}
            return
        self.last_contact = self.crel.clock()
        self.refusal_status = {"verified": True, **revoked}

    def status(self):
        return {"url": self.url, "configured": self.configured(), "release_id": self.release_id,
                "token_configured": bool(self.token), "last_sync": self.last_sync, "error": self.error,
                "waiting": self.waiting, "renewing": self.crel.package["release_id"] if self.crel.package else None,
                "last_report": self.last_report, "last_contact": self.last_contact, "refusal": self.refusal_status,
                "recovered": self.recovered, "disconnected": self.disconnected}
