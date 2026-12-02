// Fonctions partagées : fond de carte et utilitaires.
window.TC = {
  basemap(map) {
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, className: "basemap",
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">contributeurs OpenStreetMap</a>'
    }).addTo(map);
  },
  badge(ref, bg, fg) {
    const s = document.createElement("span");
    s.className = "badge"; s.style.background = bg; s.style.color = fg || "#fff"; s.textContent = ref;
    return s;
  },
  frDate(d) {
    if (!d) return "?";
    const m = ["janv.","févr.","mars","avr.","mai","juin","juil.","août","sept.","oct.","nov.","déc."];
    const p = d.split("-");
    if (p.length === 1) return p[0];
    if (p.length === 2) return `${m[+p[1]-1]} ${p[0]}`;
    return `${+p[2]} ${m[+p[1]-1]} ${p[0]}`;
  },
  weight(mode) { return mode === "tram" ? 6 : mode === "busway" ? 5 : 3; },
  async json(url) { const r = await fetch(url); if (!r.ok) throw new Error(url); return r.json(); },
};
