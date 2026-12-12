"""Demo Bank HTTP API (local presentation only; ported from the backup's two-engine Demo Bank, P6).

Mutations need a loopback client, a same-origin request and the X-Demo-Bank header. That is a
local-app protection, not authentication. ARA credentials and the bank's database credentials stay in
the server environment and are never returned.

P7: the bank's browser pages (demo_bank/static, migrated from the backup's Demo Bank and adapted to this API) and the
endpoints they use: transaction search, the measured live view (canary per engine and rule version, shadow impact),
account freeze, the safe demo reset (labelled balanced adjustments, bank migration 007), exports, a simulated network
disconnect from ARA and the banking-operations scope (which operations CREL enforces and which have database support
only). Customer and transaction data stay in the bank: none of these endpoints sends anything to ARA.
"""
import csv
from datetime import datetime, timezone
import io
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .enforcement import ENFORCEMENT_POINTS, OPEN_DECISIONS, PROVISIONAL
from .service import Bank, LiveTraffic, PaymentRequest, load_baseline

STATIC = Path(__file__).with_name("static")
PAGE_CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
# The banking capabilities the P7 roadmap keeps open: each names the operation it would run as and what exists today.
ROADMAP = [
    {"capability": "Payment release (amount, channel, screening, cross-border rules)", "operation": "payment.release"},
    {"capability": "Loan disbursement", "operation": "loan.disbursement"},
    {"capability": "Loan prepayment charges", "operation": "loan.prepayment_charge"},
    {"capability": "Failed-payment reversal monitoring (TAT)", "operation": "payment.reversal_sla"},
    {"capability": "Card dispute acknowledgement", "operation": "dispute.ack_sla"},
    {"capability": "Customer grievance resolution", "operation": "grievance.sla"},
    {"capability": "Daily liquidity review", "operation": "liquidity.daily_review"},
]
LOCAL = {"127.0.0.1", "::1", "testclient"}
ENGINES = Literal["engine-v1", "engine-v2"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StreamControl(Model):
    running: bool | None = None
    rate: Literal[1, 3, 8] | None = None


class Release(Model):
    release_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,120}$")


class EngineRef(Model):
    artifact: ENGINES


class Fault(Model):
    artifact: ENGINES
    fault: Literal["error", "wrong"] | None = None


class Backtest(Model):
    artifact: ENGINES | None = None


class Freeze(Model):
    frozen: bool


class Connection(Model):
    connected: bool


def secret(name, file_name):
    value = os.getenv(name, "").strip()
    path = os.getenv(file_name)
    if not value and path:
        text = Path(path).read_text().strip()
        value = json.loads(text)["token"] if text.startswith("{") else text
    return value


def bank_from_env():
    """DEMO_BANK_DATABASE_URL: the bank database as its synthetic_bank_operator login (local only)."""
    baseline = os.getenv("DEMO_BANK_BASELINE_FILE")
    return Bank(secret("DEMO_BANK_DATABASE_URL", "DEMO_BANK_DATABASE_URL_FILE"),
                bank_id=os.getenv("DEMO_BANK_ID", "meridian-demo"),
                baseline=load_baseline(baseline) if baseline else None,
                tenant=os.getenv("DEMO_BANK_TENANT", "demo"),
                instance_id=os.getenv("DEMO_BANK_INSTANCE_ID", "bank-main"),
                public_key=secret("DEMO_BANK_ARA_SIGN_PUBLIC", "DEMO_BANK_ARA_SIGN_PUBLIC_FILE"),
                ara_url=os.getenv("DEMO_BANK_ARA_URL", "http://127.0.0.1:8004"),
                token=secret("DEMO_BANK_ARA_TOKEN", "DEMO_BANK_ARA_CREDENTIAL_FILE"),
                release_id=os.getenv("DEMO_BANK_RELEASE_ID", ""))


def _iso(seconds):
    """Export timestamps as ISO 8601 (UTC) rather than epoch seconds."""
    if seconds is None:
        return None
    return datetime.fromtimestamp(float(seconds), timezone.utc).isoformat(timespec="milliseconds")


