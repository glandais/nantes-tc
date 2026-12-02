"""Import du GTFS Naolib (offre théorique actuelle) au même format que les instantanés OSM.

Source : jeu « Réseau urbain Naolib » sur transport.data.gouv.fr, fichier archivé
(URL permanente de l'historique des ressources). Licence ODbL — Nantes Métropole.

Écrit data/gtfs/<date>.geojson : une entité par tracé (shape) de chaque ligne,
avec les arrêts ordonnés d'un voyage représentatif (le plus fréquent).
"""
from __future__ import annotations

import collections
import csv
import io
import json
import sys
import zipfile

from common import DATA, http_get, rnd, simplify, write_json

DATASET_API = "https://transport.data.gouv.fr/api/datasets/685d9000ec5a7481ab634360"
ROUTE_TYPES = {"0": "tram", "3": "bus", "4": "ferry", "11": "trolleybus", "2": "train"}


def latest_gtfs() -> dict:
    ds = json.loads(http_get(DATASET_API, cache_name="tdg-naolib.json"))
    hist = [h["payload"] for h in ds["history"] if h["payload"].get("format") == "GTFS"]
    hist.sort(key=lambda p: p["download_datetime"])
    p = hist[-1]
    return {"url": p["permanent_url"], "date": p["download_datetime"][:10], "page": ds["page_url"]}


def rows(z: zipfile.ZipFile, name: str):
    with z.open(name) as fh:
        yield from csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig"))


def main(url: str | None = None, day: str | None = None) -> None:
    meta = latest_gtfs() if not url else {"url": url, "date": day, "page": DATASET_API}
    out = DATA / "gtfs" / f"{meta['date']}.geojson"
    if out.exists():
        print("déjà présent", out)
        return
    blob = http_get(meta["url"], cache_name=f"gtfs-{meta['date']}.zip", timeout=900)
    z = zipfile.ZipFile(io.BytesIO(blob))

    routes = {r["route_id"]: r for r in rows(z, "routes.txt")}
    stops = {s["stop_id"]: s for s in rows(z, "stops.txt")}
    trips = {t["trip_id"]: t for t in rows(z, "trips.txt")}
    # voyage représentatif par (ligne, tracé) : celui dont le motif d'arrêts est le plus courant
    by_shape = collections.defaultdict(list)
    for t in trips.values():
        by_shape[(t["route_id"], t.get("shape_id") or t["direction_id"])].append(t["trip_id"])
    wanted = {}
    for key, tids in by_shape.items():
        for tid in tids[:40]:
            wanted[tid] = key
    seqs = collections.defaultdict(list)
    for st in rows(z, "stop_times.txt"):
        if st["trip_id"] in wanted:
            seqs[st["trip_id"]].append((int(st["stop_sequence"]), st["stop_id"]))
    patterns = collections.defaultdict(collections.Counter)
    for tid, seq in seqs.items():
        patterns[wanted[tid]][tuple(s for _, s in sorted(seq))] += len(by_shape[wanted[tid]])
    shapes = collections.defaultdict(list)
    if "shapes.txt" in z.namelist():
        for sh in rows(z, "shapes.txt"):
            shapes[sh["shape_id"]].append((int(sh["shape_pt_sequence"]), float(sh["shape_pt_lon"]), float(sh["shape_pt_lat"])))

    feats = []
    for (route_id, shape_id), counter in sorted(patterns.items()):
        r = routes[route_id]
        pattern, _ = counter.most_common(1)[0]
        pts = [[rnd(x), rnd(y)] for _, x, y in sorted(shapes.get(shape_id, []))]
        if not pts:
            pts = [[rnd(float(stops[s]["stop_lon"])), rnd(float(stops[s]["stop_lat"]))] for s in pattern]
        stop_list = []
        for sid in pattern:
            s = stops[sid]
            parent = stops.get(s.get("parent_station") or "", s)
            stop_list.append({"name": parent.get("stop_name") or s["stop_name"],
                              "coord": [rnd(float(s["stop_lon"])), rnd(float(s["stop_lat"]))],
                              "gtfs": parent.get("stop_id", sid)})
        feats.append({
            "type": "Feature",
            "properties": {
                "gtfs_route": route_id,
                "shape": shape_id,
                "route": ROUTE_TYPES.get(r.get("route_type"), r.get("route_type")),
                "ref": r.get("route_short_name"),
                "name": r.get("route_long_name"),
                "from": stop_list[0]["name"],
                "to": stop_list[-1]["name"],
                "colour": "#" + r["route_color"].upper() if r.get("route_color") else None,
                "text_colour": "#" + r["route_text_color"].upper() if r.get("route_text_color") else None,
                "trips": len(by_shape[(route_id, shape_id)]),
                "stops": stop_list,
            },
            "geometry": {"type": "MultiLineString", "coordinates": [simplify(pts)]},
        })
    write_json(out, {
        "type": "FeatureCollection",
        "metadata": {"snapshot": meta["date"], "source": "gtfs", "url": meta["url"], "dataset": meta["page"],
                     "license": "ODbL — Nantes Métropole / Naolib"},
        "features": feats,
    }, compact=True)
    print(f"{out}: {len(feats)} tracés")


if __name__ == "__main__":
    main(*sys.argv[1:3])
