"""Outils partagés par les collecteurs et le transformateur."""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE = ROOT / "cache"  # téléchargements bruts, non versionnés
SITE = ROOT / "site"

USER_AGENT = "nantes-tc-history/0.1 (+https://github.com/ projet historique réseau TAN/Naolib)"

# Emprise de Nantes Métropole (sud, ouest, nord, est)
BBOX = (47.08, -1.85, 47.36, -1.33)


def http_get(url: str, *, params=None, data=None, cache_name: str | None = None,
             retries: int = 4, timeout: int = 400) -> bytes:
    """GET/POST avec cache disque et nouvelles tentatives."""
    key = cache_name or hashlib.sha1(
        (url + json.dumps(params, sort_keys=True) + json.dumps(data, sort_keys=True)).encode()
    ).hexdigest()
    path = CACHE / "http" / key
    if path.exists():
        return path.read_bytes()
    last = None
    for attempt in range(retries):
        try:
            if data is not None:
                r = requests.post(url, data=data, timeout=timeout, headers={"User-Agent": USER_AGENT})
            else:
                r = requests.get(url, params=params, timeout=timeout, headers={"User-Agent": USER_AGENT})
            if r.status_code == 200:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(r.content)
                return r.content
            last = f"HTTP {r.status_code}: {r.text[:200]}"
        except requests.RequestException as exc:  # pragma: no cover - réseau
            last = repr(exc)
        time.sleep(20 * (attempt + 1))
    raise RuntimeError(f"Échec de {url}: {last}")


def write_json(path: Path, obj, *, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        if compact and isinstance(obj, dict) and obj.get("type") == "FeatureCollection":
            # une entité par ligne : diffs git lisibles
            head = {k: v for k, v in obj.items() if k != "features"}
            fh.write(json.dumps(head, ensure_ascii=False)[:-1] + ',"features":[\n')
            fh.write(",\n".join(json.dumps(f, ensure_ascii=False, separators=(",", ":")) for f in obj["features"]))
            fh.write("\n]}")
        elif compact:
            json.dump(obj, fh, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def rnd(coord: float) -> float:
    """Précision ~1 m : suffisant pour l'affichage et allège les fichiers."""
    return round(coord, 5)


def simplify(pts: list, tol: float = 0.00002) -> list:
    """Douglas-Peucker itératif (tolérance en degrés, ~2 m)."""
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (x1, y1), (x2, y2) = pts[a], pts[b]
        dx, dy = x2 - x1, y2 - y1
        norm = (dx * dx + dy * dy) ** 0.5
        best, idx = -1.0, -1
        for i in range(a + 1, b):
            x, y = pts[i]
            d = abs(dy * x - dx * y + x2 * y1 - y2 * x1) / norm if norm else ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5
            if d > best:
                best, idx = d, i
        if best > tol:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [p for p, k in zip(pts, keep) if k]
