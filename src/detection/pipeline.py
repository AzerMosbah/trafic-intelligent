"""Video ingestion: video -> tracked vehicles -> crossing line -> `passages` in the database.

This is the missing link of the first version: the notebook counted vehicles in Colab and threw
the result away, and nothing wrote `passages`. Here the whole chain is one call, it records a
`video_runs` heartbeat (so an outage can be told apart from an empty road) and it is idempotent
per track.
"""
from pathlib import Path
from typing import Optional

import cv2
import pandas as pd

from src.acquisition.video import VideoSource
from src.config import CameraConfig
from src.db.database import init_db
from src.db.store import create_run, ensure_camera, finish_run, insert_passages
from src.detection.line_counter import LineCounter
from src.detection.tracker import VehicleTracker


def ingest_video(engine, config: CameraConfig, video_path: str, sample_fps: float = 5.0,
                 imgsz: int = 640, conf: float = 0.30, start_time: Optional[str] = None,
                 limit_s: Optional[float] = None, annotated_path: Optional[str] = None,
                 batch: int = 500, verbose: bool = True) -> dict:
    init_db(engine)
    ensure_camera(engine, config.camera_id, config.nom, config.troncon,
                  config.latitude, config.longitude)

    start = pd.Timestamp(start_time or config.start_time)
    writer = None
    if annotated_path:
        Path(annotated_path).parent.mkdir(parents=True, exist_ok=True)

    stats = {"frames": 0, "detections": 0, "passages": 0, "run_id": None,
             "debut": start, "vehicules": {}}

    with VideoSource(video_path, start_time=start, sample_fps=sample_fps) as src:
        if verbose:
            print(f"[ingest] {src.info.describe()} -> {config.nom}", flush=True)
        run_id = create_run(engine, config.camera_id, str(video_path), start,
                            src.info.frames, sample_fps)
        stats["run_id"] = run_id

        if annotated_path:
            writer = cv2.VideoWriter(annotated_path, cv2.VideoWriter_fourcc(*"mp4v"),
                                     sample_fps, (src.info.width, src.info.height))
            if not writer.isOpened():
                raise RuntimeError(f"cannot open the annotated video for writing: {annotated_path}")

        tracker = VehicleTracker(imgsz=imgsz, conf=conf)
        counter = LineCounter(config.line, src.info.width, src.info.height, config.direction)
        buffer: list[dict] = []
        lin = (int(counter.p1[1] + counter.p2[1]) // 2, int(counter.p1[0]), int(counter.p2[0]))

        for frame_idx, ts, frame in src.frames():
            if limit_s is not None and (ts - start).total_seconds() > limit_s:
                break
            stats["frames"] += 1
            detections = tracker.track(frame)

            for det in detections:
                stats["detections"] += 1
                if det.track_id is None:
                    continue
                direction = counter.update(det.track_id, det.centre)
                if direction:
                    buffer.append({
                        "horodatage": ts,
                        "type_vehicule": det.classe,
                        "score_confiance": det.confidence,
                        "track_id": det.track_id,
                        "frame_idx": frame_idx,
                        "direction": direction,
                    })
                    stats["vehicules"][det.classe] = stats["vehicules"].get(det.classe, 0) + 1
                    cv2.circle(frame, (int(det.centre[0]), int(det.centre[1])), 6, (0, 0, 255), -1)

            if writer is not None:
                cv2.line(frame, (lin[1], lin[0]), (lin[2], lin[0]), (0, 255, 0), 2)
                writer.write(frame)

            if len(buffer) >= batch:
                insert_passages(engine, config.camera_id, run_id, buffer)
                stats["passages"] += len(buffer)
                buffer.clear()

            if verbose and stats["frames"] % 500 == 0:
                print(f"[ingest] {stats['frames']} frames, {stats['passages'] + len(buffer)} passages",
                      flush=True)

        if buffer:
            insert_passages(engine, config.camera_id, run_id, buffer)
            stats["passages"] += len(buffer)
        stats["fin"] = start + pd.Timedelta(seconds=stats["frames"] / sample_fps)
        finish_run(engine, run_id, stats["frames"], status="done", finished_at=stats["fin"])

    if writer is not None:
        writer.release()

    stats.setdefault("fin", start + pd.Timedelta(seconds=stats["frames"] / sample_fps))
    if verbose:
        print(f"[ingest] {stats['frames']} frames traitees, {stats['passages']} passages, "
              f"{stats['vehicules']}", flush=True)
    return stats
