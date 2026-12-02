"""Construit data/lines/*.yaml à partir des articles Wikipédia téléchargés.

Une « lignée » (fichier) regroupe les numéros successifs d'une même ligne
(ex. 22 → C6). Chaque période et chaque fait porte ses sources : la clé de
l'article (révision figée, voir data/sources/wikipedia.yaml) et les URL des
références citées par Wikipédia à cet endroit.

Les fichiers existants ne sont PAS écrasés (ils peuvent avoir été corrigés à la
main) sauf avec --force. Les lignes tram/busway sont gérées à la main
(data/lines/tram-*.yaml, busway-*.yaml) et ne sont jamais générées ici.

Usage : python scripts/import_wikipedia.py [--force]
"""
from __future__ import annotations

import re
import sys
from datetime import date, timedelta

import mwparserfromhell as mwp
import yaml

from common import CACHE, DATA
from wikitext import cited_urls, parse_date, ref_map, strip

LINES = DATA / "lines"
TRAM_LIKE = {"1", "2", "3", "4", "5", "6", "7", "8"}  # gérés manuellement
# Lignées fusionnées à la main dans un autre fichier (C5 → data/lines/busway-5.yaml)
MERGED = {"C5"}


def norm_ref(ref: str) -> str:
    return re.sub(r"\s+", "", strip(ref)).upper()


def category(ref: str) -> str:
    if ref.startswith("C"):
        return "Chronobus"
    if ref.startswith("E"):
        return "Express"
    if ref == "NA":
        return "Navette Aéroport"
    if ref in ("LCE", "LCN", "LCO"):
        return "Circuit de La Chapelle"
    if ref.startswith("L") and len(ref) == 2 or ref.startswith("N"):
        return "Luciole / nuit"
    if ref in TRAM_LIKE:
        return "Tramway/Busway"
    return "Bus"


def section_of(text: str, pos: int) -> str:
    heads = [m for m in re.finditer(r"^=+\s*(.*?)\s*=+\s*$", text[:pos], re.M)]
    return heads[-1].group(1) if heads else ""


def blocks(key: str) -> list[dict]:
    """Modèles {{Ligne de transport en commun}} d'un article."""
    text = (CACHE / "wikipedia" / f"{key}.wiki").read_text(encoding="utf-8")
    refs = ref_map(text)
    code = mwp.parse(text)
    out = []
    for tpl in code.filter_templates(recursive=True):
        if tpl.name.strip() != "Ligne de transport en commun":
            continue
        raw = str(tpl)
        get = lambda k: str(tpl.get(k).value).strip() if tpl.has(k) else ""  # noqa: E731
        ref = norm_ref(get("ligne_nom"))
        if "aeroport" in get("ligne_nom").lower() or "aéroport" in get("ligne_nom").lower():
            ref = "NA"  # Navette Aéroport (logo à la place du numéro)
        if not ref or "PX" in ref:
            continue
        body = get("desserte") + "\n" + get("autre")
        hist = re.search(r"'''Histoire\s*:?'''\s*:?(.*?)(?:\n\*\s*'''|\Z)", body, re.S)
        trace = re.search(r"'''Tracé\s*:?'''\s*:?(.*?)(?:\n\*\s*'''|\Z)", body, re.S)
        towns = re.search(r"'''Villes?\(?s?\)? desservies?\s*:?'''\s*:?(.*?)\n", body)
        sec = section_of(text, text.find(raw))
        out.append({
            "ref": ref,
            "colour": "#" + get("ligne_coul_fond").lstrip("#").upper() if get("ligne_coul_fond") else None,
            "text_colour": "#" + get("ligne_coul_texte").lstrip("#").upper() if get("ligne_coul_texte") else None,
            "termini": [strip(get("terminus1")), strip(get("terminus2"))],
            "start": parse_date(get("date_ouverture")),
            "end": parse_date(get("date_fermeture")),
            "length_km": _num(get("longueur")),
            "stops_count": _num(get("nb_arrets")),
            "towns": strip(towns.group(1)) if towns else None,
            "route_description": strip(trace.group(1)) if trace else None,
            "history": strip(hist.group(1)) if hist else None,
            "references": cited_urls(raw, refs),
            "source": key,
            "section": sec,
        })
    return out


def _num(v: str):
    m = re.search(r"\d+(?:[.,]\d+)?", strip(v))
    if not m:
        return None
    x = float(m.group(0).replace(",", "."))
    return int(x) if x.is_integer() else x


def old_lines(key: str = "wp-bus") -> list[dict]:
    """Tableaux « Anciennes lignes » (lignes régulières et navettes)."""
    text = (CACHE / "wikipedia" / f"{key}.wiki").read_text(encoding="utf-8")
    refs = ref_map(text)
    start = text.find("== Anciennes lignes ==")
    end = text.find("\n== ", start + 10)
    part = text[start:end]
    rows = []
    for table in re.findall(r"\{\|.*?\n\|\}", part, re.S):
        cap = re.search(r"^\|\+(.*)$", table, re.M)
        caption = strip(cap.group(1)) if cap else ""
        if not any(w in caption for w in ("régulières", "Navettes")):
            continue
        for raw_row in table.split("\n|-")[1:]:
            cells = _cells(raw_row)
            if len(cells) < 6:
                continue
            first = cells[0]
            colour = re.search(r"bgcolor\s*=\s*#?([0-9A-Fa-f]{6})", first)
            attrs = re.match(r"^[^{\[|]*=[^{\[|]*\|(.*)$", first, re.S)
            ref_txt = attrs.group(1) if attrs else first
            info = cells[5]
            rows.append({
                "ref": norm_ref(ref_txt),
                "colour": "#" + colour.group(1).upper() if colour else None,
                "termini": [strip(t) for t in re.split(r"↔|<>", cells[1])][:2],
                "route_note": strip(cells[1]),
                "operator": strip(cells[2]),
                "start": parse_date(cells[3]),
                "end": parse_date(cells[4]),
                "info": strip(info),
                "info_raw": info,
                "references": cited_urls(raw_row + table.split("\n|-")[0], refs),
                "kind": "Navette" if "Navettes" in caption else None,
            })
    return rows


