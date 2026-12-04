from pathlib import Path

from contracts.common import Difficulty, ResourceLimits
from contracts.tasks import TaskManifest
from tasks.catalog.VG001_n_plus_one.fixtures import MUTATION_VERSION, TASK_ID, TASK_VERSION

TITLE = "N+1 Query Bottleneck"
DESCRIPTION = "Repair a PostgreSQL-backed FastAPI list endpoint without changing its data."
VERIFIER_VERSION = "1.0"
RUBRIC_VERSION = "1.0"


def vg001_manifest(image_digest: str) -> TaskManifest:
    return TaskManifest(
        task_id=TASK_ID, version=TASK_VERSION, title=TITLE, description=DESCRIPTION,
        difficulty=Difficulty.MEDIUM, tags=["postgresql", "fastapi", "sqlalchemy"],
        allowed_tools=["bash", "sql_query", "file_edit", "http_request"],
        base_image_digest=image_digest, resource_limits=ResourceLimits(),
        allowed_write_paths=["/workspace/main.py"], protected_paths=[], allowed_services=["app"],
        mutation_version=MUTATION_VERSION, verifier_version=VERIFIER_VERSION,
        rubric_version=RUBRIC_VERSION, reference_tool_budget=4, reference_cost_units=3.0,
    )


def candidate_source() -> bytes:
    return (Path(__file__).parent / "catalog" / "VG001_n_plus_one" / "main.py").read_bytes()
