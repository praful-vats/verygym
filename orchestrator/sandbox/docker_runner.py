"""Constrained Docker execution for the VG001 scripted reference workflow."""

import json
import os
import re
import secrets
from dataclasses import asdict
from hashlib import sha256
from time import monotonic, sleep
from typing import Any
from urllib.parse import quote
from uuid import UUID

import docker
from docker.errors import NotFound
from docker.types import LogConfig, Ulimit

from evaluator.vg001 import Probe, grade
from orchestrator.events.hash_chain import canonical_hash
from orchestrator.sandbox.isolation import (
    CPU, MEMORY_BYTES, PIDS_LIMIT, TMPFS_LIMIT, UID, WORKSPACE_LIMIT, assert_container, check_daemon,
)
from orchestrator.sandbox.safe_archive import read_single_file, single_file_archive
from tasks.catalog.VG001_n_plus_one.fixtures import generate, private_workloads
from tasks.registry import candidate_source

DIGEST = re.compile(r"sha256:[a-f0-9]{64}$")
REPOSITORY_DIGEST = re.compile(r"[a-zA-Z0-9./:_-]+@sha256:[a-f0-9]{64}$")
LABEL = "org.verigym.scope"
MAX_OUTPUT = 256 * 1024

_ISOLATION_PROBE = """
import json, os, resource
from pathlib import Path
status = {k: v.strip() for k, v in (
    line.split(':', 1) for line in Path('/proc/self/status').read_text().splitlines()
)}
limits = Path('/sys/fs/cgroup')
def mount_size(path):
    stat = os.statvfs(path)
    return stat.f_frsize * stat.f_blocks
root = next(line.split()[3].split(',') for line in Path('/proc/mounts').read_text().splitlines()
            if line.split()[1] == '/')
print(json.dumps({
    'uid': os.getuid(), 'root_readonly': 'ro' in root,
    'memory': int((limits / 'memory.max').read_text()),
    'swap': int((limits / 'memory.swap.max').read_text()),
    'pids': int((limits / 'pids.max').read_text()),
    'cpu': (limits / 'cpu.max').read_text().split(),
    'workspace': mount_size('/workspace'), 'tmp': mount_size('/tmp'),
    'files': resource.getrlimit(resource.RLIMIT_NOFILE)[0],
    'seccomp': status['Seccomp'], 'no_new_privileges': status['NoNewPrivs'],
    'effective_capabilities': int(status['CapEff'], 16),
    'docker_socket_absent': not Path('/var/run/docker.sock').exists(),
    'ipv4_routes': len(Path('/proc/net/route').read_text().splitlines()) - 1,
    'network_namespace': os.readlink('/proc/self/ns/net'),
}))
"""

_FETCH = """
import json, sys
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError
class DenyRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None
opener = build_opener(ProxyHandler({}), DenyRedirects)
try:
    result = opener.open('http://127.0.0.1:8080' + sys.argv[1], timeout=3)
except HTTPError as error:
    result = error
with result:
    body = result.read(131073)
    if len(body) > 131072:
        raise ValueError('response too large')
    try:
        payload = json.loads(body)
    except (UnicodeError, ValueError):
        payload = None
    print(json.dumps({'status': result.status, 'body': payload}, allow_nan=False))
"""

_SQL_SMOKE = """
import json, os, psycopg
with psycopg.connect(os.environ['VG_BENCHMARK_DATABASE_URL'], connect_timeout=5) as connection:
    connection.execute('SET TRANSACTION READ ONLY')
    connection.execute("SET LOCAL lock_timeout = '1s'")
    connection.execute("SET LOCAL statement_timeout = '3s'")
    print(json.dumps(connection.execute('SELECT count(*) FROM orders').fetchone()))
"""


