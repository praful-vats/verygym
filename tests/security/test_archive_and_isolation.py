import io
import tarfile
import unittest

from orchestrator.sandbox.isolation import check_daemon
from orchestrator.sandbox.safe_archive import read_single_file, single_file_archive


class ArchiveTests(unittest.TestCase):
    def test_single_member_round_trip(self) -> None:
        data = b"application source"
        self.assertEqual(read_single_file(single_file_archive("main.py", data), "main.py", 32), data)

    def test_single_member_limit(self) -> None:
        with self.assertRaises(ValueError):
            read_single_file(single_file_archive("main.py", b"x" * 64), "main.py", 32)

    def test_archive_rejects_symbolic_link_and_unexpected_paths(self) -> None:
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            entry = tarfile.TarInfo("main.py")
            entry.type = tarfile.SYMTYPE
            entry.linkname = "another.py"
            archive.addfile(entry)
        with self.assertRaises(ValueError):
            read_single_file(buffer.getvalue(), "main.py", 32)
        with self.assertRaises(ValueError):
            single_file_archive("subdir/other.py", b"source")

    def test_archive_rejects_second_member(self) -> None:
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            for name in ("main.py", "other.py"):
                entry = tarfile.TarInfo(name)
                entry.size = 1
                archive.addfile(entry, io.BytesIO(b"x"))
        with self.assertRaises(ValueError):
            read_single_file(buffer.getvalue(), "main.py", 32)


class DaemonPolicyTests(unittest.TestCase):
    def test_rejects_missing_runtime_information(self) -> None:
        report = check_daemon({"OSType": "linux", "CgroupVersion": "1", "SecurityOptions": []})
        self.assertIn("cgroup_v2", report.missing)
        self.assertIn("apparmor", report.missing)
        self.assertIn("memory_limit", report.missing)
