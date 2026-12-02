"""Conversion du wikicode (modèles français courants) en texte brut et en dates ISO."""
from __future__ import annotations

import re

import mwparserfromhell as mwp

MONTHS = {m: i for i, m in enumerate(
    "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split(), 1)}
MONTHS["fevrier"] = 2
MONTHS["aout"] = 8
MONTHS["decembre"] = 12
MONTHS["1er"] = None  # garde-fou


def _date_parts(tpl) -> list[str]:
    parts = []
    for p in tpl.params:
        if p.showkey:
            continue
        parts.extend(str(p.value).strip().split())
    return [p for p in parts if p]


def parse_date(text: str) -> str | None:
    """« {{date|24|août|2015}} », « 7 janvier 1985 », « 2012 » → ISO (AAAA[-MM[-JJ]])."""
    if not text:
        return None
    code = mwp.parse(text)
    for tpl in code.filter_templates(recursive=True):
        if tpl.name.strip().lower() in ("date", "date-", "date de naissance"):
            parts = _date_parts(tpl)
            iso = _parts_to_iso(parts)
            if iso:
                return iso
    plain = strip(text)
    m = re.search(r"(\d{1,2}|1er)?\s*([a-zéû]+)?\s*(\d{4})", plain, re.I)
    if m:
        return _parts_to_iso([x for x in m.groups() if x])
    return None


def _parts_to_iso(parts: list[str]) -> str | None:
    day = month = year = None
    for p in parts:
        pl = p.lower()
        if re.fullmatch(r"\d{4}", p):
            year = int(p)
        elif pl in MONTHS and MONTHS[pl]:
            month = MONTHS[pl]
        elif re.fullmatch(r"\d{1,2}", p) or pl == "1er":
            day = 1 if pl == "1er" else int(p)
    if not year:
        return None
    if month and day:
        return f"{year:04d}-{month:02d}-{day:02d}"
    if month:
        return f"{year:04d}-{month:02d}"
    return f"{year:04d}"


def _render_template(tpl) -> str:
    name = tpl.name.strip().lower()
    pos = [str(p.value).strip() for p in tpl.params if not p.showkey]
    if name in ("date", "date-"):
        return " ".join(_date_parts(tpl))
    if name == "heure":
        return f"{pos[0]} h {pos[1]}" if len(pos) >= 2 else (f"{pos[0]} h" if pos else "")
    if name in ("nobr", "nowrap", "blanc", "noir", "centrer", "lang", "nb"):
        return strip(pos[-1]) if pos else ""
    if name in ("unité", "unite"):
        return " ".join(strip(p) for p in pos[:2])
    if name == "nombre":
        return " ".join(strip(p) for p in pos[:2])
    if name in ("-", ","):
        return ", " if name == "," else " · "
    if name == "n°":
        return "n° " + (pos[0] if pos else "")
    return ""  # Correspondances, refs, etc. : ignorés


def strip(text: str) -> str:
    """Wikicode → texte brut lisible."""
    text = re.sub(r"<ref[^>]*/>", "", text)
    text = re.sub(r"<ref[^>]*>.*?</ref>", "", text, flags=re.S)
    text = re.sub(r"<br\s*/?>", " ", text)
    text = re.sub(r"'{2,}", "", text)
    code = mwp.parse(text)
    for _ in range(10):  # modèles imbriqués : on remplace des feuilles vers la racine
        leaves = [t for t in code.filter_templates(recursive=True)
                  if not any(p.value.filter_templates() for p in t.params)]
        if not leaves:
            break
        for tpl in leaves:
            try:
                code.replace(tpl, _render_template(tpl))
            except ValueError:
                pass
    out = code.strip_code(normalize=True, collapse=True, keep_template_params=False)
    out = re.sub(r"'''?", "", out)
    out = re.sub(r"<[^>]+>", "", out)
    return re.sub(r"[ \t]+", " ", out).strip()


def ref_urls(text: str) -> list[str]:
    """URLs citées dans les <ref> d'un fragment (sources secondaires)."""
    urls = []
    for ref in re.findall(r"<ref[^>/]*>(.*?)</ref>", text, flags=re.S):
        for u in re.findall(r"url\s*=\s*([^|}\s]+)", ref) + re.findall(r"\[(https?://[^\s\]]+)", ref):
            if u not in urls:
                urls.append(u)
    return urls


def _urls_in(ref_body: str) -> list[str]:
    found = re.findall(r"url\s*=\s*([^|}\s]+)", ref_body) + re.findall(r"\[(https?://[^\s\]]+)", ref_body)
    out = []
    for u in found:
        if u not in out:
            out.append(u)
    return out


def ref_map(article: str) -> dict[str, list[str]]:
    """Nom de référence → URLs, pour résoudre les <ref name="x" /> réutilisées."""
    refs = {}
    for name, body in re.findall(r"<ref\s+name\s*=\s*\"?([^\">/]+?)\"?\s*>(.*?)</ref>", article, flags=re.S):
        refs[name.strip()] = _urls_in(body)
    return refs


def cited_urls(fragment: str, refs: dict[str, list[str]]) -> list[str]:
    urls = ref_urls(fragment)
    for name in re.findall(r"<ref\s+name\s*=\s*\"?([^\">/]+?)\"?\s*/>", fragment):
        for u in refs.get(name.strip(), []):
            if u not in urls:
                urls.append(u)
    return urls
