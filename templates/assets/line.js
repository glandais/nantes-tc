// Fiche d'une ligne : tracé et arrêts par année.
(async function () {
  const d = await TC.json(`../data/ligne/${encodeURIComponent(window.LINE_ID)}.json`);
  const map = L.map("linemap", { preferCanvas: true }).setView([47.218, -1.553], 12);
  TC.basemap(map);
  const layer = L.layerGroup().addTo(map);
  const sel = document.getElementById("yearsel");
  const years = Object.keys(d.years).filter(y => d.years[y].geo).sort();
  const allYears = Object.keys(d.years).sort();
  if (!years.length) {
    document.querySelector(".year-pick").textContent = allYears.length ?
      "Aucun tracé connu pour cette ligne (années de service sans données géographiques)." :
      "Aucun tracé connu pour cette ligne (antérieure à " + 1985 + " ou hors des données).";
    document.getElementById("stops").textContent = "Liste des arrêts non disponible.";
    return;
  }
  for (const y of years) {
    const o = document.createElement("option");
    const p = d.periods[d.years[y].period];
    o.value = y; o.textContent = `${y} — ligne ${p.ref}`;
    sel.append(o);
  }
  sel.value = years[years.length - 1];
  const h = location.hash.slice(1); if (years.includes(h)) sel.value = h;

  function show(y) {
    const info = d.years[y], p = d.periods[info.period];
    layer.clearLayers();
    const coords = d.geoms[info.g];
    const g = L.geoJSON({ type: "MultiLineString", coordinates: coords }, {
      style: { color: p.colour, weight: TC.weight(d.mode) + 1, dashArray: info.geo.approx ? "6 6" : null } }).addTo(layer);
    for (const s of info.stops || []) {
      L.circleMarker([s.coord[1], s.coord[0]], { radius: 4, weight: 2, color: p.colour, fillColor: "#fff", fillOpacity: 1 })
        .bindTooltip(s.name || "?").addTo(layer);
    }
    map.fitBounds(g.getBounds(), { padding: [20, 20] });
    const kind = info.geo.kind === "rails" ? "reconstitué sur les voies de tram actuelles (OSM)" :
      info.geo.kind === "gtfs" ? "GTFS Naolib" : "OpenStreetMap";
    document.getElementById("geoinfo").innerHTML = `Source : ${kind}, ${TC.frDate(info.geo.snapshot)}` +
      (info.geo.approx ? " — <b>approximatif</b>" + (info.geo.as_ref ? ` (tracé encore enregistré sous le n° ${info.geo.as_ref})` : info.geo.kind !== "rails" ? ` (instantané d'une autre année)` : "") : "");
    const box = document.getElementById("stops");
    box.replaceChildren();
    const variants = info.variants && info.variants.length ? info.variants :
      [{ from: "", to: "", stops: (info.stops || []).map(s => s.name) }];
    for (const v of variants) {
      const h4 = document.createElement("h4");
      h4.textContent = v.from ? `${v.from} → ${v.to} (${v.stops.length} arrêts)` : `Stations (${v.stops.length})`;
      const ol = document.createElement("ol");
      for (const s of v.stops) { const li = document.createElement("li"); li.textContent = s; ol.append(li); }
      const div = document.createElement("div"); div.append(h4, ol); box.append(div);
    }
    history.replaceState(null, "", `#${y}`);
  }
  sel.onchange = () => show(sel.value);
  show(sel.value);
})();
