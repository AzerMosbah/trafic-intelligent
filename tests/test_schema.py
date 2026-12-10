"""Schema invariants: a `String(n)` must be long enough for every value the code writes.

SQLite silently accepts a longer value in a `VARCHAR(n)` column, PostgreSQL raises
`StringDataRightTruncation`. That difference went unnoticed until the first real PostgreSQL
ingest: `direction` was `VARCHAR(10)` and the value `descendante` has 11 characters.
"""
from src.db.models import alertes, flux_fenetre, passages, video_runs


def length(table, column):
    return table.c[column].type.length


def test_direction_fits_every_measured_direction():
    # src/detection/line_counter.py returns exactly these two values.
    assert length(passages, "direction") >= len("descendante")


def test_vehicle_types_fit():
    # src/detection/tracker.py: COCO_VEHICLES values + "autre".
    for value in ("voiture", "camion", "moto", "bus", "autre"):
        assert length(passages, "type_vehicule") >= len(value)


def test_window_statuses_fit():
    # src/aggregation/flow.py + no-alert statuses.
    for value in ("ok", "partielle", "donnees_manquantes", "panne", "profil_indisponible"):
        assert length(flux_fenetre, "statut") >= len(value)


def test_alert_statuses_and_levels_fit():
    for value in ("active", "resolue", "faux_positif_confirme", "donnees_indisponibles"):
        assert length(alertes, "statut") >= len(value)
    for value in ("suspect", "confirme"):
        assert length(alertes, "niveau") >= len(value)


def test_run_statuses_fit():
    for value in ("running", "done", "failed"):
        assert length(video_runs, "status") >= len(value)
