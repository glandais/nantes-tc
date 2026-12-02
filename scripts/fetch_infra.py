"""Voies et stations de tramway actuelles (OpenStreetMap), pour reconstituer
les tracés tram antérieurs aux instantanés OSM par routage sur les voies.

Source : © contributeurs OpenStreetMap, ODbL. Écrit data/osm/infra/tram.geojson.
"""
from __future__ import annotations

import json
from datetime import date

from common import BBOX, DATA, http_get, rnd, write_json

OVERPASS = "https://overpass-api.de/api/interpreter"


def main() -> None:
    s, w, n, e = BBOX
    q = f"""[out:json][timeout:300];
(way({s},{w},{n},{e})[railway=tram];
 way({s},{w},{n},{e})[railway=construction][construction=tram];)->.w;
.w out geom tags;
node({s},{w},{n},{e})[railway=tram_stop];
out body;
node({s},{w},{n},{e})[public_transport=stop_position][tram=yes];
out body;
"""
    today = date.today().isoformat()
    raw = json.loads(http_get(OVERPASS, data={"data": q}, cache_name=f"overpass-tram-{today}.json"))
    feats = []
    for el in raw["elements"]:
        if el["type"] == "way":
            if el.get("tags", {}).get("service") in ("yard", "siding", "spur") or el["tags"].get("railway") != "tram":
                continue
            feats.append({"type": "Feature", "properties": {"osm": f"way/{el['id']}", "kind": "rail"},
                          "geometry": {"type": "LineString",
                                       "coordinates": [[rnd(p["lon"]), rnd(p["lat"])] for p in el["geometry"]]}})
        elif el["type"] == "node" and el.get("tags", {}).get("name") and "lat" in el:
            feats.append({"type": "Feature", "properties": {"osm": f"node/{el['id']}", "kind": "stop",
                                                            "name": el["tags"]["name"]},
                          "geometry": {"type": "Point", "coordinates": [rnd(el["lon"]), rnd(el["lat"])]}})
    write_json(DATA / "osm" / "infra" / "tram.geojson", {
        "type": "FeatureCollection",
        "metadata": {"snapshot": today, "source": "osm", "license": "ODbL — © contributeurs OpenStreetMap"},
        "features": feats}, compact=True)
    print(len(feats), "entités")


if __name__ == "__main__":
    main()
