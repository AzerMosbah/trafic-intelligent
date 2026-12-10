"""Video acquisition: read a file or an RTSP stream and give each frame a real timestamp.

The timestamp is computed from the frame index and the frame rate:

    timestamp = start_time + frame_index / fps

Never from `CAP_PROP_POS_MSEC`: with many codecs it stays at 0, which puts every vehicle at
the same second and destroys the 5-minute aggregation.
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional

import cv2
import pandas as pd


@dataclass
class VideoInfo:
    path: str
    width: int
    height: int
    fps: float
    frames: int

    @property
    def duration_s(self) -> float:
        return self.frames / self.fps if self.fps else 0.0

    def describe(self) -> str:
        return (f"{Path(self.path).name}: {self.width}x{self.height}, "
                f"{self.fps:.2f} fps, {self.frames} frames, "
                f"{int(self.duration_s // 60)}min{int(self.duration_s % 60):02d}s")


class VideoSource:
    def __init__(self, path: str, start_time: Optional[pd.Timestamp] = None,
                 sample_fps: float = 5.0, start_frame: int = 0):
        self.path = str(path)
        self.cap = cv2.VideoCapture(self.path)
        if not self.cap.isOpened():
            raise FileNotFoundError(f"cannot open video: {self.path}")
        self.info = VideoInfo(
            path=self.path,
            width=int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            height=int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            fps=float(self.cap.get(cv2.CAP_PROP_FPS)) or 25.0,
            frames=int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0,
        )
        self.start_time = pd.Timestamp(start_time) if start_time is not None else pd.Timestamp("2026-01-01 00:00:00")
        self.sample_fps = float(sample_fps)
        self.step = max(1, round(self.info.fps / self.sample_fps))
        self.start_frame = int(start_frame)

    def frames(self) -> Iterator[tuple[int, pd.Timestamp, "cv2.Mat"]]:
        """Yield (frame_index, timestamp, frame) for the sampled frames."""
        idx = self.start_frame
        if idx:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        while True:
            ok, frame = self.cap.read()
            if not ok:
                break
            if idx % self.step == 0:
                ts = self.start_time + pd.Timedelta(seconds=idx / self.info.fps)
                yield idx, ts, frame
            idx += 1

    def release(self) -> None:
        self.cap.release()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()
