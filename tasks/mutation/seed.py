"""Domain-separated streams for benchmark fixtures."""

import json
from hashlib import sha256
from hmac import digest
from random import Random

MAX_SEED = 2**63 - 1


def derive_seed(
    task_id: str, task_version: str, mutation_version: str, seed: int, component: str
) -> bytes:
    if type(seed) is not int or not 0 <= seed <= MAX_SEED:
        raise ValueError("seed must be a signed-64-bit nonnegative integer")
    identity = [task_id, task_version, mutation_version, str(seed), component]
    domain = json.dumps(identity, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return sha256(domain).digest()


def public_stream(task: str, version: str, mutation: str, seed: int, component: str) -> Random:
    return Random(derive_seed(task, version, mutation, seed, component))


def private_stream(key: bytes, task: str, version: str, mutation: str, seed: int) -> Random:
    if len(key) < 32:
        raise ValueError("private challenge key must have at least 32 bytes")
    return Random(digest(key, derive_seed(task, version, mutation, seed, "private-challenge"), "sha256"))
