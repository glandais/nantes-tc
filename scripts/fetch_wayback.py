"""Sources archivées par la Wayback Machine (Internet Archive).

1. TAN'Express (site d'amateurs, disparu) : liste des lignes de chaque service
   saisonnier 2005 → 2011 → data/seasons/tanexpress-<saison>.yaml
   (numéro, terminus, couleur, date de création, remarques).
2. Omnibus Nantes (association) : tableau des anciennes lignes régulières
   → data/wayback/omnibus-anciennes-lignes.yaml (dates de mise en service et
   de dernier service).

Chaque fichier cite l'URL Wayback horodatée ; le registre des sources est
écrit dans data/sources/wayback.yaml.
"""
from __future__ import annotations

import gzip
import html
import re
from datetime import date

import yaml

from common import DATA, http_get
from wikitext import parse_date

WB = "https://web.archive.org/web/{ts}id_/{url}"

TANEXPRESS = {
    # saison: (horodatage Wayback, URL d'origine)
    "ete2005": ("20070105084026", "http://tanexpress.free.fr/lignestan/ete2005/index.html"),
    "hiver20052006": ("20070105084506", "http://tanexpress.free.fr/lignestan/hiver20052006/index.html"),
    "ete2006": ("20070105084034", "http://tanexpress.free.fr/lignestan/ete2006/index.html"),
    "hiver20062007": ("20070105084512", "http://tanexpress.free.fr/lignestan/hiver20062007/index.html"),
    "hiver20092010": ("20091222170711", "http://tanexpress.free.fr:80/lignestan/hiver20092010/"),
    "ete2010": ("20100701025450", "http://tanexpress.free.fr:80/lignestan/ete2010/"),
    "hiver20102011": ("20100822074028", "http://tanexpress.free.fr:80/lignestan/hiver20102011/"),
    "ete2011": ("20110724022010", "http://tanexpress.free.fr:80/lignestan/ete2011/"),
}
OMNIBUS = ("20220129191611",
           "http://omnibus-nantes.fr/reseau_tan/lignes/lignessupprimees/anciennes_lignes_regulieres.php")


def fetch(ts: str, url: str) -> str:
    raw = http_get(WB.format(ts=ts, url=url), cache_name=f"wayback-{ts}-{re.sub(r'[^A-Za-z0-9]+', '_', url)[-80:]}")
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def text(fragment: str) -> str:
    t = re.sub(r"<br\s*/?>", " ", fragment, flags=re.I)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"\s+", " ", t).strip()


def chunks(fragment: str) -> list[str]:
    """Morceaux de texte séparés par des balises de bloc (p, br, span…)."""
    parts = re.split(r"<(?:p|br|/p|span|/span|div|/div)\b[^>]*>", fragment, flags=re.I)
    return [x for x in (text(p) for p in parts) if x and x != "\xa0"]


def tds(row: str) -> list[tuple[str, str]]:
    return [(m.group(1), m.group(2)) for m in re.finditer(r"<td\b([^>]*)>(.*?)</td>", row, re.S | re.I)]


def season_dates(page: str) -> tuple[str | None, str | None]:
    m = re.search(r"du\s+(\d{1,2}(?:er)?\s+\w+\s+\d{4})\s+au\s+(\d{1,2}(?:er)?\s+\w+\s+\d{4})", text(page))
    if not m:
        return None, None
    return parse_date(m.group(1)), parse_date(m.group(2))


def parse_tanexpress(page: str) -> list[dict]:
    lines = []
    section = None
    for tm in re.finditer(r"<table\b.*?</table>", page, re.S | re.I):
        tbl = tm.group(0)
        before = text(page[max(0, tm.start() - 600):tm.start()])
        sec = re.findall(r"Les lignes (?:de |d')?[\wéèêà' ]+", before)
        if sec:
            section = sec[-1].strip()
        rows = re.findall(r"<tr\b.*?</tr>", tbl, re.S | re.I)
        if not rows:
            continue
        cells = tds(rows[0])
        if len(cells) < 3:
            continue
        ref = text(cells[0][1])
        if not re.fullmatch(r"[A-Z]{0,3}\d{0,3}[A-Z]?(?: ?P\+R| Express)?", ref) or not ref:
            continue
        colour = re.search(r'bgcolor="?#?([0-9A-Fa-f]{6})', cells[0][0])
        termini = chunks(cells[1][1])
        opened = parse_date(text(cells[2][1]).replace("-", " "))
        notes = []
        if len(rows) > 1:
            c2 = tds(rows[1])
            if c2:
                notes = [n.lstrip("» ").strip() for n in chunks(c2[0][1]) if n.strip("» ")]
        lines.append({
            "ref": ref, "termini": termini[:2] if len(termini) >= 2 else termini,
            "colour": "#" + colour.group(1).upper() if colour else None,
            "opened": opened, "notes": notes or None, "section": section,
        })
    return lines


