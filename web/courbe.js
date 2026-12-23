// Débit des dernières 24 heures d'un élément, et une bande de présence dessous. Un trou dans les relevés reste un trou.
function courbe(h, debit, mot) {
  const L = 320, H = 104, X = 4, BAS = 78, HAUT = 14, FIN = L - 4, NS = "http://www.w3.org/2000/svg", COUL = ["#3d9be0", "#e0763a"];
  const el = (n, a, parent) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); parent?.append(e); return e; };
  const boite = document.createElement("div"), leg = document.createElement("p"), svg = el("svg", { viewBox: `0 0 ${L} ${H}`, role: "img" });
  boite.className = "courbe"; leg.className = "lecture"; boite.append(leg, svg);
  const fin = h.heure, x = (t) => X + ((t - fin + 86400) / 86400) * (FIN - X);
  const taux = h.points.map(([t, dt, la, d, u]) => ({ t, dt, la, v: la ? [d, u].map((o) => (o == null ? null : o / dt)) : [null, null] }));
  const max = Math.max(1, ...taux.flatMap((p) => p.v.map((v) => v || 0))), y = (v) => BAS - (v / max) * (BAS - HAUT);
  const heure = (t) => new Date(t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  for (const v of [max, max / 2]) el("line", { x1: X, x2: FIN, y1: y(v), y2: y(v), class: "grille" }, svg);
  el("line", { x1: X, x2: FIN, y1: BAS, y2: BAS, class: "axe" }, svg);
  const m = new Date(fin * 1000); m.setMinutes(0, 0, 0); m.setHours(Math.floor(m.getHours() / 6) * 6);
  for (let t = m / 1000; t > fin - 86400; t -= 21600) if (x(t) > 14 && x(t) < L - 14) { const e = el("text", { x: x(t), y: H - 2, "text-anchor": "middle" }, svg); e.textContent = new Date(t * 1000).getHours() + " h"; }
  // Présence : plein = présent, vide encadré = absent, rien = pas de relevé
  taux.forEach((p) => el("rect", { x: x(Math.max(p.t - p.dt, fin - 86400)), y: BAS + 5, height: 6, width: Math.max(0.6, x(p.t) - x(Math.max(p.t - p.dt, fin - 86400)) + 0.15), class: p.la ? "la" : "pasla" }, svg));
  [0, 1].forEach((k) => {
    let d = "", avant = null;
    for (const p of taux) { const v = p.v[k]; if (v == null) { avant = null; continue; } const suite = avant && p.t - avant.t < 1.5 * p.dt;
      d += `${suite ? "L" : `M${x(p.t - p.dt).toFixed(1)} ${y(v).toFixed(1)}L`}${x(p.t).toFixed(1)} ${y(v).toFixed(1)}`; avant = p; }
    el("path", { d, class: "trait", stroke: COUL[k] }, svg);
  });
  if (taux.some((p) => p.v[0] != null)) { const e = el("text", { x: X, y: HAUT - 4 }, svg); e.textContent = debit(max); }
  const curseur = el("line", { y1: HAUT, y2: BAS + 11, class: "curseur", visibility: "hidden" }, svg);
  const lire = (p) => {
    const cle = (c, t) => { const s = document.createElement("span"); s.style.setProperty("--c", c); s.textContent = t; return s; };
    if (!p) leg.replaceChildren(...[cle(COUL[0], "Descente"), cle(COUL[1], "Montée"), cle("#6f86ad", mot)]);
    else leg.replaceChildren(heure(p.t) + " ", ...(p.trou ? ["pas de relevé"] : !p.la ? [mot === "Présent" ? "absent" : "hors ligne"] : p.v[0] == null && p.v[1] == null ? ["débit non mesuré"] : [cle(COUL[0], debit(p.v[0])), cle(COUL[1], debit(p.v[1]))]));
    curseur.setAttribute("visibility", p ? "visible" : "hidden"); if (p) { curseur.setAttribute("x1", x(p.t)); curseur.setAttribute("x2", x(p.t)); }
  };
  svg.addEventListener("pointermove", (e) => {
    const r = svg.getBoundingClientRect(), t = fin - 86400 + (((e.clientX - r.left) / r.width) * L - X) / (FIN - X) * 86400;
    const p = taux.reduce((a, b) => (Math.abs(b.t - b.dt / 2 - t) < Math.abs(a.t - a.dt / 2 - t) ? b : a)); lire(Math.abs(p.t - p.dt / 2 - t) > p.dt ? { t, trou: 1 } : p);
  });
  for (const e of ["pointerleave", "pointercancel"]) svg.addEventListener(e, () => lire(null));
  const pic = (k) => debit(taux.some((p) => p.v[k] != null) ? Math.max(...taux.map((p) => p.v[k] || 0)) : null);
  svg.setAttribute("aria-label", `Débit des dernières 24 heures. Le plus fort : ${pic(0)} en descente, ${pic(1)} en montée.`);
  lire(null); return boite;
}

