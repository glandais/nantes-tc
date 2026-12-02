"""Transformateur : data/ → site/ (site statique publié sur GitHub Pages).

- site/index.html          carte par année (curseur 1985 → aujourd'hui)
- site/lignes.html         index de toutes les lignes (actuelles et anciennes)
- site/ligne/<id>.html     fiche d'une ligne : historique, tracés, arrêts, sources
- site/sources.html        toutes les sources utilisées
- site/data/annee/<A>.json réseau à la date de référence de chaque année
- site/data/ligne/<id>.json tracés et arrêts d'une ligne au fil des instantanés

Règles :
- date de référence d'une année : 1er octobre (après les restructurations de rentrée),
  ou la date du GTFS le plus récent pour l'année en cours ;
- tracé : instantané OSM de l'année (ou GTFS), sinon instantané le plus proche de la
  même période de la ligne (signalé « approximatif »), sinon pour le tramway
  reconstitution par routage sur les voies actuelles entre les stations-étapes `via`.
"""
from __future__ import annotations

import hashlib
import heapq
import html
import json
import math
import re
import shutil
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import yaml

from common import DATA, ROOT, SITE, write_json

FIRST_YEAR = 1985
TEMPLATES = ROOT / "templates"
DEFAULT_COLOUR = "#7A7A7A"
# repli « tracé d'une autre année » : écart maximal (sauf geometry_from: earliest)
MAX_GAP_DAYS = 2 * 366
ARCHIVE_PREFIXES = ("http://omnibus-nantes.fr", "http://tanexpress.free.fr", "http://www.tan.fr",
                    "http://www.archives.nantes.fr")


# --------------------------------------------------------------------------- utilitaires

def fold(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


def norm_ref(ref: str | None, name: str | None = None) -> str | None:
    r = (ref or "").strip()
    if not r and name:
        m = re.match(r"^\s*(?:Ligne\s+)?([A-Z]{0,3}\d{1,3}[A-Z]?|[A-Z]{1,3})\b", name)
        r = m.group(1) if m else ""
    r = re.sub(r"^(Ligne|Lignes)\s+", "", r, flags=re.I)
    r = re.sub(r"\s*Express$", "", r, flags=re.I)
    r = re.sub(r"\s+", "", r).upper()
    return r or None


def iso(d: str | None, *, end: bool = False) -> str | None:
    """Complète une date partielle (AAAA ou AAAA-MM)."""
    if not d:
        return None
    d = str(d)
    if len(d) == 4:
        return f"{d}-12-31" if end else f"{d}-01-01"
    if len(d) == 7:
        if end:
            y, m = map(int, d.split("-"))
            nxt = date(y + (m == 12), m % 12 + 1, 1)
            return (nxt - timedelta(days=1)).isoformat()
        return f"{d}-01"
    return d


def haversine(a, b) -> float:
    lon1, lat1, lon2, lat2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 12742000 * math.asin(math.sqrt(h))


def seg_dist(p, a, b) -> float:
    """Distance approximative (m) d'un point à un segment, en projection locale."""
    k = math.cos(math.radians(p[1]))
    ax, ay, bx, by, px, py = a[0] * k, a[1], b[0] * k, b[1], p[0] * k, p[1]
    dx, dy = bx - ax, by - ay
    t = 0 if dx == dy == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy)) * 111195


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""))


def fr_date(d: str | None) -> str:
    if not d:
        return "?"
    months = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
    parts = str(d).split("-")
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return f"{months[int(parts[1]) - 1]} {parts[0]}"
    day = int(parts[2])
    return f"{'1er' if day == 1 else day} {months[int(parts[1]) - 1]} {parts[0]}"


# --------------------------------------------------------------------------- modèle

@dataclass
class Period:
    lineage: "Lineage"
    index: int
    ref: str
    start: str | None
    end: str | None
    colour: str | None
    text_colour: str | None
    termini: list
    via: list
    notes: str | None
    sources: list
    start_known: bool = True
    geometry_from: str | None = None
    exclude_stops: list = field(default_factory=list)

    def active(self, d: str) -> bool:
        s, e = iso(self.start), iso(self.end, end=True)
        return (s is None or s <= d) and (e is None or e >= d)


@dataclass
class Lineage:
    id: str
    mode: str
    category: str
    raw: dict
    periods: list = field(default_factory=list)

    @property
    def current(self) -> Period:
        return self.periods[-1]

    @property
    def is_open(self) -> bool:
        return self.current.end is None


