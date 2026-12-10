"""Command line interface: one entry point for every step of the pipeline.

    python -m src.cli init-db
    python -m src.cli ingest  --video data/videos/test_15min.mp4 --camera-config config/cameras/cam1.yaml
    python -m src.cli profile --camera 1
    python -m src.cli calibrate --camera 1 --window 0
    python -m src.cli flow    --camera 1
    python -m src.cli detect  --camera 1
    python -m src.cli alerts  --camera 1
    python -m src.cli replay  --camera 1 --incident "2026-10-28 14:00" --drop 0.85
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

from src.aggregation.flow import build_flow, detect_camera
from src.anomaly.detector import FAST, Params
from src.anomaly.gap import add_gap, calibration_factor
from src.config import CameraConfig
from src.db.database import get_engine, init_db
from src.db.store import (ensure_camera, list_alerts, load_calibration, load_flux,
                          load_profile, save_calibration, save_profile, thin_passages,
                          upsert_flux)
from src.profile.build_profile import build_profile
from src.synthetic.generate_history import add_incident, generate_flow

CAMERA = "config/cameras/cam1.yaml"


def _camera(args) -> CameraConfig:
    return CameraConfig.load(getattr(args, "camera_config", CAMERA))


def cmd_init_db(args):
    engine = get_engine(args.db)
    init_db(engine)
    print(f"base initialisee ({engine.url})")


def cmd_ingest(args):
    from src.detection.pipeline import ingest_video

    engine = get_engine(args.db)
    cfg = _camera(args)
    stats = ingest_video(engine, cfg, args.video, sample_fps=args.sample_fps, imgsz=args.imgsz,
                         conf=args.conf, start_time=args.start_time, limit_s=args.limit,
                         annotated_path=args.annotated)
    print(f"run #{stats['run_id']} | {stats['frames']} frames | {stats['passages']} passages | "
          f"{stats['debut']} -> {stats['fin']}")
    return stats


def cmd_profile(args):
    engine = get_engine(args.db)
    cfg = _camera(args)
    ensure_camera(engine, cfg.camera_id, cfg.nom, cfg.troncon, cfg.latitude, cfg.longitude)
    history = generate_flow(args.start, days=args.days, seed=args.seed)
    profile = build_profile(history, weeks=args.weeks)
    save_profile(engine, cfg.camera_id, profile)
    print(f"profil: {len(profile)} creneaux enregistres pour la camera {cfg.camera_id}")


def cmd_calibrate(args):
    engine = get_engine(args.db)
    cfg = _camera(args)
    profile = load_profile(engine, cfg.camera_id)
    if profile.empty:
        sys.exit("profil absent: lance d'abord `trafic profile`")

    flux = load_flux(engine, cfg.camera_id)
    if flux.empty:
        # `calibrate` can be the first command after `ingest`: aggregate the passages now
        # instead of asking the user to run `flow` with k = 1 first.
        build_flow(engine, cfg.camera_id, profile, calibration=1.0)
        flux = load_flux(engine, cfg.camera_id)
    if flux.empty:
        sys.exit("aucune fenetre agregee: lance d'abord `trafic ingest`")

    flux = flux.rename(columns={"fenetre_debut": "time"})
    windows = flux[flux["statut"] == "ok"].reset_index(drop=True)
    if windows.empty:
        sys.exit("aucune fenetre exploitable")
    selected = windows if args.window == "all" else windows.iloc[[int(args.window)]]

    facteur = calibration_factor(selected, profile)
    if facteur is None:
        sys.exit("calibration impossible: aucune reference utilisable")
    save_calibration(engine, cfg.camera_id, facteur,
                     selected["time"].min(), selected["time"].max())
    print(f"facteur de calibration k = {facteur:.3f} "
          f"(sur {len(selected)} fenetre(s) a partir de {selected['time'].min()})")

    flow = build_flow(engine, cfg.camera_id, profile, calibration=facteur)
    print(flow[["time", "debit", "reference", "ecart", "statut"]].to_string(index=False))


def cmd_flow(args):
    engine = get_engine(args.db)
    cfg = _camera(args)
    profile = load_profile(engine, cfg.camera_id)
    if profile.empty:
        sys.exit("profil absent: lance `trafic profile`")
    calib = args.calibration if args.calibration is not None else load_calibration(engine, cfg.camera_id)
    if calib is None:
        print("avertissement: aucune calibration en base, k = 1 (les ecarts seront faux)")
        calib = 1.0
    flow = build_flow(engine, cfg.camera_id, profile, calibration=calib,
                      start=args.start, end=args.end)
    print(flow[["time", "debit", "reference", "ecart", "statut"]].to_string(index=False))


def _params(args) -> Params:
    return Params(threshold=args.threshold, n=args.n, resolve_threshold=args.resolve_threshold,
                  m=args.m, min_reference=args.min_reference)


def cmd_detect(args):
    engine = get_engine(args.db)
    params = _params(args)
    alerts = detect_camera(engine, args.camera, params, reset=not args.keep)
    if not alerts:
        print("aucune alerte")
        return
    for a in alerts:
        print(f"alerte #{a['id']} | debut {a['debut']} | detectee {a['detectee_le']} | "
              f"ecart {a['ecart_max']} | {a['niveau']} | latence {a['latence_min']} min")
    debut = alerts[0]["debut"]
    latence = (pd.Timestamp(alerts[0]["detectee_le"]) - pd.Timestamp(debut)).total_seconds() / 60
    print(f"\nlatence de la premiere alerte: {latence:.1f} min")


def cmd_alerts(args):
    engine = get_engine(args.db)
    df = list_alerts(engine, camera_id=args.camera)
    if df.empty:
        print("aucune alerte en base")
        return
    cols = ["id", "debut", "detectee_le", "fin", "ecart_max", "latence_s", "niveau", "statut",
            "nom", "troncon", "latitude", "longitude"]
    print(df[cols].to_string(index=False))


def cmd_inject(args):
    engine = get_engine(args.db)
    cfg = _camera(args)
    start = pd.Timestamp(args.start)
    end = start + pd.Timedelta(seconds=args.duration)
    removed = thin_passages(engine, cfg.camera_id, start, end, keep=args.keep)
    print(f"incident injecte sur [{start}, {end}) : {removed} passages supprimes")
    profile = load_profile(engine, cfg.camera_id)
    build_flow(engine, cfg.camera_id, profile,
               calibration=load_calibration(engine, cfg.camera_id))


def cmd_replay(args):
    """Synthetic end-to-end replay (no vision): profile -> a day with an incident -> alerts."""
    engine = get_engine(args.db)
    cfg = _camera(args)
    ensure_camera(engine, cfg.camera_id, cfg.nom, cfg.troncon, cfg.latitude, cfg.longitude)

    history = generate_flow("2026-09-14", days=42)
    profile = build_profile(history, weeks=6)
    save_profile(engine, cfg.camera_id, profile)

    day_start = pd.Timestamp(args.incident).normalize()
    day = generate_flow(str(day_start), days=1, seed=7)
    day = add_incident(day, args.incident,
                       str(pd.Timestamp(args.incident) + pd.Timedelta(seconds=args.duration)),
                       drop=args.drop)
    flow = add_gap(day, profile, calibration=args.calibration)
    flow = flow.rename(columns={"time": "fenetre_debut"})
    flow["fenetre_fin"] = flow["fenetre_debut"] + pd.Timedelta(minutes=5)
    upsert_flux(engine, cfg.camera_id, flow.to_dict("records"))

    alerts = detect_camera(engine, cfg.camera_id, _params(args))
    if not alerts:
        print(f"aucune alerte detectee (baisse {args.drop:.0%}, n={args.n})")
        return
    for a in alerts:
        print(f"alerte #{a['id']} | debut {a['debut']} | detectee {a['detectee_le']} | "
              f"ecart {a['ecart_max']} | {a['niveau']} | latence {a['latence_min']} min")


def cmd_preview(args):
    """Draw the counting line candidates on a real frame, so a human can validate the position."""
    import cv2

    from src.acquisition.video import VideoSource

    cfg = _camera(args)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with VideoSource(args.video, start_time=pd.Timestamp(cfg.start_time),
                     sample_fps=1.0) as src:
        for i, (_, ts, frame) in enumerate(src.frames()):
            if i >= args.at_second:
                break
        w, h = src.info.width, src.info.height
        candidates = [(0.35, (0, 165, 255)), (0.45, (0, 0, 255)), (0.50, (255, 0, 255))]
        for frac, color in candidates:
            y = int(frac * h)
            cv2.line(frame, (0, y), (w, y), color, 2)
            cv2.putText(frame, f"{frac:.2f}H", (8, max(14, y - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)
        (x1, y1), (x2, y2) = cfg.line
        cv2.line(frame, (int(x1 * w), int(y1 * h)), (int(x2 * w), int(y2 * h)), (0, 255, 0), 3)
        cv2.imwrite(str(out), frame)
        print(f"image ecrite: {out} ({w}x{h}), ligne config = {cfg.line} (verte), "
              f"candidats 0.35H orange / 0.45H rouge / 0.50H magenta")
        print("verifier que la ligne verte (config) suit bien la chaussee sur toute la largeur")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="trafic", description="Detection d'incidents de trafic")
    p.add_argument("--db", default=None, help="URL SQLAlchemy (sinon DATABASE_URL)")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("init-db"); s.set_defaults(func=cmd_init_db)

    s = sub.add_parser("ingest")
    s.add_argument("--video", required=True)
    s.add_argument("--camera-config", default=CAMERA)
    s.add_argument("--sample-fps", type=float, default=5.0)
    s.add_argument("--imgsz", type=int, default=640)
    s.add_argument("--conf", type=float, default=0.30)
    s.add_argument("--start-time", default=None)
    s.add_argument("--limit", type=float, default=None, help="traiter seulement N secondes")
    s.add_argument("--annotated", default=None)
    s.set_defaults(func=cmd_ingest)

    s = sub.add_parser("profile")
    s.add_argument("--camera-config", default=CAMERA)
    s.add_argument("--start", default="2026-09-14")
    s.add_argument("--days", type=int, default=42)
    s.add_argument("--weeks", type=int, default=6)
    s.add_argument("--seed", type=int, default=42)
    s.set_defaults(func=cmd_profile)

    s = sub.add_parser("calibrate")
    s.add_argument("--camera-config", default=CAMERA)
    s.add_argument("--window", default="0", help="index de fenetre normale, ou 'all'")
    s.set_defaults(func=cmd_calibrate)

    s = sub.add_parser("flow")
    s.add_argument("--camera-config", default=CAMERA)
    s.add_argument("--start", default=None)
    s.add_argument("--end", default=None)
    s.add_argument("--calibration", type=float, default=None)
    s.set_defaults(func=cmd_flow)

    for name, func in (("detect", cmd_detect),):
        s = sub.add_parser(name)
        s.add_argument("--camera", type=int, required=True)
        s.add_argument("--threshold", type=float, default=FAST.threshold)
        s.add_argument("--n", type=int, default=FAST.n)
        s.add_argument("--resolve-threshold", type=float, default=FAST.resolve_threshold)
        s.add_argument("--m", type=int, default=FAST.m)
        s.add_argument("--min-reference", type=float, default=FAST.min_reference)
        s.add_argument("--keep", action="store_true", help="ne pas effacer les alertes existantes")
        s.set_defaults(func=func)

    s = sub.add_parser("alerts")
    s.add_argument("--camera", type=int, default=None)
    s.set_defaults(func=cmd_alerts)

    s = sub.add_parser("inject")
    s.add_argument("--camera-config", default=CAMERA)
    s.add_argument("--start", required=True)
    s.add_argument("--duration", type=float, default=300,
                   help="duree de l incident en secondes (defaut 300 = une fenetre)")
    s.add_argument("--keep", type=float, default=0.15)
    s.set_defaults(func=cmd_inject)

    s = sub.add_parser("replay")
    s.add_argument("--camera-config", default=CAMERA)
    s.add_argument("--incident", default="2026-10-28 14:00")
    s.add_argument("--duration", type=float, default=1800,
                   help="duree de l incident en secondes (defaut 1800 = 30 min)")
    s.add_argument("--drop", type=float, default=0.85)
    s.add_argument("--calibration", type=float, default=1.0)
    s.add_argument("--threshold", type=float, default=FAST.threshold)
    s.add_argument("--n", type=int, default=FAST.n)
    s.add_argument("--resolve-threshold", type=float, default=FAST.resolve_threshold)
    s.add_argument("--m", type=int, default=FAST.m)
    s.add_argument("--min-reference", type=float, default=FAST.min_reference)
    s.set_defaults(func=cmd_replay)

    s = sub.add_parser("preview")
    s.add_argument("--video", required=True)
    s.add_argument("--camera-config", default=CAMERA)
    s.add_argument("--out", default="outputs/line_preview.jpg")
    s.add_argument("--at-second", type=float, default=30)
    s.set_defaults(func=cmd_preview)

    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
