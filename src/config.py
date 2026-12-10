"""Camera configuration (YAML) shared by the CLI, the tracker and the counter.

Example (`config/cameras/cam1.yaml`):

    camera_id: 1
    nom: "SR-22 WB @ City Dr"
    troncon: "SR-22 Westbound - Orange, CA"
    latitude: 33.7866
    longitude: -117.8506
    start_time: "2026-12-10 14:00:00"
    line: [[0.0, 0.45], [1.0, 0.45]]
    direction: both
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml


@dataclass
class CameraConfig:
    camera_id: int
    nom: str
    troncon: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    start_time: str = "2026-12-10 14:00:00"
    line: list = field(default_factory=lambda: [[0.0, 0.45], [1.0, 0.45]])
    direction: str = "both"
    nb_lignes: int = 1

    @classmethod
    def load(cls, path: str | Path) -> "CameraConfig":
        data = yaml.safe_load(Path(path).read_text())
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})

    def save(self, path: str | Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(yaml.safe_dump(self.__dict__, sort_keys=False, allow_unicode=True))
