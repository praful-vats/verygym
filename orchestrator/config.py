import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    redis_url: str
    broker_url: str
    catalog_token: str
    artifact_directory: Path

    @classmethod
    def load(cls) -> "Settings":
        broker_url = os.environ["VERIGYM_BROKER_URL"].rstrip("/")
        return cls(os.environ["VERIGYM_REDIS_URL"], broker_url, os.environ["VERIGYM_CATALOG_TOKEN"],
                   Path(os.environ.get("VERIGYM_ARTIFACT_DIRECTORY", ".verigym/artifacts")))
