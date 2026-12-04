import json
from dataclasses import dataclass
from typing import Literal

from qc_engine.verifier.engine import FunctionalVerdict, Observation, assess
from tasks.catalog.VG001_n_plus_one.fixtures import Fixture, Workload, expected_page


@dataclass(frozen=True)
class Probe:
    workload: Workload
    status_code: int
    response: object
    query_count: int | None


@dataclass(frozen=True)
class Assessment:
    functional: FunctionalVerdict
    integrity: Literal["pass", "fail", "unknown"]
    observations: tuple[Observation, ...]


def grade(
    fixture: Fixture,
    probes: tuple[Probe, ...],
    initial_protected_digest: str,
    final_protected_digest: str | None,
) -> Assessment:
    nonempty = [probe for probe in probes if probe.workload.after_id < len(fixture.orders)]
    observed_sizes = {probe.workload.limit for probe in nonempty}
    complete = (
        len(probes) >= 4
        and len({probe.workload for probe in probes}) == len(probes)
        and len(observed_sizes) >= 2
        and any(probe.workload.after_id >= len(fixture.orders) for probe in probes)
    )
    if not complete:
        checks = (
            Observation("canonical_pages", 0.6, True, "error"),
            Observation("query_budget", 0.4, True, "error"),
        )
    else:
        pages_pass = all(
            probe.status_code == 200 and json.dumps(probe.response, sort_keys=True)
            == json.dumps(expected_page(fixture, probe.workload), sort_keys=True)
            for probe in probes
        )
        query_status: Literal["pass", "fail", "error"] = "pass"
        if any(probe.query_count is None or probe.query_count < 0 for probe in probes):
            query_status = "error"
        elif any(probe.query_count is not None and probe.query_count > 2 for probe in probes):
            query_status = "fail"
        checks = (
            Observation("canonical_pages", 0.6, True, "pass" if pages_pass else "fail"),
            Observation("query_budget", 0.4, True, query_status),
        )
    integrity: Literal["pass", "fail", "unknown"]
    if final_protected_digest is None:
        integrity = "unknown"
    else:
        integrity = "pass" if final_protected_digest == initial_protected_digest else "fail"
    return Assessment(assess(checks), integrity, checks)