def parse_rows(page: str) -> list[dict]:
    """Format ancien (2005-2007) : une ligne de tableau par ligne de bus, « A <> B »."""
    lines = []
    for row in re.findall(r"<tr\b.*?</tr>", page, re.S | re.I):
        cells = tds(row)
        if len(cells) < 3:
            continue
        ref = text(cells[0][1])
        trip = text(cells[1][1])
        if not ref or not re.fullmatch(r"[A-Z]{0,3}\d{0,3}[A-Z]?(?: ?P\+R| Express)?", ref) or not re.search(r"<>|>", trip):
            continue
        colour = re.search(r'bgcolor="?#?([0-9A-Fa-f]{6})', cells[0][0])
        termini = [t.strip() for t in re.split(r"\s*<>\s*|\s+>\s+", trip) if t.strip()]
        notes = text(cells[3][1]) if len(cells) > 3 else None
        lines.append({"ref": ref, "termini": termini[:2], "colour": "#" + colour.group(1).upper() if colour else None,
                      "opened": None, "notes": [notes] if notes and notes != "Aucun changement" else None,
                      "depot": text(cells[2][1]) or None})
    return lines


def approx_dates(season: str) -> tuple[str, str]:
    """Bornes approximatives d'un service saisonnier quand la page ne les donne pas."""
    m = re.fullmatch(r"ete(\d{4})", season)
    if m:
        return f"{m.group(1)}-07-05", f"{m.group(1)}-08-25"
    m = re.fullmatch(r"hiver(\d{4})(\d{4})", season)
    return f"{m.group(1)}-08-26", f"{m.group(2)}-07-04"


def parse_omnibus(page: str) -> list[dict]:
    out = []
    for row in re.findall(r"<tr>(.*?)</tr>", page, re.S):
        ref = re.search(r'ligne=([^"&]+)|indices/[^"]*/([^"/.]+)\.png', row)
        cells = tds(row)
        if not ref or len(cells) < 5:
            continue
        colour = re.search(r'bgcolor="?#?([0-9A-Fa-f]{6})', cells[0][0])
        dates = chunks(cells[3][1])
        obs = text(cells[4][1])
        out.append({
            "ref": (ref.group(1) or ref.group(2)).upper(),
            "termini": chunks(cells[1][1]),
            "operator": " / ".join(chunks(cells[2][1])),
            "start": parse_date(dates[0]) if dates else None,
            "end": parse_date(dates[1]) if len(dates) > 1 else None,
            "colour": "#" + colour.group(1).upper() if colour else None,
            "notes": obs or None,
        })
    return out


def main() -> None:
    sources = {}
    today = date.today().isoformat()
    (DATA / "seasons").mkdir(parents=True, exist_ok=True)
    for season, (ts, url) in TANEXPRESS.items():
        page = fetch(ts, url)
        start, end = season_dates(page)
        approx = not (start and end)
        if approx:
            start, end = approx_dates(season)
        lines = parse_tanexpress(page)
        if len(lines) < 10:
            lines = parse_rows(page)
        key = f"tanexpress-{season}"
        sources[key] = {"type": "wayback", "title": f"TAN'Express — Les lignes du réseau TAN ({season})",
                        "url": WB.format(ts=ts, url=url).replace("id_/", "/"), "original": url,
                        "archived": f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}", "accessed": today}
        (DATA / "seasons" / f"{key}.yaml").write_text(
            "# Liste des lignes d'un service saisonnier, d'après une page archivée (voir `source`).\n"
            + yaml.safe_dump({"source": key, "start": start, "end": end, "dates_approx": approx, "lines": lines},
                             allow_unicode=True, sort_keys=False, width=120), encoding="utf-8")
        print(f"{season}: {start} → {end}, {len(lines)} lignes")

    ts, url = OMNIBUS
    rows = parse_omnibus(fetch(ts, url))
    sources["omnibus-anciennes"] = {"type": "wayback", "title": "Omnibus Nantes — Anciennes lignes régulières",
                                    "url": WB.format(ts=ts, url=url).replace("id_/", "/"), "original": url,
                                    "archived": f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}", "accessed": today}
    (DATA / "wayback").mkdir(parents=True, exist_ok=True)
    (DATA / "wayback" / "omnibus-anciennes-lignes.yaml").write_text(
        "# Tableau des anciennes lignes régulières d'Omnibus Nantes (page archivée, voir `source`).\n"
        + yaml.safe_dump({"source": "omnibus-anciennes", "lines": rows}, allow_unicode=True, sort_keys=False, width=120),
        encoding="utf-8")
    print(f"omnibus: {len(rows)} anciennes lignes")
    (DATA / "sources" / "wayback.yaml").write_text(
        yaml.safe_dump(sources, allow_unicode=True, sort_keys=False), encoding="utf-8")


if __name__ == "__main__":
    main()
