"""Vehicle detection + tracking.

YOLO detects, ByteTrack keeps an identity across frames. The identity is what makes the
counting reliable: a vehicle is counted once when its track crosses the line, instead of
being counted on every frame it appears in.

5 frames per second is the minimum: below that, ByteTrack loses most tracks and the measured
flow drops by half (measured on the test video: 97 crossings/min at 5 fps, 45 at 2.5 fps).
"""
from dataclasses import dataclass
from typing import Optional

COCO_VEHICLES = {2: "voiture", 3: "moto", 5: "bus", 7: "camion"}
DEFAULT_CLASSES = (2, 7)          # car, truck (the two classes present in the project scope)


@dataclass
class Detection:
    track_id: Optional[int]
    classe: str
    confidence: float
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def centre(self) -> tuple[float, float]:
        return (self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2


class VehicleTracker:
    def __init__(self, model_path: str = "yolov8n.pt", imgsz: int = 640,
                 conf: float = 0.30, classes=DEFAULT_CLASSES):
        from ultralytics import YOLO   # imported here: the DB/anomaly modules do not need torch

        self.model = YOLO(model_path)
        self.imgsz = int(imgsz)
        self.conf = float(conf)
        self.classes = list(classes)

    def track(self, frame) -> list[Detection]:
        result = self.model.track(
            frame, persist=True, tracker="bytetrack.yaml",
            classes=self.classes, conf=self.conf, imgsz=self.imgsz, verbose=False,
        )[0]
        out: list[Detection] = []
        if result.boxes is None:
            return out
        ids = result.boxes.id.tolist() if result.boxes.id is not None else [None] * len(result.boxes)
        for track_id, cls, conf, box in zip(ids, result.boxes.cls.tolist(),
                                            result.boxes.conf.tolist(),
                                            result.boxes.xyxy.tolist()):
            out.append(Detection(
                track_id=int(track_id) if track_id is not None else None,
                classe=COCO_VEHICLES.get(int(cls), "autre"),
                confidence=float(conf),
                x1=box[0], y1=box[1], x2=box[2], y2=box[3],
            ))
        return out
