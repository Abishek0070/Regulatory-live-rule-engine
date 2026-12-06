from dataclasses import replace
from unittest import TestCase

from app.audit import Event, GENESIS, event_hash, verify_chain


class ChainTests(TestCase):
    def test_event_integrity_and_checkpoint(self):
        event = Event("2026-11-29T00:00:00Z", "A", "W", "T", "validation",
                      "accepted", "task_received")
        digest = event_hash(event, GENESIS)
        self.assertTrue(verify_chain("A", [(event, GENESIS, digest)], digest))
        changed = replace(event, decision="rejected")
        self.assertFalse(verify_chain("A", [(changed, GENESIS, digest)], digest))
        self.assertFalse(verify_chain("B", [(event, GENESIS, digest)], digest))
        self.assertFalse(verify_chain("A", [], digest))
