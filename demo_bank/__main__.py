"""python -m demo_bank: serve the Demo Bank API on 127.0.0.1 (DEMO_BANK_PORT, default 8100).
python -m demo_bank enroll: the instance's explicit first-time enrollment (once), against ARA's signed record of the
instance when an ARA key is pinned. Lost state is never re-enrolled: it is recovered from ARA's record.
Requires DEMO_BANK_DATABASE_URL (a local bank database with migrations 001-006, as its operator login)."""
import json
import os
import sys

import uvicorn

from .app import bank_from_env, create_app

if __name__ == "__main__":
    if sys.argv[1:] == ["enroll"]:
        print(json.dumps(bank_from_env().enroll(enrolled_by=os.getenv("DEMO_BANK_OPERATOR", "local-operator")), indent=2))
    else:
        uvicorn.run(create_app(), host="127.0.0.1", port=int(os.getenv("DEMO_BANK_PORT", "8100")))
