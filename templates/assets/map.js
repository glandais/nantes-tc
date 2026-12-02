// Carte annuelle du réseau.
(async function () {
  const map = L.map("map", { preferCanvas: true }).setView([47.218, -1.553], 12);
  TC.basemap(map);
  const linesLayer = L.layerGroup().addTo(map);
  const stopsLayer = L.layerGroup();
  const cache = {};
  const slider = document.getElementById("year");
  const label = document.getElementById("yearlabel");
  const list = document.getElementById("linelist");
  const evlist = document.getElementById("events");
  const info = document.getElementById("yearinfo");
  const byId = {};

  const family = (l) => {
    if (l.mode === "tram") return "tram";
    if (l.mode === "busway") return "busway";
    if (l.category === "Chronobus") return "chrono";
    if (["Bus", "Express"].includes(l.category) || /^\d+$/.test(l.ref)) return "bus";
    return "other";
  };
  const enabled = () => new Set([...document.querySelectorAll(".filters input[data-f]")].filter(i => i.checked).map(i => i.dataset.f));

  async function load(y) {
    if (!cache[y]) cache[y] = await TC.json(`data/annee/${y}.json`);
    return cache[y];
  }

  async function show(y) {
    label.textContent = y;
    history.replaceState(null, "", `#${y}`);
    const d = await load(y);
    if (+slider.value !== y) return;
    const on = enabled();
    linesLayer.clearLayers(); stopsLayer.clearLayers();
    Object.keys(byId).forEach(k => delete byId[k]);
    const meta = Object.fromEntries(d.lines.map(l => [l.id, l]));
    const feats = d.geojson.features.filter(f => meta[f.properties.id] && on.has(family(meta[f.properties.id])));
    const order = { tram: 3, busway: 2 };
    feats.sort((a, b) => (order[a.properties.mode] || 0) - (order[b.properties.mode] || 0));
    for (const f of feats) {
      const l = meta[f.properties.id];
      const lay = L.geoJSON(f, { style: { color: f.properties.colour, weight: TC.weight(l.mode), opacity: .85,
        dashArray: f.properties.approx ? "6 6" : null } });
      lay.bindPopup(popup(l, d));
      lay.on("mouseover", () => hl(l.id, true)).on("mouseout", () => hl(l.id, false));
      lay.addTo(linesLayer);
      (byId[l.id] = byId[l.id] || []).push(lay);
    }
    for (const s of d.stops) {
      L.circleMarker([s.c[1], s.c[0]], { radius: 3, weight: 1, color: "#333", fillColor: "#fff", fillOpacity: 1 })
        .bindTooltip(`${s.n} — ${s.l.join(", ")}`).addTo(stopsLayer);
    }
    const shown = d.lines.filter(l => on.has(family(l)));
    const nogeo = shown.filter(l => !l.geo).length;
    info.innerHTML = `État au <b>${TC.frDate(d.date)}</b> · ${shown.length} lignes` +
      (d.snapshot ? ` · tracés : ${d.snapshot_kind === "gtfs" ? "GTFS Naolib" : "OpenStreetMap"} du ${TC.frDate(d.snapshot)}` :
        " · pas d'instantané de tracés pour cette année") +
      (nogeo ? ` · ${nogeo} sans tracé connu` : "") +
      ` · <a href="sources.html">méthode</a>` +
      (feats.some(f => f.properties.approx) ? "<br>Pointillés : tracé approximatif (reconstitué ou autre année)." : "");
    document.getElementById("count").textContent = `(${shown.length})`;
    list.replaceChildren(...shown.map(l => {
      const li = document.createElement("li");
      li.dataset.id = l.id;
      li.append(TC.badge(l.ref, l.colour, l.text));
      const t = document.createElement("span"); t.className = "t" + (l.termini_current ? " cur" : "");
      t.textContent = l.termini.join(" ↔ ") + (l.termini_current ? " (terminus actuels)" : "");
      if (l.termini_current) t.title = "Itinéraire de l'époque non documenté : terminus actuels de la ligne";
      li.append(t);
      if (!l.geo) { const n = document.createElement("span"); n.className = "nogeo"; n.textContent = "sans tracé"; li.append(n); }
      li.onmouseenter = () => hl(l.id, true); li.onmouseleave = () => hl(l.id, false);
      li.onclick = () => location.href = `ligne/${encodeURIComponent(l.id)}.html`;
      return li;
    }));
    evlist.replaceChildren(...(d.events.length ? d.events : [{ text: "Aucun événement documenté." }]).map(e => {
      const li = document.createElement("li");
      if (e.date) { const t = document.createElement("time"); t.textContent = TC.frDate(e.date); li.append(t); }
      if (e.id) { const a = document.createElement("a"); a.href = `ligne/${encodeURIComponent(e.id)}.html`; a.textContent = e.text; li.append(a); }
      else li.append(e.text);
      return li;
    }));
  }

  function popup(l, d) {
    const src = l.geo ? `${l.geo.kind === "rails" ? "reconstitué sur les voies" : l.geo.kind === "gtfs" ? "GTFS" : "OSM"} ${TC.frDate(l.geo.snapshot)}${l.geo.approx ? " (approximatif)" : ""}${l.geo.as_ref ? ` — tracé encore enregistré sous le n° ${l.geo.as_ref}` : ""}` : "";
    const ts = l.termini_source ? `<br><small>Terminus : liste saisonnière archivée (${l.termini_source})</small>` : "";
    return `<b><span class="badge" style="background:${l.colour};color:${l.text}">${l.ref}</span> ${l.termini.join(" ↔ ")}</b><br>` +
      `${l.category} · tracé : ${src || "inconnu"}${ts}<br><a href="ligne/${encodeURIComponent(l.id)}.html">Fiche de la ligne →</a>`;
  }

  function hl(id, on) {
    (byId[id] || []).forEach(lay => lay.setStyle({ weight: on ? 9 : TC.weight(lay.getLayers()[0]?.feature?.properties.mode), opacity: on ? 1 : .85 }));
    if (on) (byId[id] || []).forEach(l => l.bringToFront());
    list.querySelectorAll("li").forEach(li => li.classList.toggle("hl", on && li.dataset.id === id));
  }

  slider.oninput = () => show(+slider.value);
  document.querySelectorAll(".filters input[data-f]").forEach(i => i.onchange = () => show(+slider.value));
  document.getElementById("showstops").onchange = (e) => e.target.checked ? stopsLayer.addTo(map) : stopsLayer.remove();
  let timer = null;
  document.getElementById("play").onclick = (e) => {
    if (timer) { clearInterval(timer); timer = null; e.target.textContent = "▶"; return; }
    e.target.textContent = "⏸";
    if (+slider.value >= +slider.max) slider.value = slider.min;
    timer = setInterval(() => {
      if (+slider.value >= +slider.max) { clearInterval(timer); timer = null; e.target.textContent = "▶"; return; }
      slider.value = +slider.value + 1; show(+slider.value);
    }, 1300);
    show(+slider.value);
  };
  const h = parseInt(location.hash.slice(1));
  if (h >= +slider.min && h <= +slider.max) slider.value = h;
  show(+slider.value);
})();
