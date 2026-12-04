from collections.abc import Iterable, Mapping
from hashlib import sha256
from hmac import compare_digest
from typing import Any

import rfc8785

GENESIS = "0" * 64


def canonical_json(value: Any) -> bytes:
    return rfc8785.dumps(value)


def canonical_hash(value: Any) -> str:
    return sha256(canonical_json(value)).hexdigest()


def seal_event(event: Mapping[str, Any]) -> dict[str, Any]:
    payload = {key: value for key, value in event.items() if key != "event_hash"}
    return {**payload, "event_hash": canonical_hash(payload)}


def validate_chain(events: Iterable[Mapping[str, Any]], *, run_id: str, root: str) -> bool:
    previous = GENESIS
    count = 0
    try:
        for index, event in enumerate(events):
            if event["run_id"] != run_id or type(event["sequence"]) is not int or event["sequence"] != index:
                return False
            if event["previous_event_hash"] != previous or not compare_digest(
                event["event_hash"], seal_event(event)["event_hash"]
            ):
                return False
            previous = event["event_hash"]
            count += 1
        return count > 0 and compare_digest(previous, root)
    except (KeyError, TypeError, ValueError):
        return False
