import os
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from contracts.common import ArtifactRef


class ArtifactStore:
    def __init__(self, directory: Path, max_bytes: int = 128 * 1024 * 1024) -> None:
        self.directory = directory.resolve()
        self.max_bytes = max_bytes

    def path(self, digest: str) -> Path:
        if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            raise ValueError("invalid artifact digest")
        return self.directory / digest[:2] / digest

    def put(self, data: bytes, media_type: str) -> ArtifactRef:
        if len(data) > self.max_bytes:
            raise ValueError("artifact exceeds size limit")
        digest = sha256(data).hexdigest()
        target = self.path(digest)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp_path = None
        try:
            with NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
                temp_path = Path(temporary.name)
                temporary.write(data)
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temp_path, target)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
        return ArtifactRef(
            sha256=digest,
            size_bytes=len(data),
            media_type=media_type,
            storage_key=target.relative_to(self.directory).as_posix(),
        )

    def verified_path(self, digest: str) -> Path:
        target = self.path(digest)
        with target.open("rb") as source:
            if file_digest(source, "sha256").hexdigest() != digest:
                raise ValueError("artifact hash mismatch")
        return target
