# Nantes TC — le réseau tram/bus de Nantes au fil du temps

Site statique présentant l'évolution du réseau de transports en commun nantais (TAN puis Naolib) :
carte par année, fiche détaillée de chaque ligne (itinéraire, arrêts, historique des renumérotations).

- `data/` : données éditables et **sourcées** (chaque fait porte une référence dans `sources`).
- `scripts/` : collecteurs (GTFS archivés, OpenStreetMap, Wayback Machine) et transformateur qui génère `site/`.
- Publication : GitHub Pages via GitHub Actions.
