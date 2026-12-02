"""Télécharge le wikicode des articles Wikipédia utilisés comme sources.

Chaque article est figé sur une révision précise (oldid) : le lien permanent
est enregistré dans data/sources/wikipedia.yaml pour que chaque fait importé
puisse citer exactement la version lue.

Texte Wikipédia : CC BY-SA 4.0.
"""
from __future__ import annotations

import json
from datetime import date

import yaml

from common import CACHE, DATA, http_get

API = "https://fr.wikipedia.org/w/api.php"

ARTICLES = {
    "wp-bus": "Liste des lignes de bus de Nantes",
    "wp-chronobus": "Chronobus",
    "wp-tram": "Tramway de Nantes",
    "wp-tram1": "Ligne 1 du tramway de Nantes",
    "wp-tram2": "Ligne 2 du tramway de Nantes",
    "wp-tram3": "Ligne 3 du tramway de Nantes",
    "wp-busway": "Busway de Nantes",
    "wp-busway4": "Ligne 4 du Busway de Nantes",
    "wp-busway5": "Ligne 5 du Busway de Nantes",
    "wp-busway8": "Ligne 8 du Busway de Nantes",
    "wp-histoire": "Histoire des transports en commun de Nantes",
    "wp-autobus": "Autobus de Nantes",
    "wp-navibus": "Navibus",
    "wp-tc": "Transports en commun de l'agglomération nantaise",
}


def main() -> None:
    sources = {}
    for key, title in ARTICLES.items():
        raw = http_get(API, params={
            "action": "query", "prop": "revisions", "titles": title, "redirects": 1,
            "rvprop": "ids|timestamp|content", "rvslots": "main", "format": "json", "formatversion": 2,
        }, cache_name=f"wikipedia-{key}.json")
        page = json.loads(raw)["query"]["pages"][0]
        if "missing" in page:
            print(f"{title}: absent")
            continue
        rev = page["revisions"][0]
        (CACHE / "wikipedia").mkdir(parents=True, exist_ok=True)
        (CACHE / "wikipedia" / f"{key}.wiki").write_text(rev["slots"]["main"]["content"], encoding="utf-8")
        sources[key] = {
            "type": "wikipedia",
            "title": f"Wikipédia — {page['title']}",
            "url": f"https://fr.wikipedia.org/w/index.php?title={page['title'].replace(' ', '_')}&oldid={rev['revid']}",
            "revision": rev["revid"],
            "revision_date": rev["timestamp"][:10],
            "accessed": date.today().isoformat(),
            "license": "CC BY-SA 4.0",
        }
        print(f"{key}: {page['title']} rev {rev['revid']} ({rev['timestamp'][:10]})")
    out = DATA / "sources" / "wikipedia.yaml"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.safe_dump(sources, allow_unicode=True, sort_keys=False), encoding="utf-8")


if __name__ == "__main__":
    main()
