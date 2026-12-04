import unittest
from uuid import uuid4

from orchestrator.events.hash_chain import GENESIS, seal_event, validate_chain


class ChainTests(unittest.TestCase):
    def test_sealed_history_detects_mutation_and_truncation(self) -> None:
        run = str(uuid4())
        initial = seal_event({"run_id": run, "sequence": 0, "previous_event_hash": GENESIS, "payload": {}})
        final = seal_event({
            "run_id": run, "sequence": 1, "previous_event_hash": initial["event_hash"],
            "payload": {"status": "completed"},
        })
        root = final["event_hash"]
        self.assertTrue(validate_chain([initial, final], run_id=run, root=root))
        self.assertFalse(validate_chain([initial], run_id=run, root=root))
        altered = {**final, "payload": {"status": "failed"}}
        self.assertFalse(validate_chain([initial, altered], run_id=run, root=root))
