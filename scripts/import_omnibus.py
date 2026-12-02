"""Enrichit data/lines/*.yaml avec le tableau des anciennes lignes d'Omnibus Nantes
(data/wayback/omnibus-anciennes-lignes.yaml, issu de fetch_wayback.py).

- période existante (même numéro, même date de dernier service à ±7 jours) :
  complète la date de mise en service, la couleur, et ajoute la source ;
- ligne absente : crée une lignée « <num>-<année de fin> », rattachée comme
  prédécesseur à une ligne actuelle si l'historique de celle-ci dit
  « remplacé la ligne <num> » et qu'elle ouvre le lendemain.

Ne modifie jamais une valeur déjà renseignée.
"""
from __future__ import annotations

import re
from datetime import date

import yaml

from common import DATA

SRC = "omnibus-anciennes"
HEADER = "# Généré/enrichi par scripts/import_wikipedia.py et import_omnibus.py — peut être corrigé à la main.\n"


def days(a: str | None, b: str | None) -> int:
    if not a or not b or len(a) != 10 or len(b) != 10:
        return 10 ** 6
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def main() -> None:
    rows = yaml.safe_load((DATA / "wayback" / "omnibus-anciennes-lignes.yaml").read_text(encoding="utf-8"))["lines"]
    files = {p: yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted((DATA / "lines").glob("*.yaml"))}
    changed = set()
    created = 0
    for row in rows:
        ref = row["ref"]
        match = None
        for path, lin in files.items():
            for n in lin.get("names", []):
                if str(n["ref"]).upper() == ref and days(n.get("end"), row["end"]) <= 7:
                    match = (path, n)
        if match:
            path, n = match
            touched = False
            if not n.get("start") and row["start"]:
                n["start"] = row["start"]
                touched = True
            if not n.get("colour") and row["colour"]:
                n["colour"] = row["colour"]
                touched = True
            if row.get("notes") and row["notes"] not in (n.get("notes") or ""):
                n["notes"] = ((n.get("notes") or "") + " " + row["notes"]).strip()
                touched = True
            if SRC not in n.setdefault("sources", []):
                n["sources"].insert(1, SRC)
                touched = True
            if touched:
                changed.add(path)
            continue
        period = {k: v for k, v in {
            "ref": ref, "start": row["start"], "end": row["end"], "colour": row["colour"],
            "termini": row["termini"][:2], "notes": row.get("notes"), "sources": [SRC]}.items() if v}
        # prédécesseur d'une ligne existante ?
        host = None
        for path, lin in files.items():
            first = lin["names"][0]
            hist = " ".join(h.get("text", "") for h in lin.get("history") or [])
            if re.search(rf"remplac\w* (?:l'ancienne |la )?ligne {re.escape(ref)}\b", hist) and \
                    days(first.get("start"), row["end"]) <= 2:
                host = path
        if host:
            files[host]["names"].insert(0, period)
            changed.add(host)
            continue
        lid = f"{ref}-{(row['end'] or 'x')[:4]}"
        path = DATA / "lines" / f"{re.sub(r'[^A-Za-z0-9-]', '_', lid)}.yaml"
        while path in files:
            lid += "b"
            path = DATA / "lines" / f"{lid}.yaml"
        files[path] = {"id": lid, "mode": "bus", "category": "Bus" if ref.isdigit() else "Autre",
                       "names": [period]}
        changed.add(path)
        created += 1
    for path in changed:
        path.write_text(HEADER + yaml.safe_dump(files[path], allow_unicode=True, sort_keys=False, width=110),
                        encoding="utf-8")
    print(f"{len(rows)} lignes Omnibus : {len(changed) - created} fiches enrichies, {created} créées")


if __name__ == "__main__":
    main()
