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

STOP_ROLES = ("stop", "stop_entry_only", "stop_exit_only")
PLATFORM_ROLES = ("platform", "platform_entry_only", "platform_exit_only")


NETWORKS = "^(TAN|fr_tan|Naolib|NAOLIB|Semitan|SEMITAN|Tan)$"


def attic(day: str) -> str:
    return f'[date:"{day}T00:00:00Z"]' if day != "now" else ""


def query_relations(day: str) -> str:
    s, w, n, e = BBOX
    return f"""[out:json][timeout:900]{attic(day)};
(
  rel({s},{w},{n},{e})[type=route][route~"^(bus|tram|ferry|trolleybus)$"][network~"{NETWORKS}"];
  rel({s},{w},{n},{e})[type=route][route~"^(bus|tram|ferry|trolleybus)$"][operator~"^(SEMITAN|Semitan|TAN)$"];
);
out body;
"""


def query_ids(day: str, kind: str, ids: list[int]) -> str:
    out = "out geom;" if kind == "way" else "out body;"
    return f"[out:json][timeout:900]{attic(day)};{kind}(id:{','.join(map(str, ids))});{out}"


def overpass(q: str, cache_name: str) -> dict:
    last = None
    for url in MIRRORS:
        try:
            raw = json.loads(http_get(url, data={"data": q}, cache_name=cache_name, retries=2))
            if "error" in raw.get("remark", ""):  # réponse partielle (délai dépassé) : rejetée
                (CACHE / "http" / cache_name).unlink()
                raise RuntimeError(raw["remark"])
            return raw
        except (RuntimeError, ValueError) as exc:
            last = exc
            print(f"  {url} en échec ({str(exc)[:80]})", flush=True)
    raise RuntimeError(last)


def fetch_day(day: str) -> dict:
    """Relations puis géométries (voies) et arrêts (nœuds) par lots d'identifiants."""
    rels = overpass(query_relations(day), f"overpass-{day}-rels.json")["elements"]
    way_ids = sorted({m["ref"] for r in rels for m in r.get("members", []) if m["type"] == "way"})
    node_ids = sorted({m["ref"] for r in rels for m in r.get("members", []) if m["type"] == "node"})
    ways, nodes = {}, {}
    for kind, ids, store in (("way", way_ids, ways), ("node", node_ids, nodes)):
        for i in range(0, len(ids), 2500):
            chunk = ids[i:i + 2500]
            res = overpass(query_ids(day, kind, chunk), f"overpass-{day}-{kind}-{i}.json")
            for el in res["elements"]:
                store[el["id"]] = el
    return {"rels": rels, "ways": ways, "nodes": nodes}


def convert(raw: dict, day: str) -> dict:
    ways, nodes = raw["ways"], raw["nodes"]
    feats = []
    for rel in raw["rels"]:
        tags = rel.get("tags", {})
        lines, stops, platforms = [], [], []
        for m in rel.get("members", []):
            role = m.get("role", "")
            if m["type"] == "way" and role not in STOP_ROLES + PLATFORM_ROLES:
                geom = ways.get(m["ref"], {}).get("geometry")
                if geom:
                    pts = [[rnd(p["lon"]), rnd(p["lat"])] for p in geom if p]
                    if len(pts) >= 2:
                        lines.append(simplify(pts))
            elif m["type"] == "node" and m["ref"] in nodes and "lat" in nodes[m["ref"]]:
                nd = nodes[m["ref"]]
                stop = {"name": nd.get("tags", {}).get("name"), "coord": [rnd(nd["lon"]), rnd(nd["lat"])],
                        "osm": f"node/{m['ref']}"}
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
            "query": "Overpass API (attic), relations route=bus|tram|ferry du réseau TAN/Naolib dans l'emprise de la métropole",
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
        try:
            raw = fetch_day(day)
        except RuntimeError as exc:
            print(f"{day}: abandon ({str(exc)[:100]})", flush=True)
            continue
        fc = convert(raw, day)
        write_json(out, fc, compact=True)
        print(f"{day}: {len(fc['features'])} relations", flush=True)


if __name__ == "__main__":
    args = sys.argv[1:] or DEFAULT_DATES + [date.today().isoformat()]
    main(args)
