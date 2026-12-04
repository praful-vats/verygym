"""Exercise the real API and require a verified four-tool reference run."""

import os
import time
from uuid import uuid4

import httpx


def main() -> None:
    root = os.environ.get("VERIGYM_API_URL", "http://127.0.0.1:8400").rstrip("/")
    with httpx.Client(base_url=f"{root}/api/v1", headers={
        "Authorization": f"Bearer {os.environ['VERIGYM_API_TOKEN']}",
    }, timeout=10, trust_env=False) as api:
        instance = api.post("/tasks/VG001/instances", json={"seed": 11}).raise_for_status().json()
        run = api.post("/runs", params={"project_id": os.environ["VERIGYM_PROJECT_ID"]}, json={
            "instance_id": instance["instance_id"], "idempotency_key": str(uuid4()),
            "model": {"provider": "reference", "model_id": "vg001-selectin-v1"},
        }).raise_for_status().json()["run_id"]
        print(f"Queued {run}", flush=True)
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            result = api.get(f"/runs/{run}").raise_for_status().json()
            if result["status"] in {"failed", "timed_out", "cancelled"}:
                raise RuntimeError(result)
            if result["status"] == "completed":
                events = api.get(f"/runs/{run}/events").raise_for_status().json()
                tools = [item["payload"]["tool"] for item in events if item["event_type"] == "TOOL_COMPLETED"]
                if (result["functional_outcome"], result["integrity_outcome"],
                    result["cleanup_status"]) != ("pass", "pass", "complete"):
                    raise RuntimeError(result)
                if tools != ["bash", "sql_query", "http_request", "file_edit"]:
                    raise RuntimeError(tools)
                print(result)
                return
            time.sleep(2)
    raise TimeoutError(f"Reference run {run} did not complete")


if __name__ == "__main__":
    main()