def load_lineages() -> dict[str, Lineage]:
    out = {}
    for path in sorted((DATA / "lines").glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        lin = Lineage(raw["id"], raw.get("mode", "bus"), raw.get("category", "Bus"), raw)
        for i, n in enumerate(raw.get("names", [])):
            lin.periods.append(Period(
                lin, i, norm_ref(str(n["ref"])), n.get("start"), n.get("end"), n.get("colour"),
                n.get("text_colour"), n.get("termini") or [], n.get("via") or [], n.get("notes"),
                n.get("sources") or [], geometry_from=n.get("geometry_from"),
                exclude_stops=n.get("exclude_stops") or []))
        lin.periods.sort(key=lambda p: iso(p.start) or "0000")
        for i, p in enumerate(lin.periods):
            p.index = i
            if not p.start and i > 0 and lin.periods[i - 1].end:
                p.start = (date.fromisoformat(iso(lin.periods[i - 1].end, end=True)) + timedelta(days=1)).isoformat()
        out[lin.id] = lin
    return out


@dataclass
class Snapshot:
    day: str
    kind: str  # osm | gtfs
    path: Path
    meta: dict
    by_ref: dict


def load_snapshots() -> list[Snapshot]:
    snaps = []
    for kind in ("osm", "gtfs"):
        for path in sorted((DATA / kind).glob("*.geojson")):
            fc = json.loads(path.read_text(encoding="utf-8"))
            by_ref: dict[str, list] = {}
            for f in fc["features"]:
                p = f["properties"]
                r = norm_ref(p.get("ref"), p.get("name"))
                if not r or (r.isdigit() and int(r) >= 100):  # circuits scolaires
                    continue
                if p.get("route") == "tram":
                    r = f"T{r}"
                f["properties"]["_ref"] = r
                by_ref.setdefault(r, []).append(f)
            snaps.append(Snapshot(fc["metadata"]["snapshot"], kind, path, fc["metadata"], by_ref))
    snaps.sort(key=lambda s: (s.day, s.kind))
    return snaps


def load_seasons() -> list[dict]:
    """Listes de lignes par service saisonnier (sources archivées), indexées par numéro."""
    out = []
    for path in sorted((DATA / "seasons").glob("*.yaml")):
        d = yaml.safe_load(path.read_text(encoding="utf-8"))
        idx = {}
        for l in d["lines"]:
            r = norm_ref(str(l["ref"]))
            if not r:
                continue
            key = f"T{r}" if r in ("1", "2", "3") else r
            idx.setdefault(key, l | {"_ref": r})
        out.append(d | {"by_ref": idx})
    out.sort(key=lambda d: d["start"])
    return out


def season_for(seasons: list[dict], day: str) -> dict | None:
    for d in seasons:
        if d["start"] <= day <= d["end"]:
            return d
    return None


def snapshot_source_id(s: Snapshot) -> str:
    return f"{s.kind}-{s.day}"


# --------------------------------------------------------------------------- tramway : routage

class RailGraph:
    def __init__(self, path: Path):
        fc = json.loads(path.read_text(encoding="utf-8"))
        self.adj: dict[tuple, list] = {}
        self.stops: dict[str, list] = {}
        self.meta = fc["metadata"]
        for f in fc["features"]:
            if f["properties"]["kind"] == "rail":
                pts = [tuple(c) for c in f["geometry"]["coordinates"]]
                for a, b in zip(pts, pts[1:]):
                    w = haversine(a, b)
                    self.adj.setdefault(a, []).append((b, w))
                    self.adj.setdefault(b, []).append((a, w))
            else:
                self.stops.setdefault(fold(f["properties"]["name"]), []).append(
                    (f["properties"]["name"], tuple(f["geometry"]["coordinates"])))
        self.nodes = list(self.adj)

    def nearest(self, pt):
        return min(self.nodes, key=lambda n: (n[0] - pt[0]) ** 2 + (n[1] - pt[1]) ** 2)

    def station(self, name: str):
        cands = self.stops.get(fold(name))
        if not cands:
            raise KeyError(name)
        xs = [c for _, c in cands]
        return (sum(x for x, _ in xs) / len(xs), sum(y for _, y in xs) / len(xs))

    def path(self, a, b) -> list:
        dist, prev, heap = {a: 0.0}, {}, [(0.0, a)]
        while heap:
            d, n = heapq.heappop(heap)
            if n == b:
                break
            if d > dist.get(n, 1e18):
                continue
            for m, w in self.adj[n]:
                nd = d + w
                if nd < dist.get(m, 1e18):
                    dist[m], prev[m] = nd, n
                    heapq.heappush(heap, (nd, m))
        if b not in dist:
            return []
        out = [b]
        while out[-1] != a:
            out.append(prev[out[-1]])
        return out[::-1]

    def route(self, via: list[str]):
        line = []
        for x, y in zip(via, via[1:]):
            seg = self.path(self.nearest(self.station(x)), self.nearest(self.station(y)))
            line.extend(seg if not line else seg[1:])
        coords = [list(c) for c in line]
        # stations le long du tracé
        stops = []
        for key, cands in self.stops.items():
            name, c = cands[0]
            best = min((seg_dist(c, a, b), i) for i, (a, b) in enumerate(zip(line, line[1:]))) if len(line) > 1 else (1e9, 0)
            if best[0] < 35:
                stops.append((best[1], name, c))
        stops.sort()
        out = [{"name": n, "coord": list(c)} for _, n, c in stops]
        for i, name in ((0, via[0]), (len(out), via[-1])):  # terminus toujours présents
            if not any(fold(o["name"]) == fold(name) for o in out):
                out.insert(i, {"name": self.stops[fold(name)][0][0], "coord": list(self.station(name))})
        return coords, out


# --------------------------------------------------------------------------- construction

def merge_geoms(features) -> list:
    seen, out = set(), []
    for f in features:
        for part in f["geometry"]["coordinates"]:
            key = (tuple(part[0]), tuple(part[-1]), len(part))
            rkey = (tuple(part[-1]), tuple(part[0]), len(part))
            if key in seen or rkey in seen:
                continue
            seen.add(key)
            out.append(part)
    return out


def main_variants(features) -> list[dict]:
    """Les deux variantes principales (aller/retour) : arrêts ordonnés."""
    cands = [f for f in features if f["properties"].get("stops")]
    if not cands:
        return []
    weight = lambda f: (f["properties"].get("trips") or 1) ** 0.5 * len(f["properties"]["stops"])  # noqa: E731
    cands.sort(key=weight, reverse=True)
    first = cands[0]
    out = [first]
    a, b = fold(first["properties"]["stops"][0]["name"]), fold(first["properties"]["stops"][-1]["name"])
    for f in cands[1:]:
        s = f["properties"]["stops"]
        if fold(s[0]["name"]) == b or fold(s[-1]["name"]) == a:
            out.append(f)
            break
    return [{"from": v["properties"]["stops"][0]["name"], "to": v["properties"]["stops"][-1]["name"],
             "stops": [s["name"] or "?" for s in v["properties"]["stops"]]} for v in out]


def all_stops(features) -> list[dict]:
    seen, out = set(), []
    for f in features:
        for s in f["properties"].get("stops") or []:
            k = fold(s.get("name")) or tuple(s["coord"])
            if k in seen:
                continue
            seen.add(k)
            out.append({"name": s.get("name"), "coord": s["coord"]})
    return out


def year_dates(snaps: list[Snapshot]) -> dict[int, tuple[str, Snapshot | None]]:
    today = date.today()
    out = {}
    by_year: dict[int, list[Snapshot]] = {}
    for s in snaps:
        by_year.setdefault(int(s.day[:4]), []).append(s)
    for y in range(FIRST_YEAR, today.year + 1):
        cands = by_year.get(y, [])
        gtfs = [s for s in cands if s.kind == "gtfs"]
        osm = [s for s in cands if s.kind == "osm"]
        if y == today.year and gtfs:
            snap = gtfs[-1]
        elif osm:
            snap = min(osm, key=lambda s: abs(date.fromisoformat(s.day) - date(y, 10, 1)))
        else:
            snap = gtfs[-1] if gtfs else None
        ref_day = snap.day if snap else f"{y}-10-01"
        if not snap and y == today.year:
            ref_day = today.isoformat()
        out[y] = (ref_day, snap)
    return out


def snap_key(p: Period) -> str:
    return f"T{p.ref}" if p.lineage.mode == "tram" else p.ref


def build(clean: bool = True) -> None:
    lineages = load_lineages()
    snaps = load_snapshots()
    years = year_dates(snaps)
    rails = RailGraph(DATA / "osm" / "infra" / "tram.geojson") if (DATA / "osm" / "infra" / "tram.geojson").exists() else None
    sources = load_sources(snaps, rails)
    seasons = load_seasons()

    # couleurs actuelles officielles (GTFS) par numéro
    gtfs_colours = {}
    for s in snaps:
        if s.kind == "gtfs":
            for r, fs in s.by_ref.items():
                c = fs[0]["properties"].get("colour")
                if c:
                    gtfs_colours[r] = (c, fs[0]["properties"].get("text_colour"), snapshot_source_id(s))

    # index numéro → périodes
    by_ref: dict[str, list[Period]] = {}
    for lin in lineages.values():
        for p in lin.periods:
            by_ref.setdefault(snap_key(p), []).append(p)

    # lignes vues dans les données mais absentes des fiches : lignées « données seules »
    for s in snaps:
        for r, fs in s.by_ref.items():
            if r in by_ref:
                continue
            props = fs[0]["properties"]
            lid = "data-" + re.sub(r"[^A-Za-z0-9-]+", "_", unicodedata.normalize("NFKD", r).encode("ascii", "ignore").decode()).strip("_")
            lin = Lineage(lid, props.get("route") or "bus", "Non documentée", {"id": lid, "auto": True})
            p = Period(lin, 0, r.lstrip("T") if props.get("route") == "tram" else r, None, None, props.get("colour"),
                       props.get("text_colour"), [props.get("from"), props.get("to")], [], None, [], start_known=False)
            lin.periods.append(p)
            lineages[lid] = lin
            by_ref[r] = [p]

    for d in seasons:
        for r, l in d["by_ref"].items():
            if r in by_ref:
                continue
            lid = "data-" + re.sub(r"[^A-Za-z0-9-]+", "_", unicodedata.normalize("NFKD", r).encode("ascii", "ignore").decode()).strip("_")
            mode = "tram" if r.startswith("T") and r[1:].isdigit() else "bus"
            lin = Lineage(lid, mode, "Non documentée", {"id": lid, "auto": True})
            p = Period(lin, 0, l["_ref"], None, None, l.get("colour"), None, l.get("termini") or [], [], None,
                       [d["source"]], start_known=False)
            lin.periods.append(p)
            lineages[lid] = lin
            by_ref[r] = [p]

    # périodes sans date de début : on prend la première apparition dans les données
    first_seen: dict[str, str] = {}
    last_seen: dict[str, str] = {}
    evidence = [(s.day, r) for s in snaps for r in s.by_ref]
    evidence += [(d["start"], r) for d in seasons for r in d["by_ref"]] + [(d["end"], r) for d in seasons for r in d["by_ref"]]
    for day_, r in sorted(evidence):
        first_seen.setdefault(r, day_)
        last_seen[r] = day_
    for lin in lineages.values():
        for p in lin.periods:
            if not p.start:
                p.start_known = False
                if snap_key(p) in first_seen:
                    p.start = first_seen[snap_key(p)]
                else:
                    p.start = None
        if lin.raw.get("auto"):
            p = lin.periods[0]
            last = last_seen.get(snap_key(p))
            latest = max(s.day for s in snaps) if snaps else None
            if last and latest and last < latest:
                # absente des derniers instantanés : considérée disparue après sa dernière apparition
                p.end = last

    def colour_of(p: Period) -> tuple[str, str]:
        if p.colour:
            return p.colour, p.text_colour or "#FFFFFF"
        g = gtfs_colours.get(snap_key(p))
        if g and p.lineage.is_open:
            return g[0], g[1] or "#FFFFFF"
        for q in reversed(p.lineage.periods):
            if q.colour:
                return q.colour, q.text_colour or "#FFFFFF"
        g = gtfs_colours.get(snap_key(p.lineage.current))
        return (g[0], g[1] or "#FFFFFF") if g else (DEFAULT_COLOUR, "#FFFFFF")

    # tracés par (période, instantané)
    def geometry_for(p: Period, day: str, snap: Snapshot | None):
        key = snap_key(p)
        if snap and key in snap.by_ref and p.active(snap.day):
            fs = snap.by_ref[key]
            return fs, {"kind": snap.kind, "snapshot": snap.day, "source": snapshot_source_id(snap), "approx": False}
        # données OSM en retard : l'ancien numéro de la même lignée figure encore dans l'instantané
        if snap and p.index > 0:
            q = p.lineage.periods[p.index - 1]
            qk = snap_key(q)
            if qk != key and qk in snap.by_ref and q.end and \
                    (date.fromisoformat(snap.day) - date.fromisoformat(iso(q.end, end=True))).days <= 400:
                return snap.by_ref[qk], {"kind": snap.kind, "snapshot": snap.day, "source": snapshot_source_id(snap),
                                         "approx": True, "as_ref": q.ref}
        if p.via and rails and day < "2012-10-01":
            try:
                coords, stops = route_cache(p)
                excl = {fold(x) for x in p.exclude_stops}
                stops = [x for x in stops if fold(x["name"]) not in excl]
            except KeyError as exc:
                print(f"  ! station inconnue {exc} pour {p.lineage.id}")
                return [], None
            f = {"type": "Feature", "geometry": {"type": "MultiLineString", "coordinates": [coords]},
                 "properties": {"stops": stops}}
            return [f], {"kind": "rails", "snapshot": rails.meta["snapshot"], "source": "osm-infra-tram",
                         "approx": True}
        # instantané le plus proche dans la même période
        cands = [s for s in snaps if key in s.by_ref and p.active(s.day)
                 and (p.geometry_from == "earliest"
                      or abs(date.fromisoformat(s.day) - date.fromisoformat(day)).days <= MAX_GAP_DAYS)]
        if cands:
            s = min(cands, key=lambda s: abs(date.fromisoformat(s.day) - date.fromisoformat(day)))
            return s.by_ref[key], {"kind": s.kind, "snapshot": s.day, "source": snapshot_source_id(s), "approx": True}
        return [], None

    _routes = {}

    def route_cache(p: Period):
        k = tuple(p.via)
        if k not in _routes:
            _routes[k] = rails.route(p.via)
        return _routes[k]

    if clean and SITE.exists():
        shutil.rmtree(SITE)
    (SITE / "data" / "annee").mkdir(parents=True, exist_ok=True)
    (SITE / "data" / "ligne").mkdir(parents=True, exist_ok=True)
    (SITE / "ligne").mkdir(parents=True, exist_ok=True)

    events = build_events(lineages)

    # ---- cartes annuelles
    line_years: dict[str, dict] = {lid: {} for lid in lineages}
    first_snap_day = snaps[0].day if snaps else None
    year_index = []
    for y, (day, snap) in years.items():
        lines_out, feats = [], []
        season = season_for(seasons, day)
        for lin in lineages.values():
            for p in lin.periods:
                if not p.start and not p.start_known:
                    continue
                if not p.active(day):
                    continue
                fs, geo = geometry_for(p, day, snap)
                colour, text = colour_of(p)
                sl = season["by_ref"].get(snap_key(p)) if season else None
                if sl and not p.colour and sl.get("colour") and not (lin.is_open and snap_key(p) in gtfs_colours):
                    colour = sl["colour"]
                # terminus « actuels » (fiche Wikipédia du jour) appliqués à une année ancienne
                current_termini = (p is lin.current and not p.end and first_snap_day and day < first_snap_day
                                   and p.sources[:1] in (["wp-bus"], ["wp-chronobus"])
                                   and (not p.start_known or (iso(p.start) or "") < first_snap_day))
                entry = {
                    "id": lin.id, "ref": p.ref, "mode": lin.mode, "category": lin.category,
                    "colour": colour, "text": text, "termini": [t for t in p.termini if t],
                    "termini_current": bool(current_termini),
                    "geo": geo, "auto": bool(lin.raw.get("auto")),
                }
                if sl and sl.get("termini"):
                    # terminus de l'époque d'après la liste saisonnière archivée
                    entry["termini"] = sl["termini"]
                    entry["termini_current"] = False
                    entry["termini_source"] = season["source"]
                elif season and len(season["by_ref"]) > 40 and lin.mode != "ferry":
                    entry["not_in_season"] = season["source"]
                lines_out.append(entry)
                if fs:
                    coords = merge_geoms(fs)
                    feats.append({"type": "Feature", "properties": {
                        "id": lin.id, "ref": p.ref, "mode": lin.mode, "colour": colour, "approx": geo["approx"]},
                        "geometry": {"type": "MultiLineString", "coordinates": coords}})
                    line_years[lin.id][y] = {"day": day, "period": p.index, "geo": geo, "coords": coords,
                                             "variants": main_variants(fs), "stops": all_stops(fs)}
                else:
                    line_years[lin.id][y] = {"day": day, "period": p.index, "geo": None}
                if entry.get("termini_source"):
                    line_years[lin.id][y]["termini"] = entry["termini"]
                    line_years[lin.id][y]["termini_source"] = entry["termini_source"]
                break
        stops = {}
        for f in feats:
            for st in line_years[f["properties"]["id"]][y]["stops"]:
                k = fold(st["name"]) or str(st["coord"])
                stops.setdefault(k, {"name": st["name"], "coord": st["coord"], "lines": []})
                if f["properties"]["ref"] not in stops[k]["lines"]:
                    stops[k]["lines"].append(f["properties"]["ref"])
        lines_out.sort(key=sort_key)
        write_json(SITE / "data" / "annee" / f"{y}.json", {
            "year": y, "date": day, "snapshot": snap.day if snap else None,
            "season": {"source": season["source"], "title": sources.get(season["source"], {}).get("title"),
                       "url": sources.get(season["source"], {}).get("url")} if season else None,
            "snapshot_kind": snap.kind if snap else None,
            "lines": lines_out,
            "geojson": {"type": "FeatureCollection", "features": feats},
            "stops": [{"n": s["name"], "c": s["coord"], "l": s["lines"]} for s in stops.values() if s["name"]],
            "events": [e for e in events if e["date"] and e["date"][:4] == str(y)],
        }, compact=True)
        year_index.append({"year": y, "date": day, "lines": len(lines_out), "with_geometry": len(feats),
                           "snapshot": snap.day if snap else None})
        print(f"{y} ({day}) : {len(lines_out)} lignes, {len(feats)} tracées")

    # ---- fiches lignes
    index_entries = []
    for lin in lineages.values():
        if not lin.periods or all(not p.start and not p.start_known for p in lin.periods) and lin.raw.get("auto") and not line_years[lin.id]:
            continue
        geoms, years_out = {}, {}
        for y, info in sorted(line_years[lin.id].items()):
            if info.get("geo"):
                h = hashlib.sha1(json.dumps(info["coords"]).encode()).hexdigest()[:12]
                geoms.setdefault(h, info["coords"])
                years_out[y] = {k: v for k, v in info.items() if k != "coords"} | {"g": h}
            else:
                years_out[y] = info
        data = lineage_json(lin, colour_of, events, lineages)
        data["years"] = years_out
        data["geoms"] = geoms
        write_json(SITE / "data" / "ligne" / f"{lin.id}.json", data, compact=True)
        render_line_page(lin, data, sources, colour_of)
        cur = lin.current
        c, t = colour_of(cur)
        index_entries.append({
            "id": lin.id, "ref": cur.ref, "refs": list(dict.fromkeys(p.ref for p in lin.periods)),
            "mode": lin.mode, "category": lin.category, "colour": c, "text": t,
            "open": lin.is_open, "start": lin.periods[0].start, "end": cur.end,
            "termini": [x for x in cur.termini if x], "auto": bool(lin.raw.get("auto")),
        })
    index_entries.sort(key=sort_key)
    write_json(SITE / "data" / "index.json", {"years": year_index, "lines": index_entries,
                                               "generated": date.today().isoformat()}, compact=True)
    render_static(index_entries, years, sources, events)
    print(f"Site généré dans {SITE} : {len(index_entries)} lignes")


def sort_key(e: dict):
    order = {"tram": 0, "busway": 1}
    r = e["ref"]
    cat = 2 if r.startswith("C") else 3 if r.isdigit() else 4
    num = int(re.sub(r"\D", "", r) or 999)
    return (order.get(e["mode"], cat), num, r, e.get("start") or "")


# --------------------------------------------------------------------------- historique

def build_events(lineages: dict[str, Lineage]) -> list[dict]:
    ev = []
    for lin in lineages.values():
        if lin.raw.get("auto"):
            continue
        ps = lin.periods
        for i, p in enumerate(ps):
            if i == 0:
                if p.start and p.start_known:
                    ev.append({"date": p.start, "id": lin.id, "type": "creation", "ref": p.ref,
                               "text": f"Création de la ligne {p.ref} ({' ↔ '.join(t for t in p.termini if t)})",
                               "sources": p.sources})
            else:
                q = ps[i - 1]
                if q.ref != p.ref:
                    text = f"La ligne {q.ref} devient la ligne {p.ref}"
                    typ = "renumerotation"
                else:
                    text = f"Ligne {p.ref} : modification ({' ↔ '.join(t for t in p.termini if t)})"
                    typ = "modification"
                if p.notes:
                    text += f" — {p.notes}"
                ev.append({"date": p.start, "id": lin.id, "type": typ, "ref": p.ref, "from": q.ref,
                           "text": text, "sources": p.sources})
        last = ps[-1]
        if last.end:
            succ = lin.raw.get("successors") or []
            text = f"Suppression de la ligne {last.ref}"
            if last.notes:
                text += f" — {last.notes}"
            ev.append({"date": last.end, "id": lin.id, "type": "suppression", "ref": last.ref,
                       "text": text, "successors": succ, "sources": last.sources})
    ev.sort(key=lambda e: e["date"] or "")
    return ev


def lineage_json(lin: Lineage, colour_of, events, lineages) -> dict:
    preds = [l.id for l in lineages.values() if lin.periods and lin.periods[0].ref and
             any(s == lin.periods[0].ref for s in (l.raw.get("successors") or []))
             and l.periods and l.periods[-1].end and lin.periods[0].start and l.periods[-1].end <= (iso(lin.periods[0].start) or "")]
    succ_ids = []
    for s in lin.raw.get("successors") or []:
        for l in lineages.values():
            if any(p.ref == s and (not lin.current.end or (iso(p.start) or "9999") >= iso(lin.current.end, end=True)[:4]) for p in l.periods) \
                    and not l.raw.get("auto"):
                succ_ids.append(l.id)
                break
    periods = []
    for p in lin.periods:
        c, t = colour_of(p)
        periods.append({"ref": p.ref, "start": p.start, "start_known": p.start_known, "end": p.end,
                        "colour": c, "text": t, "termini": [x for x in p.termini if x], "notes": p.notes,
                        "via": p.via, "sources": p.sources})
    return {
        "id": lin.id, "mode": lin.mode, "category": lin.category, "auto": bool(lin.raw.get("auto")),
        "periods": periods, "history": lin.raw.get("history") or [],
        "description": lin.raw.get("description"), "towns": lin.raw.get("towns"),
        "length_km": lin.raw.get("length_km"), "stops_count": lin.raw.get("stops_count"),
        "successors": succ_ids, "successor_refs": lin.raw.get("successors") or [], "predecessors": preds,
        "events": [e for e in events if e["id"] == lin.id],
    }


# --------------------------------------------------------------------------- sources

def load_sources(snaps: list[Snapshot], rails: RailGraph | None) -> dict:
    src = {}
    for path in sorted((DATA / "sources").glob("*.yaml")):
        src.update(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    for s in snaps:
        if s.kind == "osm":
            src[snapshot_source_id(s)] = {
                "type": "osm", "title": f"OpenStreetMap — relations de lignes au {fr_date(s.day)} (historique Overpass)",
                "url": "https://www.openstreetmap.org/copyright", "license": s.meta.get("license")}
        else:
            src[snapshot_source_id(s)] = {
                "type": "gtfs", "title": f"GTFS Naolib (offre théorique) téléchargé le {fr_date(s.day)}",
                "url": s.meta.get("url"), "page": "https://transport.data.gouv.fr/datasets/reseau-de-transports-collectifs-naolib",
                "license": s.meta.get("license")}
    if rails:
        src["osm-infra-tram"] = {"type": "osm", "title": f"OpenStreetMap — voies et stations de tramway au {fr_date(rails.meta['snapshot'])}",
                                 "url": "https://www.openstreetmap.org/copyright", "license": rails.meta.get("license")}
    return src


def source_link(s: str, sources: dict) -> str:
    if s in sources:
        e = sources[s]
        return f'<a href="{esc(e.get("url"))}" rel="noopener">{esc(e["title"])}</a>'
    if s.startswith("http"):
        label = re.sub(r"^https?://(www\.)?", "", s)
        label = label if len(label) < 70 else label[:67] + "…"
        out = f'<a href="{esc(s)}" rel="noopener">{esc(label)}</a>'
        if s.startswith(ARCHIVE_PREFIXES):
            out += f' (<a href="https://web.archive.org/web/2020/{esc(s)}" rel="noopener">archive</a>)'
        return out
    return esc(s)


def sources_html(lst: list, sources: dict) -> str:
    if not lst:
        return ""
    return '<ul class="src">' + "".join(f"<li>{source_link(s, sources)}</li>" for s in dict.fromkeys(lst)) + "</ul>"


# --------------------------------------------------------------------------- pages

def page(title: str, body: str, *, depth: int = 0, extra_head: str = "", scripts: str = "") -> str:
    tpl = (TEMPLATES / "page.html").read_text(encoding="utf-8")
    root = "../" * depth
    return (tpl.replace("{{title}}", esc(title)).replace("{{root}}", root)
            .replace("{{head}}", extra_head).replace("{{body}}", body).replace("{{scripts}}", scripts)
            .replace("{{generated}}", date.today().isoformat()))


def badge(ref: str, colour: str, text: str, href: str | None = None) -> str:
    inner = f'<span class="badge" style="background:{esc(colour)};color:{esc(text)}">{esc(ref)}</span>'
    return f'<a href="{href}" class="badge-link">{inner}</a>' if href else inner


def render_line_page(lin: Lineage, data: dict, sources: dict, colour_of) -> None:
    cur = data["periods"][-1]
    refs = list(dict.fromkeys(p["ref"] for p in data["periods"]))
    title = f"Ligne {' → '.join(refs)}"
    rows = []
    for p in data["periods"]:
        start = fr_date(p["start"]) if p["start_known"] else (f"≤ {fr_date(p['start'])}" if p["start"] else "?")
        if not p["start_known"] and p["start"]:
            start += ' <span class="hint" title="Date d\'ouverture inconnue : première apparition dans les données">(1re trace)</span>'
        rows.append(
            f"<tr><td>{badge(p['ref'], p['colour'], p['text'])}</td><td>{start}</td>"
            f"<td>{fr_date(p['end']) if p['end'] else 'en service'}</td>"
            f"<td>{esc(' ↔ '.join(p['termini']))}{('<div class=notes>' + esc(p['notes']) + '</div>') if p['notes'] else ''}</td>"
            f"<td>{sources_html(p['sources'], sources)}</td></tr>")
    hist = "".join(f"<div class=hist><p>{esc(h['text'])}</p>{sources_html(h.get('sources', []), sources)}</div>"
                   for h in data["history"])
    rel = []
    for pid in data["predecessors"]:
        rel.append(f'Remplace en partie : <a href="{esc(pid)}.html">{esc(pid)}</a>')
    if data["successor_refs"]:
        links = []
        for r in data["successor_refs"]:
            target = next((s for s in data["successors"] if s == r or s.endswith("-" + r)), None)
            links.append(f'<a href="{esc(target)}.html">{esc(r)}</a>' if target else esc(r))
        rel.append("Remplacée par : " + ", ".join(links))
    facts = []
    if data.get("towns"):
        facts.append(f"<li><b>Communes :</b> {esc(data['towns'])}</li>")
    if data.get("length_km"):
        facts.append(f"<li><b>Longueur :</b> {esc(data['length_km'])} km</li>")
    if data.get("stops_count"):
        facts.append(f"<li><b>Arrêts :</b> {esc(data['stops_count'])}</li>")
    if data.get("description"):
        facts.append(f"<li><b>Tracé :</b> {esc(data['description'])}</li>")
    auto = ('<p class="warn">Ligne présente dans les données (OpenStreetMap / GTFS) mais pas encore documentée '
            'dans <code>data/lines/</code>.</p>') if data["auto"] else ""
    body = f"""
<header class="line-head">
  <div class="refs">{''.join(badge(p['ref'], p['colour'], p['text']) for p in dedupe_periods(data['periods']))}</div>
  <div><h1>{esc(title)}</h1><p class="sub">{esc(lin.category)} · {esc(' ↔ '.join(cur['termini']))}
  · {'en service' if not cur['end'] else 'supprimée le ' + fr_date(cur['end'])}</p></div>
</header>
{auto}
<section class="grid">
  <div>
    <div id="linemap" class="linemap"></div>
    <div class="year-pick"><label>Tracé : <select id="yearsel"></select></label> <span id="geoinfo"></span></div>
    <h2>Arrêts</h2>
    <div id="stops" class="stops"></div>
  </div>
  <div>
    <h2>Chronologie</h2>
    <table class="periods"><thead><tr><th>N°</th><th>Du</th><th>Au</th><th>Itinéraire</th><th>Sources</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table>
    {('<p class=rel>' + '<br>'.join(rel) + '</p>') if rel else ''}
    {('<ul class=facts>' + ''.join(facts) + '</ul>') if facts else ''}
    {('<h2>Historique</h2>' + hist) if hist else ''}
  </div>
</section>
"""
    scripts = f'<script>window.LINE_ID = {json.dumps(lin.id)};</script><script src="../assets/line.js"></script>'
    (SITE / "ligne" / f"{lin.id}.html").write_text(page(title, body, depth=1, scripts=scripts), encoding="utf-8")


def dedupe_periods(periods):
    out, seen = [], set()
    for p in periods:
        if p["ref"] in seen:
            continue
        seen.add(p["ref"])
        out.append(p)
    return out


def render_static(entries, years, sources, events) -> None:
    shutil.copytree(TEMPLATES / "assets", SITE / "assets", dirs_exist_ok=True)
    y0, y1 = min(years), max(years)
    body = (TEMPLATES / "index.body.html").read_text(encoding="utf-8").replace("{{y0}}", str(y0)).replace("{{y1}}", str(y1))
    (SITE / "index.html").write_text(page("Le réseau TAN / Naolib au fil du temps", body,
                                          scripts='<script src="assets/map.js"></script>'), encoding="utf-8")

    groups: dict[str, list] = {}
    for e in entries:
        key = "En service" if e["open"] else "Lignes disparues"
        groups.setdefault(key, []).append(e)
    parts = []
    for g in ("En service", "Lignes disparues"):
        items = []
        for e in groups.get(g, []):
            span = f"{fr_date(e['start'])[-4:] if e['start'] else '?'} – {fr_date(e['end'])[-4:] if e['end'] else ''}"
            items.append(
                f'<li data-mode="{esc(e["mode"])}"><a href="ligne/{esc(e["id"])}.html">'
                f'{"".join(badge(r, e["colour"], e["text"]) for r in e["refs"][-3:])}'
                f'<span class="t">{esc(" ↔ ".join(e["termini"]))}</span><span class="y">{span}</span>'
                f'{"<span class=auto>non documentée</span>" if e["auto"] else ""}</a></li>')
        parts.append(f"<h2>{g} ({len(items)})</h2><ul class=lines>{''.join(items)}</ul>")
    (SITE / "lignes.html").write_text(page("Toutes les lignes", "<h1>Toutes les lignes</h1>" + "".join(parts)),
                                      encoding="utf-8")

    ev_rows = "".join(
        f'<li><time>{fr_date(e["date"])}</time> <a href="ligne/{esc(e["id"])}.html">{esc(e["text"])}</a></li>'
        for e in reversed(events) if e["date"])
    (SITE / "chronologie.html").write_text(page("Chronologie", f"<h1>Chronologie du réseau</h1><ul class=timeline>{ev_rows}</ul>"),
                                           encoding="utf-8")

    src_rows = []
    for k, s in sources.items():
        src_rows.append(f"<tr><td><code>{esc(k)}</code></td><td>{source_link(k, sources)}"
                        f"{'<br><small>révision du ' + esc(s.get('revision_date')) + '</small>' if s.get('revision_date') else ''}"
                        f"</td><td>{esc(s.get('license', ''))}</td></tr>")
    body = (TEMPLATES / "sources.body.html").read_text(encoding="utf-8").replace("{{rows}}", "".join(src_rows))
    (SITE / "sources.html").write_text(page("Sources", body), encoding="utf-8")
    (SITE / ".nojekyll").write_text("")


if __name__ == "__main__":
    build()
