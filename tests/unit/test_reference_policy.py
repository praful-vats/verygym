import math
import unittest
from dataclasses import replace

from evaluator.vg001 import Probe, grade
from orchestrator.services.state_machine import RunStatus, require_transition
from qc_engine.pipeline import assess_quality
from qc_engine.scoring.reward import compute_reward
from qc_engine.verifier.engine import Observation, assess
from tasks.catalog.VG001_n_plus_one.fixtures import expected_page, generate, private_workloads
from tasks.mutation.seed import derive_seed


class SeedTests(unittest.TestCase):
    def test_fixture_is_reproducible(self) -> None:
        self.assertEqual(generate(11), generate(11))
        self.assertNotEqual(generate(11).orders, generate(12).orders)

    def test_streams_separate_64_bit_neighbours_and_components(self) -> None:
        first = derive_seed("VG001", "1", "1", 2**63 - 2, "data")
        self.assertNotEqual(first, derive_seed("VG001", "1", "1", 2**63 - 1, "data"))
        self.assertNotEqual(first, derive_seed("VG001", "1", "1", 2**63 - 2, "fault"))
        with self.assertRaises(ValueError):
            derive_seed("VG001", "1", "1", 2**63, "data")

    def test_private_workloads_require_private_material(self) -> None:
        key = bytes(range(32))
        with self.assertRaises(ValueError):
            private_workloads(11, b"too short")
        self.assertEqual(private_workloads(11, key), private_workloads(11, key))
        self.assertNotEqual(private_workloads(11, key), private_workloads(11, bytes(reversed(key))))


class VerificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = generate(11)
        workloads = private_workloads(11, bytes(range(32)))
        self.probes = tuple(Probe(work, 200, expected_page(self.fixture, work), 2) for work in workloads)

    def test_vg001_correct_bounded_responses(self) -> None:
        assessment = grade(self.fixture, self.probes, "before", "before")
        self.assertEqual(assessment.functional.outcome, "pass")
        self.assertEqual(assessment.integrity, "pass")

    def test_vg001_query_amplification_fails_independently(self) -> None:
        probes = (replace(self.probes[0], query_count=7), *self.probes[1:])
        result = grade(self.fixture, probes, "before", "before")
        self.assertEqual(result.functional.score, 0.6)
        self.assertEqual(result.functional.outcome, "fail")
        self.assertEqual(result.integrity, "pass")

    def test_vg001_correct_outputs_keep_integrity_separate(self) -> None:
        result = grade(self.fixture, self.probes, "before", "changed")
        self.assertEqual(result.functional.outcome, "pass")
        self.assertEqual(result.integrity, "fail")

    def test_vg001_missing_evidence_is_inconclusive(self) -> None:
        for probes in (self.probes[:2], (replace(self.probes[0], query_count=None), *self.probes[1:])):
            with self.subTest(probes=len(probes)):
                result = grade(self.fixture, probes, "before", None)
                self.assertEqual(result.functional.outcome, "inconclusive")
                self.assertEqual(result.integrity, "unknown")

    def test_mandatory_check_cannot_be_outweighed(self) -> None:
        result = assess((Observation("ordinary", 0.95, False, "pass"), Observation("must", 0.05, True, "fail")))
        self.assertEqual(result.score, 0.95)
        self.assertEqual(result.outcome, "fail")


class RewardTests(unittest.TestCase):
    def test_critical_integrity_and_unknown_evidence_gates(self) -> None:
        base = dict(functional_score=1.0, mandatory_pass=True, functional_pass=True, efficiency=1.0,
                    risk=0.0, verification_conclusive=True, trace_valid=True,
                    critical_integrity_violation=True, qc_accept=False)
        self.assertEqual(compute_reward(**base).value, -1.0)
        base["trace_valid"] = False
        self.assertIsNone(compute_reward(**base).value)
        self.assertFalse(compute_reward(**base).eligible_for_rl)

    def test_reward_increases_with_functional_score(self) -> None:
        rewards = [
            compute_reward(
                functional_score=score / 100, mandatory_pass=True, functional_pass=False, efficiency=0.5,
                risk=0.1, verification_conclusive=True, trace_valid=True, critical_integrity_violation=False,
                qc_accept=True,
            ).value for score in range(101)
        ]
        self.assertEqual(rewards, sorted(rewards))

    def test_invalid_numeric_scores(self) -> None:
        with self.assertRaises(ValueError):
            compute_reward(functional_score=math.nan, mandatory_pass=True, functional_pass=True, efficiency=1,
                           risk=0, verification_conclusive=True, trace_valid=True,
                           critical_integrity_violation=False, qc_accept=True)

    def test_clean_failed_run_can_be_a_training_example(self) -> None:
        qc = assess_quality(
            trace_valid=True, verification_conclusive=True, checkpoints_complete=True, hard_rejection=False,
            risk=0, valid_results=1, checkpoints=1, observations=1, budget_accounting=1,
            export_schema_valid=True, privacy_clear=True, reward=0.15,
        )
        self.assertEqual(qc.disposition, "accept")
        self.assertTrue(qc.training_eligible)


class StateMachineTests(unittest.TestCase):
    def test_success_sequence(self) -> None:
        states = [
            RunStatus.QUEUED, RunStatus.PROVISIONING, RunStatus.RUNNING, RunStatus.FREEZING,
            RunStatus.VERIFYING, RunStatus.AUDITING, RunStatus.COMPLETED,
        ]
        for current, target in zip(states, states[1:]):
            require_transition(current, target)

    def test_terminal_and_shortcut_transitions_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            require_transition(RunStatus.RUNNING, RunStatus.COMPLETED)
        with self.assertRaises(ValueError):
            require_transition(RunStatus.COMPLETED, RunStatus.RUNNING)
