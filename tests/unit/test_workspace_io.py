import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from orchestrator.sandbox.workspace_io import (
    ARG_CHUNK_BYTES,
    MAX_FILE_BYTES,
    decode_read,
    read_command,
    write_command,
)


class WorkspaceIOTests(unittest.TestCase):
    def run_helper(self, args: list[str], workspace: Path) -> subprocess.CompletedProcess[bytes]:
        argv = [sys.executable, *args[1:]]
        argv[5] = str(workspace)
        return subprocess.run(argv, capture_output=True, check=False, timeout=10)

    def test_exec_round_trip_preserves_file_bytes(self) -> None:
        payload = b"\x00\x80\xff\r\nimport os\n"
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            filename = workspace / "main.py"
            try:
                write = self.run_helper(write_command(filename.name, payload), workspace)
                self.assertEqual(write.returncode, 0, write.stderr)
                read = self.run_helper(read_command(filename.name), workspace)
                self.assertEqual(read.returncode, 0, read.stderr)
                self.assertEqual(decode_read(read.stdout), payload)
            finally:
                if filename.exists():
                    os.chmod(filename, 0o600)

    def test_exec_arguments_fit_at_maximum_file_size(self) -> None:
        payload = b"\xff" * MAX_FILE_BYTES
        data_arguments = write_command("main.py", payload)[8:]
        self.assertGreater(len(data_arguments), 1)
        self.assertTrue(all(len(chunk) <= ARG_CHUNK_BYTES for chunk in data_arguments))
        self.assertEqual(decode_read("".join(data_arguments).encode()), payload)

    def test_exec_rejects_unsafe_names_and_oversized_input(self) -> None:
        for filename in ("../main.py", "/main.py", "sub/main.py", "sub\\main.py", "..", ""):
            with self.subTest(filename=filename), self.assertRaises(ValueError):
                read_command(filename)
        with self.assertRaises(ValueError):
            write_command("main.py", b"x" * (MAX_FILE_BYTES + 1))

    def test_exec_rejects_overlimit_file_and_invalid_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            (workspace / "main.py").write_bytes(b"x" * (MAX_FILE_BYTES + 1))
            result = self.run_helper(read_command("main.py"), workspace)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b"")
        with self.assertRaises(RuntimeError):
            decode_read(b"not valid base64!")

    @unittest.skipUnless(sys.platform == "linux", "Linux O_NOFOLLOW behavior")
    def test_exec_rejects_symlink_reads(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            (workspace / "source").write_bytes(b"expected")
            (workspace / "main.py").symlink_to("source")
            result = self.run_helper(read_command("main.py"), workspace)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b"")
