"""Collecte des itinéraires TAN/Naolib dans l'historique OpenStreetMap.

Pour chaque date d'instantané, interroge l'API Overpass en mode « attic »
(état de la base OSM à cette date) et écrit data/osm/<date>.geojson :
une entité par relation route=bus|tram|ferry avec son tracé (MultiLineString)
et la liste ordonnée de ses arrêts.

Source : © contributeurs OpenStreetMap, ODbL — https://www.openstreetmap.org/copyright

Usage : python scripts/fetch_osm.py [AAAA-MM-JJ ...]
"""
from __future__ import annotations

import json
import sys
from datetime import date

from common import BBOX, CACHE, DATA, http_get, rnd, simplify, write_json

OVERPASS = "https://overpass-api.de/api/interpreter"
# Serveurs de secours (même base, historique compris)
MIRRORS = [OVERPASS, "https://overpass.private.coffee/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]

# Un instantané par an, au 1er octobre : après les restructurations de rentrée (fin août).
DEFAULT_DATES = [f"{y}-10-01" for y in range(2012, 2026)]

NETWORK_RE = "tan|naolib|semitan"
STOP_ROLES = ("stop", "stop_entry_only", "stop_exit_only")
PLATFORM_ROLES = ("platform", "platform_entry_only", "platform_exit_only")


def query(day: str) -> str:
    s, w, n, e = BBOX
    attic = f'[date:"{day}T00:00:00Z"]' if day != "now" else ""
    return f"""[out:json][timeout:900][maxsize:1073741824]{attic};
(
  rel({s},{w},{n},{e})[type=route][route~"^(bus|tram|ferry|trolleybus)$"][network~"{NETWORK_RE}",i];
  rel({s},{w},{n},{e})[type=route][route~"^(bus|tram|ferry|trolleybus)$"][operator~"{NETWORK_RE}",i];
)->.r;
.r out body geom;
node(r.r);
out tags;
"""


def convert(raw: dict, day: str) -> dict:
    nodes = {e["id"]: e.get("tags", {}) for e in raw["elements"] if e["type"] == "node"}
    feats = []
    for rel in (e for e in raw["elements"] if e["type"] == "relation"):
        tags = rel.get("tags", {})
        lines, stops, platforms = [], [], []
        for m in rel.get("members", []):
            role = m.get("role", "")
            if m["type"] == "way" and role not in STOP_ROLES + PLATFORM_ROLES and m.get("geometry"):
                pts = [[rnd(p["lon"]), rnd(p["lat"])] for p in m["geometry"] if p]
                if len(pts) >= 2:
                    lines.append(simplify(pts))
            elif m["type"] == "node" and "lat" in m:
                stop = {
                    "name": nodes.get(m["ref"], {}).get("name"),
                    "coord": [rnd(m["lon"]), rnd(m["lat"])],
                    "osm": f"node/{m['ref']}",
                }
                if role in STOP_ROLES:
                    stops.append(stop)
                elif role in PLATFORM_ROLES:
                    platforms.append(stop)
        feats.append({
            "type": "Feature",
            "properties": {
                "osm": f"relation/{rel['id']}",
                "route": tags.get("route"),
                "ref": tags.get("ref"),
                "name": tags.get("name"),
                "from": tags.get("from"),
                "to": tags.get("to"),
                "colour": tags.get("colour"),
                "network": tags.get("network"),
                "operator": tags.get("operator"),
                # arrêts : on préfère les nœuds « stop » (sur la voie), sinon les quais
                "stops": stops if len(stops) >= len(platforms) else platforms,
            },
            "geometry": {"type": "MultiLineString", "coordinates": lines},
        })
    feats.sort(key=lambda f: (f["properties"]["route"] or "", f["properties"]["ref"] or "", f["properties"]["osm"]))
    return {
        "type": "FeatureCollection",
        "metadata": {
            "snapshot": day,
            "source": "osm",
            "query": "Overpass API (attic) " + OVERPASS,
            "license": "ODbL — © contributeurs OpenStreetMap",
        },
        "features": feats,
    }


def main(days: list[str]) -> None:
    for day in days:
        out = DATA / "osm" / f"{day}.geojson"
        if out.exists():
            print(f"{day}: déjà présent")
            continue
        raw = None
        for url in MIRRORS:
            try:
                raw = json.loads(http_get(url, data={"data": query(day)}, cache_name=f"overpass-{day}.json", retries=2))
                if "error" in raw.get("remark", ""):  # réponse partielle (délai dépassé) : on la rejette
                    (CACHE / "http" / f"overpass-{day}.json").unlink()
                    raise RuntimeError(raw["remark"])
                break
            except (RuntimeError, ValueError) as exc:
                print(f"{day}: {url} en échec ({str(exc)[:80]})", flush=True)
        if raw is None:
            continue
        fc = convert(raw, day)
        write_json(out, fc, compact=True)
        print(f"{day}: {len(fc['features'])} relations", flush=True)


if __name__ == "__main__":
    args = sys.argv[1:] or DEFAULT_DATES + [date.today().isoformat()]
    main(args)
