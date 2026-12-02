# Nantes TC — le réseau tram/bus de Nantes au fil du temps

Site statique sur l'évolution du réseau de transports en commun nantais (TAN puis Naolib) :

- **carte par année** (1985 → aujourd'hui), avec curseur, lecture animée et événements de l'année ;
- **fiche par ligne** : chronologie des numéros (ex. 22 → C6, 25 → 20 → C20, C5 → Busway 5), terminus,
  tracé et arrêts pour chaque année disponible, historique et sources ;
- **chronologie** générale et page **sources**.

Projet non officiel, sans lien avec la Semitan ni Naolib.

## Organisation

```
data/                     données (versionnées, éditables, sourcées)
  lines/*.yaml            une « lignée » par fichier : périodes (numéro, dates, terminus, couleur, sources)
  osm/<date>.geojson      instantanés OpenStreetMap (tracés + arrêts) au 1er octobre de chaque année
  osm/infra/tram.geojson  voies de tram actuelles (reconstitution des tracés tram avant 2012)
  gtfs/<date>.geojson     GTFS officiel Naolib (état actuel)
  seasons/*.yaml          listes des lignes par service saisonnier 2005-2011 (TAN'Express, Wayback Machine)
  wayback/*.yaml          tableau des anciennes lignes (Omnibus Nantes, Wayback Machine)
  sources/*.yaml          registre des sources (révisions Wikipédia figées, URL Wayback horodatées)
scripts/                  collecteurs, importeurs et transformateur
templates/                gabarits HTML/CSS/JS du site
site/                     sortie générée (non versionnée)
```

Chaque période de `data/lines/*.yaml` porte une liste `sources` : soit une clé du registre
(`wp-bus`, `omnibus-anciennes`, `tanexpress-hiver20102011`, `osm-2015-10-01`…), soit une URL.

## Pipeline

```sh
uv venv .venv && uv pip install -p .venv -r requirements.txt

# collecte (résultats bruts dans cache/, non versionné)
.venv/bin/python scripts/fetch_wikipedia.py   # articles Wikipédia → data/sources/wikipedia.yaml
.venv/bin/python scripts/fetch_osm.py         # instantanés OSM annuels (Overpass « attic », lent)
.venv/bin/python scripts/fetch_infra.py       # voies de tram actuelles
.venv/bin/python scripts/fetch_gtfs.py        # dernier GTFS Naolib archivé par transport.data.gouv.fr
.venv/bin/python scripts/fetch_wayback.py     # TAN'Express et Omnibus Nantes via la Wayback Machine

# import dans data/lines (n'écrase pas les fiches existantes sans --force)
.venv/bin/python scripts/import_wikipedia.py
.venv/bin/python scripts/import_omnibus.py

# transformation → site/
.venv/bin/python scripts/build.py
python3 -m http.server -d site 8000
```

Les fiches tram et Busway (`tram-*.yaml`, `busway-*.yaml`) sont saisies à la main d'après Wikipédia ;
le champ `via` liste les stations-étapes servant à reconstituer le tracé sur les voies actuelles.

La publication est faite par GitHub Actions (`.github/workflows/pages.yml`) : à chaque push sur `main`,
`scripts/build.py` régénère le site à partir de `data/` et le déploie sur GitHub Pages.

## Limites connues

- Avant 2012, aucun tracé de bus n'est dessiné (seuls les dates et terminus sont connus).
- Les tracés tram d'avant 2012 sont reconstitués sur les voies actuelles : les sections disparues
  (ancien tracé de Bellevue avant 2000) sont approximatives.
- OpenStreetMap est contributif : un instantané peut être en retard sur une restructuration
  (ex. en octobre 2013, la C6 y figure encore sous le n° 22 ; c'est alors indiqué).

## Licences des données

- Wikipédia : CC BY-SA 4.0 ; OpenStreetMap : ODbL (© contributeurs OpenStreetMap) ;
  GTFS Naolib / Nantes Métropole : ODbL. Les pages archivées restent la propriété de leurs auteurs
  (TAN'Express, Omnibus Nantes) : seuls des faits (numéros, terminus, dates) en sont extraits, avec lien.
