"""Transfer bounded files using the container's writable workspace mount."""

import re
from base64 import b64decode, b64encode
from binascii import Error as Base64Error

MAX_FILE_BYTES = 128 * 1024
# Linux limits each exec argument independently of the total command size.
ARG_CHUNK_BYTES = 32 * 1024
WORKSPACE = "/workspace"

_WRITE = """
import base64
import os
import sys
import tempfile

workspace, name, limit = sys.argv[1:4]
payload = base64.b64decode("".join(sys.argv[4:]), validate=True)
if len(payload) > int(limit):
    raise ValueError("workspace file exceeds limit")
fd, temporary = tempfile.mkstemp(dir=workspace)
try:
    with os.fdopen(fd, "wb") as target:
        target.write(payload)
    os.chmod(temporary, 0o444)
    os.replace(temporary, os.path.join(workspace, name))
finally:
    if os.path.exists(temporary):
        os.unlink(temporary)
"""

_READ = """
import base64
import os
import stat
import sys

workspace, name, limit = sys.argv[1:4]
maximum = int(limit)
flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
if hasattr(os, "O_NOFOLLOW"):
    flags |= os.O_NOFOLLOW | os.O_NONBLOCK
else:
    # The production runner uses Linux. Allow local tests on Windows.
    if os.path.islink(os.path.join(workspace, name)):
        raise ValueError("workspace file is a link")
fd = os.open(os.path.join(workspace, name), flags)
with os.fdopen(fd, "rb") as source:
    metadata = os.fstat(source.fileno())
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > maximum:
        raise ValueError("workspace file is not a bounded regular file")
    payload = source.read(maximum + 1)
if len(payload) > maximum:
    raise ValueError("workspace file exceeds limit")
sys.stdout.buffer.write(base64.b64encode(payload))
"""


def _command(script: str, name: str) -> list[str]:
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name) is None:
        raise ValueError("workspace filename must be a basename")
    return ["python", "-I", "-S", "-c", script, WORKSPACE, name, str(MAX_FILE_BYTES)]


def write_command(name: str, source: bytes) -> list[str]:
    if len(source) > MAX_FILE_BYTES:
        raise ValueError("workspace file exceeds limit")
    encoded = b64encode(source).decode("ascii")
    return [
        *_command(_WRITE, name),
        *(encoded[start:start + ARG_CHUNK_BYTES] for start in range(0, len(encoded), ARG_CHUNK_BYTES)),
    ]


def read_command(name: str) -> list[str]:
    return _command(_READ, name)


def decode_read(encoded: bytes) -> bytes:
    if len(encoded) > 4 * ((MAX_FILE_BYTES + 2) // 3):
        raise RuntimeError("workspace file exceeds limit")
    try:
        payload = b64decode(encoded, validate=True)
    except Base64Error as exc:
        raise RuntimeError("invalid workspace transfer encoding") from exc
    if len(payload) > MAX_FILE_BYTES:
        raise RuntimeError("workspace file exceeds limit")
    return payload