def _cells(row: str) -> list[str]:
    cells = []
    for line in row.strip("\n").split("\n"):
        if line.startswith("|") and not line.startswith("|}") and not line.startswith("|+"):
            cells.extend(c.strip() for c in line[1:].split("||"))
        elif cells:
            cells[-1] += "\n" + line
    return cells


def successors(info_raw: str) -> tuple[str | None, list[str]]:
    """(successeur direct, successeurs partiels) d'après « Remplacée par … »."""
    m = re.search(r"Remplacée? (en partie )?par (la|les) (.*?)(?:\.|$)", info_raw, re.S)
    if not m:
        return None, []
    partial, article, tail = m.group(1), m.group(2), m.group(3)
    found = []
    for link in re.findall(r"\[\[[^\]|]*#Ligne ([A-Z]?\d+[A-Z]?)\|[^\]]*\]\]|ligne ([A-Z]?\d+)\b", tail):
        ref = (link[0] or link[1]).upper()
        if ref not in found:
            found.append(ref)
    if not found:
        return None, []
    if article == "la" and not partial:
        return found[0], []
    return None, found


def day_before(iso: str | None) -> str | None:
    if not iso or len(iso) != 10:
        return iso
    return (date.fromisoformat(iso) - timedelta(days=1)).isoformat()


def main(force: bool) -> None:
    current = {}
    for key in ("wp-bus", "wp-chronobus"):
        for b in blocks(key):
            if b["ref"] in TRAM_LIKE:
                continue
            # La C5 (fermée en 2020) est décrite dans « Ancienne ligne » du Chronobus
            current.setdefault(b["ref"], b)

    lineages: dict[str, dict] = {}
    for ref, b in current.items():
        lineages[ref] = {
            "id": ref,
            "mode": "bus",
            "category": category(ref),
            "names": [{
                "ref": ref,
                "start": b["start"],
                "end": b["end"],
                "colour": b["colour"],
                "text_colour": b["text_colour"],
                "termini": b["termini"],
                "sources": [b["source"]] + b["references"],
            }],
            "length_km": b["length_km"],
            "stops_count": b["stops_count"],
            "towns": b["towns"],
            "description": b["route_description"],
            "history": [{"text": b["history"], "sources": [b["source"]] + b["references"]}] if b["history"] else [],
            "successors": [],
        }

    olds = old_lines()
    # identifiants uniques pour les anciennes lignes (un même numéro a pu être réutilisé)
    pending = []
    for row in olds:
        direct, partial = successors(row["info_raw"])
        pending.append((row, direct, partial))

    def find_current_lineage(ref: str, after: str | None) -> str | None:
        """Lignée portant `ref` à la date `after` (ou ensuite)."""
        for lid, lin in lineages.items():
            for n in lin["names"]:
                if n["ref"] == ref and (not after or not n["end"] or n["end"] >= after):
                    return lid
        return None

    # On traite d'abord les fermetures les plus récentes : 20 → C20 avant 25 → 20.
    pending.sort(key=lambda t: t[0]["end"] or "", reverse=True)
    for row, direct, partial in pending:
        period = {
            "ref": row["ref"],
            "start": row["start"],
            "end": row["end"],
            "colour": row["colour"],
            "termini": row["termini"],
            "notes": row["info"] or None,
            "sources": ["wp-bus"] + row["references"],
        }
        target = find_current_lineage(direct, row["end"]) if direct else None
        if target:
            lin = lineages[target]
            first = lin["names"][0]
            if not first["start"] and row["end"]:
                first["start"] = _next_day(row["end"])
            lin["names"].insert(0, period)
            lin["names"].sort(key=lambda n: n["start"] or "0000")
            continue
        lid = f"{row['ref']}-{(row['end'] or 'x')[:4]}"
        while lid in lineages:
            lid += "b"
        lineages[lid] = {
            "id": lid,
            "mode": "bus",
            "category": row["kind"] or category(row["ref"]),
            "names": [period],
            "history": [],
            "successors": partial or ([direct] if direct else []),
        }

    LINES.mkdir(parents=True, exist_ok=True)
    written = 0
    for lid, lin in sorted(lineages.items()):
        if lid in MERGED:
            continue
        path = LINES / f"{_slug(lid)}.yaml"
        if path.exists() and not force:
            continue
        lin = {k: v for k, v in lin.items() if v not in (None, [], "")}
        for n in lin["names"]:
            for k in [k for k, v in n.items() if v in (None, [], "")]:
                del n[k]
        path.write_text(
            "# Généré par scripts/import_wikipedia.py — peut être corrigé à la main.\n"
            + yaml.safe_dump(lin, allow_unicode=True, sort_keys=False, width=110),
            encoding="utf-8",
        )
        written += 1
    print(f"{len(lineages)} lignées, {written} fichiers écrits")


def _next_day(iso: str) -> str:
    if len(iso) != 10:
        return iso
    return (date.fromisoformat(iso) + timedelta(days=1)).isoformat()


def _slug(lid: str) -> str:
    import unicodedata
    ascii_ = unicodedata.normalize("NFKD", lid).encode("ascii", "ignore").decode()
    return re.sub(r"_+", "_", re.sub(r"[^A-Za-z0-9-]", "_", ascii_)).strip("_")


if __name__ == "__main__":
    main("--force" in sys.argv)