def create_app(bank=None, live_enabled=True, sync_seconds=None):
    bank = bank or bank_from_env()
    stream = LiveTraffic(bank)
    sync_seconds = float(os.getenv("DEMO_BANK_SYNC_SECONDS", "2")) if sync_seconds is None else sync_seconds

    async def sync_loop():
        while True:
            await asyncio.to_thread(bank.link.sync)
            await asyncio.sleep(sync_seconds)

    @asynccontextmanager
    async def lifespan(app):
        sync = asyncio.create_task(sync_loop()) if sync_seconds > 0 else None
        if live_enabled:
            await stream.start()
        yield
        if live_enabled:
            await stream.stop()
        if sync:
            sync.cancel()

    app = FastAPI(title="PRISM Demo Bank", version="3.0.0", lifespan=lifespan)
    app.state.bank, app.state.stream = bank, stream

    @app.middleware("http")
    async def security(request: Request, call_next):
        if request.url.hostname not in {"127.0.0.1", "localhost", "::1", "testserver"} or (
                request.client and request.client.host not in LOCAL):
            return JSONResponse({"detail": "This demo accepts localhost requests only"}, status_code=400)
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            if origin and origin.rstrip("/") != str(request.base_url).rstrip("/"):
                return JSONResponse({"detail": "Cross-origin writes are not allowed"}, status_code=403)
            if request.headers.get("x-demo-bank") != "local-demo":
                return JSONResponse({"detail": "Demo request header required"}, status_code=403)
            if int(request.headers.get("content-length") or 0) > 65536:
                return JSONResponse({"detail": "64 KB request limit"}, status_code=413)
        response = await call_next(request)
        page = request.url.path == "/" or request.url.path.startswith("/assets/")
        response.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
                                 "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                 "Content-Security-Policy": PAGE_CSP if page else "default-src 'none'; frame-ancestors 'none'"})
        return response

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "synthetic": True}

    @app.get("/api/overview")
    def overview():
        return bank.overview()

    @app.get("/api/accounts")
    def accounts():
        return bank.accounts()

    @app.get("/api/payments")
    def payments(status: Literal["HELD", "SETTLED", "REJECTED_REGULATORY", "DECLINED"] | None = None,
                 limit: int = Query(50, ge=1, le=200)):
        return bank.payments(status, limit)

    @app.get("/api/payments/{request_key}")
    def receipt(request_key: str):
        return bank.receipt(request_key)

    @app.post("/api/payments")
    def payment(request: PaymentRequest):
        return bank.payment(request)

    @app.get("/api/live")
    def live():
        return {**bank.live(), "stream": stream.status()}

    @app.get("/api/transactions")
    def transactions(search: str = Query("", max_length=100),
                     status: Literal["HELD", "SETTLED", "REJECTED_REGULATORY", "DECLINED"] | None = None,
                     outcome: Literal["ALLOW", "ALERT", "BLOCK", "HOLD"] | None = None, engine: ENGINES | None = None,
                     enforced: Literal["BASELINE", "PREVIOUS", "CANDIDATE", "HOLD"] | None = None,
                     account: str | None = Query(None, max_length=64), page: int = Query(1, ge=1, le=100000),
                     limit: int = Query(25, ge=1, le=100)):
        return bank.transactions(search=search, status=status, outcome=outcome, engine=engine, enforced=enforced,
                                 account=account, page=page, limit=limit)

    @app.post("/api/accounts/{account_id}/freeze")
    def freeze(account_id: str, request: Freeze):
        return bank.set_frozen(account_id, request.frozen)

    @app.post("/api/demo/reset")
    def reset():
        stream.control(False)
        return {**bank.reset_demo(), "stream": stream.status()}

    @app.get("/api/demo/adjustments")
    def adjustments():
        return {"adjustments": bank.adjustments()}

    @app.get("/api/export/transactions.csv")
    def export_transactions():
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        columns = ("request_key", "payment_id", "created_at", "updated_at", "debit_account_id", "beneficiary",
                   "amount_paise", "origin_channel", "rail", "transaction_scope", "screening_result", "outcome",
                   "status", "enforced", "engine", "release_id", "generation", "hold_level", "reason", "bank_check")
        writer.writerow(columns + ("matched_rules",))
        for row in bank.export_rows():
            values = [_iso(row[c]) if c in ("created_at", "updated_at") else row[c] for c in columns] + [
                " ".join(f"{m['rule_id']}@{m['version']}" for m in row["matched"])]
            # A spreadsheet must not execute a cell (formula injection).
            writer.writerow(["'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v for v in values])
        return Response(buffer.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="demo-bank-transactions.csv"'})

    @app.get("/api/export/policy.json")
    def export_policy():
        return JSONResponse(bank.policy_export(),
                            headers={"Content-Disposition": 'attachment; filename="bank-enforced-rules.json"'})

    @app.post("/api/regulatory/connection")
    def connection(request: Connection):
        status = bank.link.set_connected(request.connected)
        if request.connected and status.get("configured"):
            # Reconnecting contacts ARA at once, so the page shows the link's real state rather than the outage's.
            bank.link.sync()
            status = bank.link.status()
        return status

    @app.get("/api/operations")
    def operations():
        """Which banking operations CREL enforces and which exist in the bank database only (P7 item 5)."""
        return {"operations": [{**item, **ENFORCEMENT_POINTS[item["operation"]]} for item in ROADMAP],
                "open_decisions": OPEN_DECISIONS, "provisional": PROVISIONAL}

    @app.post("/api/live/control")
    def live_control(request: StreamControl):
        return stream.control(request.running, request.rate)

    @app.get("/api/regulatory")
    def regulatory():
        return bank.regulatory()

    @app.post("/api/regulatory/release")
    def configure_release(request: Release):
        bank.link.set_release(request.release_id)
        return bank.link.status()

    @app.post("/api/regulatory/sync")
    def sync_now():
        bank.link.sync()
        return bank.link.status()

    @app.post("/api/regulatory/adopt-baseline")
    def adopt_baseline():
        return bank.adopt_baseline()

    @app.post("/api/regulatory/enroll")
    def enroll():
        """The instance's explicit first-time enrollment (refused once enrolled; lost state is recovered from
        ARA's signed instance record instead)."""
        return bank.enroll(enrolled_by="local-operator")

    @app.get("/api/regulatory/journal")
    def journal():
        return {"journal": bank.journal()}

    @app.post("/api/engines/retire")
    def retire(request: EngineRef):
        return bank.retire(request.artifact)

    @app.post("/api/engines/fault")
    def fault(request: Fault):
        return bank.set_fault(request.artifact, request.fault)

    @app.post("/api/backtest")
    def backtest(request: Backtest):
        return bank.backtest(request.artifact)

    @app.get("/api/ledger/check")
    def ledger():
        return bank.ledger_check()

    if STATIC.is_dir():
        app.mount("/assets", StaticFiles(directory=STATIC), name="assets")

        @app.get("/")
        def index():
            return FileResponse(STATIC / "index.html")

    return app
