from dataclasses import dataclass
from typing import Any

UID = 65532
MEMORY_BYTES = 512 * 1024**2
TMPFS_LIMIT = 64 * 1024**2
WORKSPACE_LIMIT = 128 * 1024**2
PIDS_LIMIT = 128
CPU = 1_000_000_000


@dataclass(frozen=True)
class IsolationReport:
    os_type: str
    cgroup_version: str
    security_options: tuple[str, ...]
    missing: tuple[str, ...]


def check_daemon(info: dict[str, Any]) -> IsolationReport:
    options = tuple(str(option) for option in info.get("SecurityOptions", []))
    os_type = str(info.get("OSType", ""))
    cgroup_version = str(info.get("CgroupVersion", ""))
    missing = [
        label for label, ready in {
            "linux": os_type == "linux",
            "cgroup_v2": cgroup_version == "2",
            "seccomp": any("name=seccomp" in option for option in options),
            "apparmor": any("name=apparmor" in option for option in options),
            "memory_limit": info.get("MemoryLimit"),
            "swap_limit": info.get("SwapLimit"),
            "cpu_quota": info.get("CpuCfsQuota"),
            "pid_limit": info.get("PidsLimit"),
        }.items() if not ready
    ]
    return IsolationReport(os_type, cgroup_version, options, tuple(missing))


def assert_container(container: dict[str, Any], expected_network: str, apparmor: str) -> None:
    config = container["Config"]
    host = container["HostConfig"]
    mounts = container.get("Mounts", [])
    if (
        config["User"] != f"{UID}:{UID}" or host["Privileged"] or not host["ReadonlyRootfs"]
        or host["NetworkMode"] != expected_network or host.get("PidMode") or host.get("IpcMode") == "host"
        or host.get("Binds") or host.get("Devices") or host.get("PortBindings")
        or host["Memory"] != MEMORY_BYTES or host["MemorySwap"] != MEMORY_BYTES
        or host["NanoCpus"] != CPU or host["PidsLimit"] != PIDS_LIMIT
        or "ALL" not in {cap.upper() for cap in host.get("CapDrop", [])}
        or "no-new-privileges:true" not in host.get("SecurityOpt", [])
        or container.get("AppArmorProfile") != apparmor
        or any(mount.get("Type") != "tmpfs" for mount in mounts)
    ):
        raise RuntimeError("effective container configuration violates isolation policy")