// Une seule grandeur sur 24 heures (processeur ou mémoire). plafond : 100 pour un pourcentage du NAS, sinon le plus haut relevé.
function courbeCharge(h, k, titre, texte, couleur, plafond) {
  const L = 320, H = 66, X = 4, HAUT = 6, BAS = 50, FIN = L - 4, NS = "http://www.w3.org/2000/svg", fin = h.heure;
  const el = (n, a) => { const e = document.createElementNS(NS, n); for (const c in a) e.setAttribute(c, a[c]); svg?.append(e); return e; };
  let svg = null; svg = el("svg", { viewBox: `0 0 ${L} ${H}`, role: "img" });
  const boite = document.createElement("div"), leg = document.createElement("p"); boite.className = "courbe"; leg.className = "lecture"; boite.append(leg, svg);
  const vus = h.points.filter((p) => p[k] != null), haut = Math.max(...vus.map((p) => p[k])), moyenne = vus.reduce((s, p) => s + p[k] * p[1], 0) / vus.reduce((s, p) => s + p[1], 0);
  const max = plafond || haut || 1, x = (t) => X + ((t - fin + 86400) / 86400) * (FIN - X), y = (v) => BAS - (Math.min(v, max) / max) * (BAS - HAUT);
  for (const v of [max, max / 2]) el("line", { x1: X, x2: FIN, y1: y(v), y2: y(v), class: "grille" });
  el("line", { x1: X, x2: FIN, y1: BAS, y2: BAS, class: "axe" });
  const m = new Date(fin * 1000); m.setMinutes(0, 0, 0); m.setHours(Math.floor(m.getHours() / 6) * 6);
  for (let t = m / 1000; t > fin - 86400; t -= 21600) if (x(t) > 14 && x(t) < L - 14) el("text", { x: x(t), y: H - 3, "text-anchor": "middle" }).textContent = new Date(t * 1000).getHours() + " h";
  let d = "", avant = null;
  for (const p of h.points) { if (p[k] == null) { avant = null; continue; } const suite = avant && p[0] - avant[0] < 1.5 * p[1];
    d += `${suite ? "L" : `M${x(p[0] - p[1]).toFixed(1)} ${y(p[k]).toFixed(1)}L`}${x(p[0]).toFixed(1)} ${y(p[k]).toFixed(1)}`; avant = p; }
  el("path", { d, class: "trait", stroke: couleur });
  const curseur = el("line", { y1: HAUT, y2: BAS, class: "curseur", visibility: "hidden" });
  const lire = (p) => {
    const s = document.createElement("span"); s.style.setProperty("--c", couleur); s.textContent = titre;
    leg.replaceChildren(s, p ? `${new Date(p[0] * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })} : ${p[k] == null ? "pas de relevé" : texte(p[k])}` : `24 h : moyenne ${texte(moyenne)}, pic ${texte(haut)}`);
    curseur.setAttribute("visibility", p ? "visible" : "hidden"); if (p) { curseur.setAttribute("x1", x(p[0])); curseur.setAttribute("x2", x(p[0])); }
  };
  svg.addEventListener("pointermove", (e) => {
    const r = svg.getBoundingClientRect(), t = fin - 86400 + (((e.clientX - r.left) / r.width) * L - X) / (FIN - X) * 86400;
    const p = h.points.reduce((a, b) => (Math.abs(b[0] - t) < Math.abs(a[0] - t) ? b : a)); lire(Math.abs(p[0] - t) > 1.5 * p[1] ? [t, 300, null, null] : p);
  });
  for (const e of ["pointerleave", "pointercancel"]) svg.addEventListener(e, () => lire(null));
  svg.setAttribute("aria-label", `${titre}, dernières 24 heures : moyenne ${texte(moyenne)}, plus haut ${texte(haut)}.`);
  lire(null); return boite;
}
