import io
import tarfile
from pathlib import PurePosixPath


def single_file_archive(filename: str, content: bytes) -> bytes:
    if PurePosixPath(filename).name != filename or filename in {"", ".", ".."}:
        raise ValueError("invalid archive filename")
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        item = tarfile.TarInfo(filename)
        item.size = len(content)
        item.mode = 0o444
        item.uid = item.gid = 65532
        archive.addfile(item, io.BytesIO(content))
    return buffer.getvalue()


def read_single_file(archive_bytes: bytes, filename: str, max_bytes: int) -> bytes:
    if len(archive_bytes) > max_bytes + 10240:
        raise ValueError("archive exceeds limit")
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:") as archive:
        member = archive.next()
        if member is None or member.name != filename or not member.isfile() or member.size > max_bytes:
            raise ValueError("unexpected archive member")
        source = archive.extractfile(member)
        if source is None:
            raise ValueError("archive member unavailable")
        with source:
            data = source.read(max_bytes + 1)
        if len(data) != member.size or archive.next() is not None:
            raise ValueError("archive contents do not match a single bounded file")
        return data