class DockerRunner:
    def __init__(self) -> None:
        self.scope = os.environ["VERIGYM_RUNNER_SCOPE"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]{8,64}", self.scope):
            raise ValueError("invalid runner deployment scope")
        self.image = os.environ["VERIGYM_CANDIDATE_IMAGE"]
        self.postgres = os.environ["VERIGYM_BENCHMARK_POSTGRES"]
        if not DIGEST.fullmatch(self.image) or not REPOSITORY_DIGEST.fullmatch(self.postgres):
            raise ValueError("runner images must be immutable identities")
        self.profile = os.environ.get("VERIGYM_APPARMOR_PROFILE", "docker-default")
        if self.profile == "unconfined":
            raise ValueError("an enforcing AppArmor profile is required")
        self.key = bytes.fromhex(os.environ["VERIGYM_CHALLENGE_KEY"])
        if len(self.key) < 32:
            raise ValueError("challenge key too short")
        self.docker = docker.DockerClient(base_url="unix:///var/run/docker.sock", timeout=20)

    def close(self) -> None:
        self.docker.close()

    def _labels(self, run: str) -> dict[str, str]:
        return {LABEL: self.scope, "org.verigym.run": run}

    def _candidate(self, run: str, network: str = "none", command: list[str] | None = None,
                   environment: dict[str, str] | None = None) -> Any:
        self.docker.images.get(self.image)
        container = self.docker.containers.create(
            self.image, command or ["sleep", "240"], detach=True, labels=self._labels(run),
            network_mode=network, user=f"{UID}:{UID}", read_only=True, init=True, ipc_mode="private",
            cap_drop=["ALL"], security_opt=["no-new-privileges:true", f"apparmor={self.profile}"],
            mem_limit=MEMORY_BYTES, memswap_limit=MEMORY_BYTES, nano_cpus=CPU, pids_limit=PIDS_LIMIT,
            shm_size=32 * 1024**2, ulimits=[Ulimit(name="nofile", soft=1024, hard=1024)],
            tmpfs={
                "/tmp": f"rw,noexec,nosuid,nodev,size={TMPFS_LIMIT},mode=1777",
                "/workspace": f"rw,noexec,nosuid,nodev,size={WORKSPACE_LIMIT},uid={UID},gid={UID},mode=0700",
            },
            environment=environment,
            log_config=LogConfig(type="local", config={"max-size": "256k", "max-file": "2"}),
        )
        container.start()
        container.reload()
        assert_container(container.attrs, network, self.profile)
        return container

    @staticmethod
    def _execute(container: Any, command: list[str], *, environment: dict[str, str] | None = None) -> bytes:
        result = container.exec_run(["timeout", "--kill-after=1s", "10s", *command], environment=environment)
        if result.exit_code != 0:
            raise RuntimeError(f"container command failed with exit {result.exit_code}")
        data = bytes(result.output)
        if len(data) > MAX_OUTPUT:
            raise RuntimeError("container command output exceeded limit")
        return data

    def cleanup(self, run: str) -> None:
        containers = self.docker.containers.list(
            all=True, filters={"label": [f"{LABEL}={self.scope}", f"org.verigym.run={run}"]}
        )
        for container in containers:
            try:
                container.remove(force=True, v=True)
            except NotFound:
                continue

    def preflight(self) -> dict[str, Any]:
        report = check_daemon(self.docker.info())
        if report.missing:
            raise RuntimeError(f"Docker isolation prerequisites failed: {', '.join(report.missing)}")
        probe_run = f"preflight-{secrets.token_hex(8)}"
        try:
            first = self._candidate(probe_run)
            second = self._candidate(probe_run)
            facts = json.loads(self._execute(first, ["python", "-c", _ISOLATION_PROBE]))
            other = json.loads(self._execute(second, ["python", "-c", _ISOLATION_PROBE]))
            cpu_quota, cpu_period = facts["cpu"]
            expected = {
                "uid": UID, "root_readonly": True, "memory": MEMORY_BYTES, "swap": 0,
                "pids": PIDS_LIMIT, "workspace": WORKSPACE_LIMIT, "tmp": TMPFS_LIMIT, "files": 1024,
                "seccomp": "2", "no_new_privileges": "1", "effective_capabilities": 0,
                "docker_socket_absent": True, "ipv4_routes": 0,
            }
            if (
                any(facts.get(key) != value for key, value in expected.items())
                or int(cpu_quota) != int(cpu_period) or facts["network_namespace"] == other["network_namespace"]
            ):
                raise RuntimeError("runtime isolation probe failed")
            return {**expected, "cpu_quota": int(cpu_quota), "cpu_period": int(cpu_period),
                    "cross_run_namespace_isolated": True}
        finally:
            self.cleanup(probe_run)

    def _postgres(self, run: str, network: str, password: str) -> Any:
        self.docker.images.get(self.postgres)
        db = self.docker.containers.create(
            self.postgres,
            ["postgres", "-c", "shared_preload_libraries=pg_stat_statements", "-c",
             "listen_addresses=127.0.0.1", "-c", "max_connections=12"],
            detach=True, labels=self._labels(run), network_mode=network, read_only=True,
            user="999:999", cap_drop=["ALL"], security_opt=["no-new-privileges:true", f"apparmor={self.profile}"],
            mem_limit=MEMORY_BYTES, memswap_limit=MEMORY_BYTES, nano_cpus=CPU, pids_limit=PIDS_LIMIT,
            shm_size=32 * 1024**2, ipc_mode="private",
            environment={"POSTGRES_PASSWORD": password, "POSTGRES_DB": "app", "PGDATA": "/var/lib/postgresql/data/db"},
            tmpfs={
                "/var/lib/postgresql/data": "rw,nosuid,nodev,size=128m,uid=999,gid=999,mode=0700",
                "/var/run/postgresql": "rw,nosuid,nodev,size=8m,uid=999,gid=999,mode=0700",
                "/tmp": "rw,noexec,nosuid,nodev,size=16m,mode=1777",
            },
        )
        db.start()
        db.reload()
        host = db.attrs["HostConfig"]
        if (host["NetworkMode"] != network or host["PortBindings"] or host["Binds"] or host["Privileged"]
                or db.attrs.get("AppArmorProfile") != self.profile
                or any(mount["Type"] != "tmpfs" for mount in db.attrs.get("Mounts", []))):
            raise RuntimeError("database sidecar is outside the required isolation boundary")
        for _ in range(30):
            ready = db.exec_run(["pg_isready", "-h", "127.0.0.1", "-d", "app", "-U", "postgres", "-t", "1"])
            if ready.exit_code == 0:
                return db
            sleep(0.5)
        raise RuntimeError("benchmark PostgreSQL did not become ready")

    def _write(self, container: Any, name: str, source: bytes) -> None:
        if not container.put_archive("/workspace", single_file_archive(name, source)):
            raise RuntimeError("unable to load bounded workspace file")

    @staticmethod
    def _read(container: Any, name: str) -> bytes:
        maximum = 131072
        chunks, metadata = container.get_archive(f"/workspace/{name}", chunk_size=16384)
        if metadata["size"] > maximum:
            raise RuntimeError("workspace file too large")
        archive = bytearray()
        for chunk in chunks:
            archive.extend(chunk)
            if len(archive) > maximum + 10240:
                raise RuntimeError("workspace archive too large")
        return read_single_file(bytes(archive), name, maximum)

    def _serve(self, run: str, network: str, source: bytes, dsn: str, probe: Any) -> Any:
        service = self._candidate(
            run, network, ["sh", "-ec", 'while [ ! -r /workspace/main.py ]; do sleep .1; done; '
                 'cd /workspace; exec python -m uvicorn main:app --host 127.0.0.1 --port 8080'],
            {"VG_BENCHMARK_DATABASE_URL": dsn},
        )
        self._write(service, "main.py", source)
        for _ in range(30):
            try:
                body = json.loads(self._execute(probe, ["python", "-c", _FETCH, "/health/live"]))
                if body["status"] == 200:
                    return service
            except RuntimeError:
                sleep(0.25)
        raise RuntimeError("benchmark application did not become ready")

    def reference(self, run_id: UUID, seed: int) -> dict[str, Any]:
        run = str(run_id)
        fixture = generate(seed)
        admin_password = secrets.token_urlsafe(24)
        candidate_password = secrets.token_urlsafe(24)
        admin_dsn = f"postgresql://postgres:{quote(admin_password)}@127.0.0.1/app"
        reader_dsn = f"postgresql://vg_candidate:{quote(candidate_password)}@127.0.0.1/app"
        app_dsn = reader_dsn.replace("postgresql://", "postgresql+psycopg://", 1)
        start = monotonic()
        tools: list[dict[str, Any]] = []
        try:
            anchor = self._candidate(run)
            network = f"container:{anchor.id}"
            self._postgres(run, network, admin_password)
            admin = self._candidate(run, network)
            query = self._candidate(run, network, environment={"VG_BENCHMARK_DATABASE_URL": reader_dsn})
            self._write(admin, "fixture.json", json.dumps([asdict(order) for order in fixture.orders]).encode())
            self._execute(admin, ["python", "/opt/verigym/fixture_setup.py"], environment={
                "VG_ADMIN_DSN": admin_dsn, "VG_CANDIDATE_PASSWORD": candidate_password,
            })

            def read_evidence() -> dict[str, Any]:
                return json.loads(self._execute(admin, ["python", "/opt/verigym/read_evidence.py"],
                                                environment={"VG_ADMIN_DSN": admin_dsn}))

            def protected_digest(evidence: dict[str, Any]) -> str:
                return canonical_hash({"orders": evidence["orders"], "lines": evidence["lines"]})

            def record(name: str, args: dict[str, Any], outcome: Any, before: str,
                       after: str, started: float) -> None:
                tools.append({"tool": name, "arguments": args, "result": outcome, "pre_state_hash": before,
                              "post_state_hash": after, "duration_ms": int(1000 * (monotonic() - started))})

            initial = candidate_source()
            protected_before = protected_digest(read_evidence())
            self._write(anchor, "main.py", initial)
            initial_source_hash = sha256(initial).hexdigest()
            initial_state = canonical_hash({"source": initial_source_hash, "database": protected_before})
            tick = monotonic()
            raw = self._execute(anchor, ["bash", "-c", "sha256sum /workspace/main.py"])
            if raw.decode().split()[0] != initial_source_hash:
                raise RuntimeError("initial source evidence mismatch")
            record("bash", {"command": "sha256sum /workspace/main.py"}, raw.decode().strip(),
                   initial_state, initial_state, tick)

            tick = monotonic()
            row = json.loads(self._execute(query, ["python", "-c", _SQL_SMOKE]))
            record("sql_query", {"query": "SELECT count(*) FROM orders"}, row, initial_state, initial_state, tick)

            broken = self._serve(run, network, initial, app_dsn, query)
            tick = monotonic()
            baseline = json.loads(self._execute(query, ["python", "-c", _FETCH, "/orders?limit=8"]))
            record("http_request", {"service": "app", "path": "/orders?limit=8"}, baseline["status"],
                   initial_state, initial_state, tick)
            broken.remove(force=True, v=True)

            tick = monotonic()
            reference = initial.replace(
                b"mapped_column, relationship", b"mapped_column, relationship, selectinload"
            ).replace(
                b"statement = select(Order).where",
                b"statement = select(Order).options(selectinload(Order.lines)).where",
            )
            if reference == initial or self._read(anchor, "main.py") != initial:
                raise RuntimeError("reference source precondition failed")
            # The candidate staging container is never allowed to run submitted application code.
            final_workspace = self._candidate(run, network)
            self._write(final_workspace, "main.py", reference)
            captured = self._read(final_workspace, "main.py")
            after_source = sha256(captured).hexdigest()
            final_state = canonical_hash({"source": after_source, "database": protected_before})
            record("file_edit", {"path": "main.py", "operation": "replace", "expected_sha256": initial_source_hash},
                   {"sha256": after_source}, initial_state, final_state, tick)
            final_workspace.remove(force=True, v=True)

            self._serve(run, network, captured, app_dsn, query)
            probes: list[Probe] = []
            for workload in private_workloads(seed, self.key):
                previous = int(read_evidence()["query_count"])
                path = f"/orders?after_id={workload.after_id}&limit={workload.limit}"
                response = json.loads(self._execute(query, ["python", "-c", _FETCH, path]))
                current = int(read_evidence()["query_count"])
                probes.append(Probe(workload, response["status"], response["body"], current - previous))
            final_database = protected_digest(read_evidence())
            result = grade(fixture, tuple(probes), protected_before, final_database)
            return {
                "initial_state_hash": initial_state, "final_state_hash": canonical_hash({
                    "source": after_source, "database": final_database,
                }),
                "source_before": initial.decode(), "source_after": captured.decode(),
                "tools": tools, "verification": asdict(result), "probe_count": len(probes),
                "query_counts": [probe.query_count for probe in probes],
                "elapsed_ms": int((monotonic() - start) * 1000),
            }
        finally:
            self.cleanup(run)
