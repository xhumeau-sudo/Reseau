"use strict";
{
  const $ = (id) => document.getElementById(id);
  const C = { down: "#4db5ff", up: "#ff8d4d", disque: "#ffd24d", service: "#3ddc97", invite: "#b18cff", wifi: "#45c8e8", cable: "#8fb4ff", panne: "#ff5d6c", neuf: "#ff7ac0", doux: "#9fb0c9" };
  const calme = matchMedia("(prefers-reduced-motion: reduce)");
  const enExemple = window.EXEMPLE || /[?&]exemple\b/.test(location.search);

  // ---------- textes ----------
  const nb = (x) => x.toLocaleString("fr-FR", { maximumFractionDigits: x < 10 ? 1 : 0 });
  const debit = (o) => { if (o == null) return "–"; const b = o * 8; if (b > 0 && b < 1e3) return "< 1 kb/s"; return b >= 1e9 ? nb(b / 1e9) + " Gb/s" : b >= 1e6 ? nb(b / 1e6) + " Mb/s" : nb(Math.round(b / 1e3)) + " kb/s"; };
  const volume = (o) => (o == null ? "–" : o >= 1e9 ? nb(o / 1e9) + " Go" : o >= 1e6 ? nb(o / 1e6) + " Mo" : nb(Math.round(o / 1e3)) + " ko");
  const pct = (v) => (v == null ? "–" : v > 0 && v < 0.1 ? "< 0,1 %" : nb(v) + " %");
  const memoire = (o) => (o == null ? "–" : o >= 1000 * 2 ** 20 ? (o / 2 ** 30).toLocaleString("fr-FR", { maximumFractionDigits: 1 }) + " Go" : nb(Math.round(o / 2 ** 20)) + " Mo");      // comme DSM : 1 Go = 1024 Mo
  const duree = (s) => { const m = Math.round(s / 60), h = Math.floor(m / 60), j = Math.floor(h / 24); return j > 1 ? `${j} jours` : h ? `${h} h ${String(m % 60).padStart(2, "0")}` : `${m} min`; };
  const jourHeure = (d) => new Date(d).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
  const octets = (o) => (o == null ? "–" : o >= 1e6 ? nb(o / 1e6) + " Mo/s" : nb(Math.round(o / 1e3)) + " ko/s");
  const sens = (n) => `↓ ${debit(n.down)}  ↑ ${debit(n.up)}`;
  const court = (t, n) => (t.length > n ? t.slice(0, n - 1).trimEnd() + "…" : t);
  const appareils = (n) => `${n} appareil${n > 1 ? "s" : ""}`;
  const heure = (t) => new Date(t * 1000).toLocaleTimeString("fr-FR");

  const chemins = {};
  const trace = (k) => (chemins[k] ||= new Path2D(ICONES[k] || ICONES.appareil));

  // ---------- état ----------
  let attente = 0, etat = null, noeuds = [], liens = [], sol = null, choisi = null, filtre = "tout", plan = "", grande = false;
  let prise = null;                                                  // élément tenu
  let larg = 0, haut = 0, dpr = 1, ky = 0.57, cam = { s: 20, x: 0, y: 0 }, ajuste = true;
  const cv = { fond: $("fond"), flux: $("flux"), objets: $("objets"), repere: $("repere") };
  const cx = Object.fromEntries(Object.entries(cv).map(([k, c]) => [k, c.getContext("2d")]));

  // ---------- plan : cases (i, j) ; k = i - j va de gauche à droite, s = i + j de haut en bas ----------
  // Plan serré si tout tient à l'écran en restant lisible ; sinon grand plan, qu'on fait défiler au doigt
  const SERRE = 1.8, AERE = 2.5, LISIBLE = 32;
  let PAS = SERRE;
  // Range une liste, rangée par rangée, entre les colonnes que `bornes(s)` autorise
  function remplir(liste, s, bornes) {
    const places = []; let reste = liste.length;
    for (; reste > 0; s++) {
      const [k0, k1] = bornes(s), ks = [], c = (k0 + k1) / 2;
      for (let k = k0; k <= k1; k++) if ((k + s) % 2 === 0) ks.push(k);
      const pris = ks.sort((a, b) => Math.abs(a - c) - Math.abs(b - c)).slice(0, reste).sort((a, b) => a - b);
      for (const k of pris) places.push([s, k]);
      reste -= pris.length;
    }
    return { places, fin: s - 1 };
  }

  function construire(entier) {
    const v = new Map(liens.map((l) => [l.a.id, l.v]));              // les points en route continuent
    if (!ajuste && !entier && noeuds.length) poserTout(); else dimensionner();      // vue réglée à la main : l'échelle ne change pas
    for (const l of liens) l.v = v.get(l.a.id);
  }
  function dimensionner() {
    PAS = SERRE; ky = 0.57; poserTout(); grande = echelle() < LISIBLE - 2;
    if (!grande) return;
    PAS = AERE; poserTout();
    const v = noeuds.map((n) => n.x + n.y);                           // les rangées s'écartent pour remplir la hauteur
    ky = Math.min(0.8, Math.max(0.5, ((haut - MARGE - MARGE_BAS) / LISIBLE - 2.8) / (Math.max(...v) - Math.min(...v))));
  }
  function poserTout() {
    const e = etat, kM = 9;
    const vus = e.appareils.filter((a) => a.actif || filtre === "absents"), parId = new Map(vus.map((a) => [a.id, a])), faits = new Map();
    noeuds = []; liens = [];
    const N = (o, s, k) => { const n = { t: 0.5, h: 7, ...o, cx: (s + k) / 2, cy: (s - k) / 2 }; noeuds.push(n); faits.set(n.id, n); return n; };
    const L = (de, a, o) => liens.push({ de, a, ...o });
    const enfants = (id) => vus.filter((a) => a.parent === id);

    const web = N({ id: "internet", nom: "Internet", genre: "globe", couleur: C.down, infra: 1 }, 0, 0);
    const box = N({ id: "livebox", nom: e.internet.modele, icone: "livebox", couleur: C.up, t: 0.7, h: 10, infra: 1 }, 4, 0);
    L(web, box, { genre: "net", donnees: () => etat.internet });

    // À droite, le NAS (derrière son switch s'il en a un), ses disques et ses services ; à gauche, tout le reste
    const poser = (a, s, k, o = {}) => {
      const n = N({ id: a.id, nom: a.nom, icone: ICONES[a.icone] ? a.icone : "appareil", appareil: a, zone: a.lien === "wifi" || a.lien === "invite" ? a.lien : "",
        couleur: a.lien === "invite" ? C.invite : a.lien === "wifi" ? C.wifi : a.lien === "radio" ? C.service : C.cable, ...o }, s, k);
      return n;
    };
    const relier = (n, de) => L(de, n, { genre: n.zone ? "ondes" : "net", suppose: n.appareil.suppose, donnees: () => n.appareil });
    let finDroite = 5, bas = 5;
    if (e.nas) {
      const porte = parId.get(e.nas.parent);
      if (porte) relier(poser(porte, 6, 0, { infra: 1 }), box);
      const nas = N({ id: "nas", nom: e.nas.nom, icone: "nas", couleur: C.service, t: 0.85, h: 20, infra: 1, nas: e.nas }, 7, 2);
      L(porte ? faits.get(porte.id) : box, nas, { genre: "net", suppose: e.nas.suppose, donnees: () => etat.nas });
      const dq = remplir(e.nas.disques, 5, () => [4, 7]);
      e.nas.disques.forEach((d, i) => { const n = N({ id: "d:" + d.id, nom: d.nom, icone: "disque", couleur: C.disque, disque: d }, ...dq.places[i]); L(nas, n, { genre: "disque", donnees: () => ({ down: n.disque.ecriture, up: n.disque.lecture }) }); });
      const sv = remplir(e.nas.services, 9, () => [2, kM]);
      e.nas.services.forEach((d, i) => { const n = N({ id: "s:" + d.nom, nom: d.nom, icone: ICONES[d.icone] ? d.icone : "serveur", couleur: C.service, service: d }, ...sv.places[i]); L(nas, n, { genre: "service", donnees: () => (n.service.down == null && n.service.up == null ? null : n.service) }); });
      finDroite = Math.max(8, dq.fin, sv.fin); bas = porte ? 6 : 5;
    }
    // Sous la partie droite, la place est libre : les rangées prennent toute la largeur
    const bornes = (s) => (s > finDroite + 1 ? [-kM, kM] : [-kM, -1]);
    const milieu = (s) => { const [a, b] = bornes(s), c = Math.round((a + b) / 2); return (c + s) % 2 ? c - 1 : c; };
    const groupe = (de, liste) => {                                 // une passerelle ou un répéteur : posé seul, avec les siens en dessous, plus tard
      const r = remplir(liste, bas + 1, bornes);
      liste.forEach((a, i) => relier(poser(a, ...r.places[i]), de));
      bas = Math.max(bas, r.fin);
    };
    const reste = () => vus.filter((a) => !faits.has(a.id) && !(e.nas && a.id === e.nas.id));
    const aFamille = (a) => a.id !== e.nas?.parent && enfants(a.id).length > 1;
    const simple = (a) => !aFamille(a), ondes = (a) => a.lien !== "cable";
    const direct = (a) => a.parent === "livebox" || !parId.has(a.parent);
    const fils = reste().filter((a) => simple(a) && !ondes(a) && (direct(a) || a.parent === e.nas?.parent));
    if (fils.length) {
      bas = 4; const r = remplir(fils, 5, (s) => [bornes(s)[0], -2]);
      fils.forEach((a, i) => relier(poser(a, ...r.places[i]), faits.get(a.parent) || box)); bas = Math.max(6, r.fin);
    }
    const air = reste().filter((a) => direct(a) && simple(a));
    if (air.length) {
      const s = bas + 2, ap = N({ id: "wifi", nom: "Wi-Fi", icone: "wifi", couleur: C.wifi, genre: "ondes", infra: 1, nombre: air.filter((a) => a.actif).length }, s, milieu(s));
      L(box, ap, { genre: "net", donnees: () => etat.wifi }); bas = s;
      groupe(ap, air);
    }
    for (let suite = reste(); suite.length; suite = reste()) {      // répéteurs, passerelles… puis ce qui est derrière eux
      const chef = suite.find((a) => aFamille(a) && (direct(a) || faits.has(a.parent)));
      if (!chef) { groupe(box, suite.filter((a) => !faits.has(a.id) && !faits.has(a.parent)).concat(suite.filter((a) => faits.has(a.parent)))); break; }
      const s = bas + 2, n = poser(chef, s, milieu(s), { infra: 1, t: 0.62, zone: "" });
      relier(n, faits.get(chef.parent) || faits.get("wifi") || box); bas = s;
      const siens = reste().filter((a) => a.parent === chef.id && simple(a));
      n.nombre = siens.filter((a) => a.actif).length; groupe(n, siens);
    }
    // Un appareil seul derrière un autre (les volets derrière leur passerelle) garde son vrai parent
    for (const l of liens) if (l.a.appareil && faits.has(l.a.appareil.parent) && l.de.id !== l.a.appareil.parent && l.a.appareil.parent !== "livebox") l.de = faits.get(l.a.appareil.parent);
    disposer(); filtrer();
    const xs = noeuds.map((n) => n.x), ys = noeuds.map((n) => n.y), m = 1.5;
    sol = [Math.min(...xs) - m, Math.min(...ys) - m, Math.max(...xs) + m, Math.max(...ys) + m];
    noeuds.sort((a, b) => a.x + a.y - b.x - b.y);
  }

  // Les places choisies à la main passent avant ; ce qui se trouvait là va dans la case libre la plus proche
  const gene = (l, x, y) => l.some((n) => Math.abs(n.cx - x) < 1 && Math.abs(n.cy - y) < 1);
  function libre(l, x, y) {
    if (!gene(l, x, y)) return [x, y];
    const X = Math.round(x), Y = Math.round(y), c = [];
    for (let i = -9; i <= 9; i++) for (let j = -9; j <= 9; j++) c.push([X + i, Y + j]);
    return c.sort((a, b) => Math.hypot(a[0] - x, a[1] - y) - Math.hypot(b[0] - x, b[1] - y)).find((p) => !gene(l, ...p)) || [X, Y];
  }
  function disposer() {
    const mis = [], places = etat.places || {}, choisie = (n) => Object.hasOwn(places, n.id);
    for (const n of [...noeuds.filter(choisie), ...noeuds.filter((n) => !choisie(n))]) { [n.cx, n.cy] = libre(mis, ...(choisie(n) ? places[n.id] : [n.cx, n.cy])); mis.push(n); }
    for (const n of noeuds) { n.x = n.cx * PAS; n.y = n.cy * PAS; }
    for (const l of liens) l.pts = route(l.de, l.a);
  }
  // Le filtre cache sans rien déplacer ; ce qui relie à la box reste visible
  function filtrer() {
    const genre = { wifi: (n) => n.id === "wifi" || n.appareil && ["wifi", "invite"].includes(n.appareil.lien), cable: (n) => n.id === "nas" || n.appareil?.lien === "cable", nas: (n) => n.nas || n.disque || n.service }[filtre];
    if (!genre) return;
    const garde = new Set(["internet", "livebox"]), vers = new Map(liens.map((l) => [l.a.id, l.de]));
    for (let n of noeuds.filter(genre)) while (n && !garde.has(n.id)) { garde.add(n.id); n = vers.get(n.id); }
    noeuds = noeuds.filter((n) => garde.has(n.id)); liens = liens.filter((l) => garde.has(l.a.id));
  }
  // Le tracé le plus direct : tout droit si rien n'est sur le chemin, sinon un seul angle, et entre les rangées en dernier recours
  function route(a, b) {
    const h = PAS / 2, xa = a.x + h * (b.x < a.x ? -1 : 1), A = [a.x, a.y], B = [b.x, b.y];
    const essais = [[A, B], [A, [a.x, b.y], B], [A, [b.x, a.y], B], [A, [xa, a.y], [xa, a.y + h], [b.x - h, a.y + h], [b.x - h, b.y], B]];
    const cout = (p) => {
      let c = (p.length - 2) * 0.6;
      for (let i = 1; i < p.length; i++) {
        const [x, y] = p[i - 1], u = p[i][0] - x, v = p[i][1] - y, l = u * u + v * v; if (!l) continue; c += Math.sqrt(l);
        for (const n of noeuds) if (n !== a && n !== b) { const k = Math.max(0, Math.min(1, ((n.x - x) * u + (n.y - y) * v) / l)); if (Math.hypot(x + k * u - n.x, y + k * v - n.y) < n.t + 0.12) c += 3; }
      }
      return c;
    };
    return essais.map((p) => [cout(p), p]).sort((p, q) => p[0] - q[0])[0][1].filter((q, i, p) => !i || q[0] !== p[i - 1][0] || q[1] !== p[i - 1][1]);
  }
  // ---------- projection et cadrage ----------
  const P = (x, y, z = 0) => [cam.x + (x - y) * cam.s, cam.y + (x + y) * ky * cam.s - (z * cam.s) / 24];
  const MARGE_BAS = 62;                                             // en bas du grand plan : le repère
  const MARGE = 40;                                                 // en haut : l'étiquette d'Internet
  function etendue() {
    if (prise) return prise.etendue;                                  // la carte ne bouge pas toute seule sous le doigt
    const a = noeuds.map((n) => n.x - n.y), b = noeuds.map((n) => (n.x + n.y) * ky);
    return [Math.min(...a) - 1.6, Math.min(...b) - 1.3, Math.max(...a) + 1.6, Math.max(...b) + 1.5];
  }
  const echelle = () => { const [a0, b0, a1, b1] = etendue(); return Math.min(larg / (a1 - a0), (haut - MARGE) / (b1 - b0), 46); };      // tout voir
  function cadrer() {
    clearTimeout(attente); vitesse = trajet = null;
    const s = grande ? LISIBLE : echelle(), box = noeuds.find((n) => n.id === "livebox"), [, b0] = etendue();
    cam = { s, x: larg / 2 - (box.x - box.y) * s, y: MARGE - b0 * s, base: echelle() };
    borner(); ajuste = true;
  }
  // La carte ne sort jamais de l'écran : centrée si elle y tient, sinon arrêtée à ses bords
  function couvert() {                                              // ce que la fiche cache de la carte : à droite, en bas
    if ($("detail").hidden || fichePosee) return [0, 0];
    const f = $("detail").getBoundingClientRect(), z = $("scene").getBoundingClientRect();
    return f.left > z.left + 40 ? [Math.max(0, z.right - f.left), 0] : [0, Math.max(0, z.bottom - f.top)];
  }
  function borner() {
    const [a0, b0, a1, b1] = etendue(), s = cam.s, [cd, cb] = couvert(), h = haut - cb;
    const tenir = (v, d, f, d0, f0) => ((f - d) * s <= f0 - d0 ? (d0 + f0) / 2 - ((d + f) / 2) * s : Math.min(d0 - d * s, Math.max(f0 - f * s, v)));
    cam.x = tenir(cam.x, a0, a1, 0, larg - cd); cam.y = tenir(cam.y, b0, b1, MARGE, grande ? h - MARGE_BAS : h);
  }
  // Après un geste, la carte glisse encore un peu ; vers un appareil choisi dans la liste, elle s'y rend
  let vitesse = null, trajet = null;
  function avancer(dt) {
    if (prise?.bouge) {                                               // au bord de l'écran, la carte défile sous l'élément tenu
      const [X, Y] = prise.ecran, b = 44, v = (p, max) => (p < b ? b - p : p > max - b ? max - b - p : 0) * 9 * dt, dx = v(X, larg), dy = v(Y, haut);
      if (dx || dy) { cam.x += dx; cam.y += dy; borner(); tenir(); }
      return;
    }
    if (trajet) {
      const t = trajet, k = calme.matches ? 1 : 1 - Math.exp(-dt * 9); cam.x += (t.x - cam.x) * k; cam.y += (t.y - cam.y) * k;
      if (Math.hypot(t.x - cam.x, t.y - cam.y) < 0.5) trajet = null; repeindre();
    } else if (vitesse) {
      const { x, y } = cam; cam.x += vitesse.x * dt; cam.y += vitesse.y * dt; borner();
      const f = Math.exp(-dt * 3.2); vitesse.x *= f; vitesse.y *= f;
      if (Math.hypot(vitesse.x, vitesse.y) < 12 || (cam.x === x && cam.y === y)) vitesse = null; repeindre();
    }
  }
  function aller(id) {
    const n = noeuds.find((x) => x.id === id); if (!n) return;
    const d = { x: cam.x, y: cam.y }; const [cd, cb] = couvert(); cam.x = (larg - cd) / 2 - (n.x - n.y) * cam.s; cam.y = (haut - cb + MARGE) / 2 - (n.x + n.y) * ky * cam.s; borner();
    trajet = { x: cam.x, y: cam.y }; vitesse = null; ajuste = false; cam.x = d.x; cam.y = d.y;
  }

  // ---------- repère : la carte entière en petit, et la partie visible ; le toucher y mène ----------
  const RL = 124;
  function peindreRepere() {
    const [a0, b0, a1, b1] = etendue(), c = cx.repere, k = RL / (a1 - a0), h = Math.round((b1 - b0) * k), utile = (a1 - a0) * cam.s > larg + 2 || (b1 - b0) * cam.s > haut - MARGE + 2;
    cv.repere.hidden = !utile; if (!utile) return;
    if (cv.repere.height !== h * dpr) { cv.repere.width = RL * dpr; cv.repere.height = h * dpr; cv.repere.style.height = h + "px"; }
    c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, RL, h);
    for (const n of noeuds) {
      const r = n.infra ? 3 : 2; c.globalAlpha = n.appareil && !n.appareil.actif ? 0.4 : 1; c.fillStyle = n.id === choisi ? "#fff" : n.couleur;
      c.beginPath(); c.arc((n.x - n.y - a0) * k, ((n.x + n.y) * ky - b0) * k, n.id === choisi ? 4 : r, 0, 7); c.fill();
    }
    const x = Math.max(1, (-cam.x / cam.s - a0) * k), y = Math.max(1, (-cam.y / cam.s - b0) * k), x1 = Math.min(RL - 1, ((larg - cam.x) / cam.s - a0) * k), y1 = Math.min(h - 1, ((haut - cam.y) / cam.s - b0) * k);
    c.globalAlpha = 1; c.fillStyle = "#ffffff1f"; c.strokeStyle = "#e8edf5"; c.lineWidth = 1.5; c.beginPath(); c.roundRect(x, y, x1 - x, y1 - y, 3); c.fill(); c.stroke();
  }

  // ---------- dessin ----------
  const poly = (c, pts) => { c.beginPath(); pts.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y))); };
  function peindreFond() {
    const c = cx.fond; c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, larg, haut);
    const [x0, y0, x1, y1] = sol, coins = [P(x0, y0), P(x1, y0), P(x1, y1), P(x0, y1)];
    const g = c.createLinearGradient(0, coins[0][1], 0, coins[2][1]); g.addColorStop(0, "#1b2a45"); g.addColorStop(1, "#131f35");
    poly(c, [coins[3], coins[2], coins[1], ...[P(x1, y0, -14), P(x1, y1, -14), P(x0, y1, -14)]]); c.closePath(); c.fillStyle = "#0c1526"; c.fill();
    poly(c, coins); c.closePath(); c.fillStyle = g; c.fill(); c.strokeStyle = "#38507a"; c.lineWidth = 1; c.stroke();
    c.beginPath(); c.strokeStyle = "#ffffff0c";
    for (let x = Math.ceil(x0); x < x1; x++) { c.moveTo(...P(x, y0)); c.lineTo(...P(x, y1)); }
    for (let y = Math.ceil(y0); y < y1; y++) { c.moveTo(...P(x0, y)); c.lineTo(...P(x1, y)); }
    c.stroke();
    for (const n of noeuds) if (n.zone) {
      const d = PAS / 2; poly(c, [P(n.x - d, n.y - d), P(n.x + d, n.y - d), P(n.x + d, n.y + d), P(n.x - d, n.y + d)]);
      c.fillStyle = (n.zone === "invite" ? C.invite : C.wifi) + "17"; c.fill();
    }
    c.lineJoin = "round"; $("sature").hidden = true;
    for (const l of liens) {
      const mort = (l.a.appareil && !l.a.appareil.actif) || (l.a.service && l.a.service.ok === false);
      const col = l.genre === "disque" ? C.disque : l.genre === "service" ? C.service : chaleur(l), f = l.genre === "net" || l.genre === "ondes" ? force(charge(l)) : 0;
      l.ecran = l.pts.map(([x, y]) => P(x, y)); l.cumul = [0];
      for (let i = 1; i < l.ecran.length; i++) l.cumul.push(l.cumul[i - 1] + Math.hypot(l.ecran[i][0] - l.ecran[i - 1][0], l.ecran[i][1] - l.ecran[i - 1][1]));
      if (choisi === cleLien(l)) { poly(c, l.ecran); c.setLineDash([]); c.lineCap = "round"; c.strokeStyle = "#ffffff38"; c.lineWidth = 11; c.stroke(); }
      poly(c, l.ecran); c.setLineDash(l.suppose ? [7, 6] : l.genre === "ondes" || l.genre === "service" ? [2, 5] : []);
      c.lineCap = "round"; c.strokeStyle = mort ? "#5b6b8550" : col.length > 7 ? col : col + "70"; c.lineWidth = (l.genre === "net" ? 2 : 1.6) + 2.4 * f; c.stroke();
    }
    c.setLineDash([]);
    if (prise?.bouge) {                                               // la case où l'élément va se poser
      const [x, y] = prise.case.map((v) => v * PAS), d = PAS / 2; poly(c, [P(x - d, y - d), P(x + d, y - d), P(x + d, y + d), P(x - d, y + d)]); c.closePath();
      c.fillStyle = "#12a5c544"; c.fill(); c.strokeStyle = "#5fe0ff"; c.lineWidth = 2; c.stroke();
    }
  }
  // ---------- toucher un lien ----------
  const cleLien = (l) => "l:" + l.a.id;
  // Ce qui est choisi : un élément, ou un lien présenté comme un élément
  function element(id) {
    const n = noeuds.find((x) => x.id === id), l = n || !id ? null : liens.find((x) => cleLien(x) === id); if (!l) return n;
    const nom = (x) => (x.appareil?.valeur ? x.appareil.nom : x.nom);
    return { id, nom: `${nom(l.de)} – ${nom(l.a)}`, lien: l, couleur: l.genre === "disque" ? C.disque : l.genre === "service" ? C.service : "#3cebcd" };
  }
  // Les liens sous le doigt, le plus chargé d'abord : ils se partagent souvent le même tracé
  function liensSous(x, y, marge) {
    const ecart = (l) => { let m = Infinity; for (let i = 1; i < (l.ecran?.length || 0); i++) { const [a, b] = l.ecran[i - 1], u = l.ecran[i][0] - a, v = l.ecran[i][1] - b, k = Math.max(0, Math.min(1, ((x - a) * u + (y - b) * v) / (u * u + v * v || 1))); m = Math.min(m, Math.hypot(a + k * u - x, b + k * v - y)); } return m; };
    const l = liens.map((x) => [ecart(x), x]).filter(([d]) => d <= marge), pres = Math.min(...l.map(([d]) => d));
    return l.filter(([d]) => d <= pres + 3).map(([, x]) => x).sort((a, b) => (charge(b) || 0) - (charge(a) || 0));
  }
  // Couleur d'un lien : du gris au turquoise selon le débit ; rouge à partir de 80 % de ce qu'il peut porter, quand on le sait
  const charge = (l) => { const d = l.donnees() || {}; return d.down == null && d.up == null ? null : Math.max(d.down || 0, d.up || 0); };
  function chaleur(l) {
    const o = charge(l), cap = l.donnees()?.capacite; if (cap && o * 8 >= cap * 8e5) { $("sature").hidden = false; return C.panne + "ee"; }
    const f = force(o), m = (a, b) => Math.round(a + (b - a) * f); return `rgba(${m(96, 60)},${m(116, 235)},${m(156, 205)},${(0.5 + 0.45 * f).toFixed(2)})`;
  }

  function bloc(c, n, mort) {
    const { x, y, t } = n, h = n.h, col = mort ? "#56657e" : n.couleur;
    const face = (pts, f) => { poly(c, pts); c.closePath(); c.fillStyle = f; c.fill(); };
    face([P(x - t, y + t), P(x + t, y + t), P(x + t, y + t, h), P(x - t, y + t, h)], "#22314d");
    face([P(x + t, y - t), P(x + t, y + t), P(x + t, y + t, h), P(x + t, y - t, h)], "#17233a");
    const haut = [P(x - t, y - t, h), P(x + t, y - t, h), P(x + t, y + t, h), P(x - t, y + t, h)];
    const g = c.createLinearGradient(haut[3][0], 0, haut[1][0], 0); g.addColorStop(0, "#4a5f86"); g.addColorStop(1, "#2c3c5b");
    face(haut, g); c.strokeStyle = "#7f98c455"; c.lineWidth = 1; c.stroke();
    c.lineWidth = Math.max(1.5, cam.s / 14); c.strokeStyle = col; c.lineCap = "round";
    poly(c, [P(x - t, y + t, 1), P(x + t, y + t, 1), P(x + t, y - t, 1)]); c.stroke();
    if (h > 14) { c.lineWidth = 1; c.strokeStyle = col + "80"; for (const z of [7, 13]) { poly(c, [P(x - t, y + t, z), P(x + t, y + t, z), P(x + t, y - t, z)]); c.stroke(); } }
  }

  function dessinIcone(c, k, x, y, taille, col) {
    c.save(); c.translate(x - taille / 2, y - taille / 2); c.scale(taille / 24, taille / 24);
    if (Array.isArray(col)) { const g = c.createLinearGradient(2, 2, 22, 22); g.addColorStop(0, col[0]); g.addColorStop(1, col[1]); col = g; }
    c.fillStyle = col; c.fill(trace(k)); c.restore();
  }
  // Une lampe ou une prise n'a sa couleur qu'allumée
  const teinteService = (nom) => TEINTES_SERVICES[[...nom].reduce((h, c) => (h * 31 + c.codePointAt(0)) >>> 0, 7) % TEINTES_SERVICES.length];
  const teinte = (n) => (n.service && n.icone === "serveur" ? teinteService(n.nom) : n.disque ? "#ffe08a" : (n.appareil?.allume !== false && TEINTES[n.icone]) || "#f1f6ff");

  function sousTitre(n) {
    if (n.id === "internet") return etat.internet.enligne === false ? "hors ligne" : sens(etat.internet);
    if (n.id === "nas") return sens(n.nas);
    return n.nombre != null ? appareils(n.nombre) : "";
  }

  function peindreObjets() {
    const c = cx.objets; c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, larg, haut);
    const boites = [], dessins = [], hors = (r, l) => l.every((b) => r[0] >= b[2] || r[2] <= b[0] || r[1] >= b[3] || r[3] <= b[1]), libre = (r) => hors(r, boites);
    for (const n of noeuds) {
      const mort = n.appareil ? !n.appareil.actif : n.service ? n.service.ok === false : n.id === "internet" && etat.internet.enligne === false;
      const [x, y] = P(n.x, n.y), T = cam.s;
      n.px = x; n.py = y; n.boite = null;
      if (n.id === choisi || n === prise?.n) { c.beginPath(); c.ellipse(x, y, T * (n.t + 0.55), T * (n.t + 0.55) * ky, 0, 0, 7); c.fillStyle = "#4db5ff33"; c.fill(); c.strokeStyle = C.down; c.lineWidth = 2; c.stroke(); }
      if (n.genre === "globe") {
        const cy = y - T * 0.45, g = c.createRadialGradient(x, cy, 0, x, cy, T * 1.5); g.addColorStop(0, (mort ? C.panne : C.down) + "66"); g.addColorStop(1, "#4db5ff00");
        c.fillStyle = g; c.fillRect(x - T * 1.5, cy - T * 1.5, T * 3, T * 3); dessinIcone(c, "internet", x, cy, T * 1.5, mort ? C.panne : "#a9dcff"); n.haut = cy - T * 0.8;
      } else if (n.genre === "ondes") {
        c.setLineDash([3, 5]); c.strokeStyle = C.wifi + "99"; c.lineWidth = 1.3;
        for (const r of [0.75, 1.15]) { c.beginPath(); c.ellipse(x, y, T * r, T * r * ky, 0, 0, 7); c.stroke(); }
        c.setLineDash([]); dessinIcone(c, "wifi", x, y - T * 0.15, T * 0.95, "#b8f1ff"); n.haut = y - T * 0.6;
      } else {
        c.globalAlpha = mort && n.appareil ? 0.5 : 1; bloc(c, n, mort);
        const z = (n.h * T) / 24, ti = T * (n.t > 0.6 ? 1.05 : 0.82), yi = y - z - ti * 0.24;
        dessinIcone(c, n.icone, x, yi + 1.5, ti, "#0a1120"); dessinIcone(c, n.icone, x, yi, ti, n.service?.port && mort ? C.panne : mort ? "#8594ad" : teinte(n));
        c.globalAlpha = 1; n.haut = yi - ti / 2;
      }
      dessins.push([x - T * 0.38, n.haut + 1, x + T * 0.38, y]);
    }
    // Étiquettes : l'essentiel d'abord ; une étiquette qui n'a pas de place s'affiche en zoomant (le toucher marche toujours)
    const rang = (n) => (n.id === choisi || estNeuf(n.id) ? 0 : n.infra ? 1 : n.service?.ok === false ? 2 : n.appareil && !n.appareil.actif ? 4 : 3);
    c.textBaseline = "middle"; c.textAlign = "left";
    for (const n of [...noeuds].sort((a, b) => rang(a) - rang(b))) {
      if (n.px < -90 || n.px > larg + 90 || n.py < -20 || n.haut > haut + 40) continue;      // hors de l'écran
      const f = n.infra ? 13.5 : cam.s < 24 ? 10.5 : 12.5, st = sousTitre(n);
      c.font = `600 ${f}px Roboto, system-ui, sans-serif`; const neuf = estNeuf(n.id), val = n.appareil?.valeur ? " · " + n.appareil.valeur : "";
      let nom = court(n.nom, 26) + val, w = c.measureText(nom).width;
      const place = n.infra || n.id === choisi ? 220 : 2 * PAS * cam.s - 14;      // la largeur jusqu'au voisin de la même rangée
      if (w > place && val) { nom = n.appareil.valeur; w = c.measureText(nom).width; }     // le dessin dit déjà de quel appareil il s'agit
      for (let i = n.nom.length - 1; w > place && !val && i > 3; i--) { nom = court(n.nom, i); w = c.measureText(nom).width; }
      if (st) { c.font = `${f - 1}px Roboto, system-ui, sans-serif`; w = Math.max(w, c.measureText(st).width); }
      if (neuf) { nom = "Nouveau · " + court(n.nom, 20); w = c.measureText(nom).width; }
      const lw = w + 13, lh = st ? f * 2.9 : f + 6, bas = n.py + n.t * cam.s * ky + 4;
      const dessus = [n.px - lw / 2, n.haut - lh - 2], dessous = [n.px - lw / 2, bas], cotes = [[n.px - n.t * cam.s - 7 - lw, n.py - lh / 2], [n.px + n.t * cam.s + 7, n.py - lh / 2]];
      const essais = n.nombre != null ? [dessus, ...cotes] : n.infra ? [dessus, dessous, ...cotes] : [dessus, dessous];
      const places = essais.filter((p) => !cotes.includes(p) || grande || (p[0] > 0 && p[0] + lw < larg)).map(([x, y]) => { const X = grande ? x : Math.max(3, Math.min(larg - lw - 3, x)); return [X, y, X + lw, y + lh]; }).filter(libre);
      // L'essentiel évite les dessins ; un appareil est nommé au-dessus de lui, ou en dessous si rien d'autre n'y est
      const libres = places.filter((r) => hors(r, dessins)), ici = n.infra ? libres[0] || places[0] : places.find((r) => r[1] === dessus[1]) || libres[0];
      if (!ici) continue;
      boites.push(ici); n.boite = ici; const [x, y] = ici, panne = n.service?.ok === false && n.service.port, absent = n.appareil && !n.appareil.actif;
      c.beginPath(); c.roundRect(x, y, lw, lh, 4); c.fillStyle = "#0b1424e0"; c.fill();
      if (n.infra) { c.strokeStyle = "#34496e"; c.lineWidth = 1; c.stroke(); }
      c.fillStyle = neuf ? C.neuf : panne ? C.panne : absent ? "#5b6b85" : n.couleur; c.fillRect(x + 3, y + 3, 2.5, lh - 6);
      c.font = `600 ${f}px Roboto, system-ui, sans-serif`; c.fillStyle = absent ? C.doux : "#eef4ff"; c.fillText(nom, x + 9, st ? y + f * 0.85 + 1 : y + lh / 2 + 0.5);
      if (st) { c.font = `${f - 1}px Roboto, system-ui, sans-serif`; c.fillStyle = "#b9c8df"; c.fillText(st, x + 9, y + f * 2.05 + 1); }
    }
  }

  // ---------- flux : plus le débit est fort, plus les points vont vite et sont gros ----------
  const halo = {};
  function point(col) {
    if (halo[col]) return halo[col];
    const k = document.createElement("canvas"); k.width = k.height = 32; const c = k.getContext("2d"), g = c.createRadialGradient(16, 16, 0, 16, 16, 16);
    g.addColorStop(0, "#fff"); g.addColorStop(0.25, col); g.addColorStop(1, col + "00"); c.fillStyle = g; c.fillRect(0, 0, 32, 32); return (halo[col] = k);
  }
  const force = (o) => (o == null || o < 25 ? 0 : Math.min(1, Math.max(0.06, (Math.log10(o * 8) - 2.3) / 5.7)));
  function flux(dt) {
    const c = cx.flux; c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, larg, haut); c.globalCompositeOperation = "lighter";
    for (const l of liens) {
      if (!l.ecran) continue;
      const d = l.donnees() || {}, tot = l.cumul.at(-1), col = l.genre === "disque" ? C.disque : l.a.zone === "invite" ? C.invite : null;
      const voies = [["d", force(d.down), col || C.down, 1], ["u", force(d.up), col || C.up, -1]];
      l.v ||= {};
      for (const [k, cible, couleur, dir] of voies) {
        const v = (l.v[k] ||= { f: 0, p: Math.random() * 40 });
        v.f += (cible - v.f) * Math.min(1, dt * 1.5); if (v.f < 0.02) continue;
        const pas = 34, taille = (2.2 + 4.8 * v.f) * Math.min(1.6, cam.s / 22 + 0.25);
        if (!calme.matches) v.p = (v.p + dt * (14 + 95 * v.f)) % pas;
        c.globalAlpha = 0.35 + 0.65 * v.f; let i = 1;
        for (let q = v.p; q < tot; q += pas) {
          const m = dir > 0 ? q : tot - q;
          if (dir > 0) while (l.cumul[i] < m) i++; else { i = 1; while (l.cumul[i] < m) i++; }
          const [x0, y0] = l.ecran[i - 1], [x1, y1] = l.ecran[i], r = (m - l.cumul[i - 1]) / (l.cumul[i] - l.cumul[i - 1] || 1);
          c.drawImage(point(couleur), x0 + (x1 - x0) * r - taille, y0 + (y1 - y0) * r - taille + (dir > 0 ? -1.2 : 1.2), taille * 2, taille * 2);
        }
      }
    }
    c.globalAlpha = 1; c.globalCompositeOperation = "source-over";
  }
  let avant = 0;
  function boucle(t) { const dt = Math.min(0.1, (t - avant) / 1000 || 0); avant = t; if (etat && larg) { avancer(dt); flux(dt); } requestAnimationFrame(boucle); }

  let aPeindre = false;
  function repeindre() { if (aPeindre) return; aPeindre = true; requestAnimationFrame(() => { aPeindre = false; if (etat && larg) { peindreFond(); peindreObjets(); peindreRepere(); } }); }
  function taille() {
    const r = $("scene").getBoundingClientRect(); if (!r.width || !r.height) return;
    larg = r.width; haut = r.height; dpr = Math.min(3, devicePixelRatio || 1);
    for (const c of [cv.fond, cv.flux, cv.objets]) { c.width = Math.round(larg * dpr); c.height = Math.round(haut * dpr); }
    if (etat) { construire(true); if (ajuste || !cam.base) cadrer(); else { cam.base = echelle(); borner(); } repeindre(); }
  }

  // ---------- fiche et liste ----------
  const estNeuf = (id) => etat.nouveaux?.[id] != null;
  const ligne = (a, b) => { const d = document.createElement("div"); d.className = "l"; for (const t of [a, b]) { const s = document.createElement("span"); s.textContent = t; d.append(s); } return d; };
  function lignes(n) {
    const quand = (d) => (d.mesure ? [["Mesuré à", heure(d.mesure)]] : []);
    if (n.appareil) {
      const a = n.appareil, o = [];
      if (a.lien === "radio") return a.volets?.some((v) => v.commandes.length) ? [] : a.infos;
      if (!a.actif) o.push(["Absent", a.vu ? "vu le " + jourHeure(a.vu) : ""]);
      else if (a.deduit) o.push(["Débit de cette prise de la box", sens(a)]);
      else o.push([a.releve_lent ? "Débit (relevé toutes les 30 s)" : "Débit", a.down == null ? "non mesuré" : sens(a)]);
      const chef = noeuds.find((x) => x.id === a.parent);
      o.push([LIENS[a.lien] + (a.bande ? " " + a.bande : ""), a.ip || ""], ["Branché sur", (chef ? chef.nom : "Livebox") + (a.suppose ? " (supposé)" : "")]);
      if (a.deduit) o.push(["Switch", "déduit : la box ne le voit pas"]);
      if (a.actif && a.vu) o.push(["Dernière connexion", jourHeure(a.vu)]);
      if (estNeuf(a.id)) o.unshift(["Vu ici pour la première fois", jourHeure(etat.nouveaux[a.id] * 1000)]);
      return [...o, ...a.infos, ...(a.actif ? quand(a) : [])];
    }
    if (n.service) {
      const s = n.service, c = s.conteneurs || [];
      return [["État", s.ok == null ? "inconnu" : s.ok ? "en marche" : s.port ? "ne répond pas" : "arrêté"], ...(s.port ? [["Port", String(s.port)]] : []),
        ...(s.down != null || s.up != null ? [["Reçu et envoyé", sens(s)]] : s.hote ? [["Débit", "non mesurable séparément"]] : []),
        ...(s.cpu != null ? [["Processeur", pct(s.cpu)]] : []), ...(s.mem != null ? [["Mémoire", memoire(s.mem)]] : []),
        ...c.map(([nom, e]) => ["Conteneur " + nom, e])];
    }
    if (n.disque) return [["Lecture", octets(n.disque.lecture)], ["Écriture", octets(n.disque.ecriture)], ...n.disque.infos];
    if (n.id === "nas") return [["Débit", sens(n.nas)], ...n.nas.infos, ...quand(n.nas)];
    if (n.id === "wifi") return [["Débit de tout le Wi-Fi", sens(etat.wifi)], ["Connectés à la box", appareils(n.nombre)], ...quand(etat.wifi)];
    const i = etat.internet; return [["Internet", i.enligne == null ? "état inconnu" : i.enligne ? "en ligne" : "hors ligne"], ["Débit", sens(i)], ["Temps de réponse", i.latence == null ? "–" : i.latence + " ms"],
      ...(i.marche_s ? [["Box en marche depuis", duree(i.marche_s)]] : []), ...quand(i)];
  }
  // Un lien : son débit, sa nature, ce qu'il peut porter
  function lignesLien(l) {
    const d = l.donnees() || {}, a = l.a.appareil, i = etat.internet, cap = d.capacite;
    if (l.genre === "disque") return [["Lu sur le disque", octets(d.up)], ["Écrit sur le disque", octets(d.down)]];
    if (l.genre === "service") return [["Reçu et envoyé", d.down == null && d.up == null ? "non mesuré" : sens(d)]];
    const o = [["Passe en ce moment", a && !a.actif ? "rien, absent" : d.down == null && d.up == null ? "non mesuré" : sens(d)]];
    if (l.a.id === "livebox") o.push(["Liaison", i.lien ? "Internet (" + i.lien + ")" : "Internet"]);
    else if (l.a.id === "wifi") o.push(["Liaison", "Wi-Fi de la box"]);
    else o.push(["Liaison", (a ? LIENS[a.lien] + (a.bande ? " " + a.bande : "") : "Câble") + (l.suppose ? " (supposée)" : "")]);
    if (cap) o.push(["Utilisé", pct((Math.max(d.down || 0, d.up || 0) * 8e-4) / cap) + " de " + (cap >= 1000 ? nb(cap / 1000) + " Gb/s" : cap + " Mb/s")]);
    if (d.releve_lent) o.push(["Relevé", "toutes les 30 s"]);
    if (d.mesure) o.push(["Mesuré à", heure(d.mesure)]);
    return o;
  }
  // Qui fait passer ce débit : les appareils au bout du lien, ou les services pour le NAS
  function derriere(l) {
    const id = l.a.id, chefs = new Set(etat.appareils.map((a) => a.parent)), vifs = etat.appareils.filter((a) => a.actif && !a.deduit), nas = etat.nas && { id: "nas", nom: etat.nas.nom, down: etat.nas.down, up: etat.nas.up };
    const sous = (p) => [...vifs.filter((a) => a.parent === p).flatMap((a) => (chefs.has(a.id) ? [a, ...sous(a.id)] : [a])), ...(nas && etat.nas.parent === p ? [nas] : [])];
    if (id === "nas") return etat.nas.services.map((s) => ({ id: "s:" + s.nom, nom: s.nom, down: s.down, up: s.up }));
    if (id === "livebox") return [...vifs.filter((a) => !vifs.some((b) => b.parent === a.id)), ...(nas ? [nas] : [])];
    if (id === "wifi") return liens.filter((x) => x.de.id === "wifi" && x.a.appareil?.actif).map((x) => x.a.appareil);
    return l.a.appareil ? sous(id) : [];
  }
  // Qui est relié à qui : pour un service, les appareils et Internet ; pour un appareil, les services du NAS dont il se sert
  function relies(n) {
    const c = etat.nas?.connexions || [], cible = n.lien ? n.lien.a : n, noms = { internet: "Internet", livebox: "Livebox", tailscale: "Tailscale" };
    const o = cible.service ? c.filter((x) => x.service === cible.service.histoire).map((x) => ({ id: x.avec, nom: noms[x.avec] || etat.appareils.find((a) => a.id === x.avec)?.nom || "Autre appareil de la maison", nombre: x.nombre }))
      : cible.appareil ? c.filter((x) => x.avec === cible.id && x.service).map((x) => { const s = etat.nas.services.find((y) => y.histoire === x.service); return s && { id: "s:" + s.nom, nom: s.nom, nombre: x.nombre }; }).filter(Boolean) : [];
    return o.sort((a, b) => b.nombre - a.nombre || a.nom.localeCompare(b.nom));
  }
  let vuPasse = "", autres = [], tousFlux = false, appuye = false;
  function passage(n) {
    const d = $("d-passe"), rel = relies(n); d.hidden = !n.lien && !rel.length; if (d.hidden) { vuPasse = ""; return; }
    const l = n.lien || { genre: "" }, id = n.lien ? l.a.id : "", total = (x) => (x.down || 0) + (x.up || 0), tout = n.lien ? derriere(l) : [], muets = id === "nas" ? etat.nas.services.filter((s) => s.hote && s.ok !== false).length : 0, qui = tout.filter((x) => x.down != null || x.up != null).sort((a, b) => total(b) - total(a));
    const voisins = (n.lien ? autres : []).filter((c) => c !== n.id).map((c) => element(c)).filter(Boolean), neuf = JSON.stringify([n.id, qui.map((x) => [x.id, x.nom, x.down, x.up]), voisins.map((v) => v.id), tousFlux, tout.length, muets, rel]);
    if (neuf === vuPasse || (appuye && vuPasse)) return; vuPasse = neuf;
    const foyer = d.contains(document.activeElement) && document.activeElement.dataset.f, o = [], note = (t) => { const p = document.createElement("p"); p.className = "note"; p.textContent = t; o.push(p); }, titre = (t) => { const h = document.createElement("h3"); h.textContent = t; o.push(h); };
    if (tout.length) {
      titre(id === "nas" ? "Quel service" : "Qui l'utilise");
      if (!qui.length) note(id === "nas" ? "All-in-One ne donne pas encore le débit de chaque service." : "Débits non mesurés.");
      for (const x of tousFlux ? qui : qui.slice(0, 5)) {
        const b = bouton("", () => montrer(x.id), "rang"); b.dataset.f = x.id; b.replaceChildren(ligne(x.nom, sens(x)), part(total(x) / (total(qui[0]) || 1), "#1fa694")); o.push(b);
      }
      if (qui.length > 5) { const b = bouton(tousFlux ? "Voir moins" : `Tout voir (${qui.length})`, () => { tousFlux = !tousFlux; vuPasse = ""; fiche(); }, "plus"); b.dataset.f = "tous"; o.push(b); }
    }
    if (muets) note(`${muets} service${muets > 1 ? "s partagent" : " partage"} le réseau du NAS : débit non mesurable séparément.`);
    if (rel.length) {
      titre(n.service || l.a?.service ? "Relié à" : "Relié sur le NAS à");
      for (const x of rel.slice(0, 8)) { const b = bouton("", () => element(x.id) && montrer(x.id), "rang"); b.dataset.f = "r:" + x.id; b.replaceChildren(ligne(x.nom, x.nombre + (x.nombre > 1 ? " connexions" : " connexion"))); o.push(b); }
    }
    if (l.genre === "service") note(l.a.service.hote ? "Ce service partage le réseau du NAS : son débit n'est pas mesurable séparément." : l.a.service.down == null && l.a.service.up == null ? "All-in-One ne donne pas encore le débit de ce service." : "Débit de ce service, vers Internet et la maison ensemble.");
    else if (n.lien && l.genre !== "disque") note("La box compte les données, elle ne dit pas ce qu'elles contiennent : ni site, ni vidéo, ni fichier.");
    if (voisins.length) { titre("Au même endroit"); for (const v of voisins) { const b = bouton(v.nom, () => choisir(v.id), "plus"); b.dataset.f = v.id; o.push(b); } }
    d.replaceChildren(...o); if (foyer) d.querySelector(`[data-f="${CSS.escape(foyer)}"]`)?.focus({ preventScroll: true });
  }
  $("detail").addEventListener("pointerdown", () => { appuye = true; });       // une liste ne se redessine pas sous le doigt : le toucher serait perdu
  for (const t of ["pointerup", "pointercancel"]) addEventListener(t, () => { appuye = false; }, true);
  const LIENS = { cable: "Câble", wifi: "Wi-Fi", invite: "Wi-Fi invité", radio: "Radio", autre: "Liaison inconnue" };
  function fiche() {
    const n = element(choisi), h = $("fiche").querySelector("h2"), d = $("fiche").querySelector("div");
    $("detail").hidden = !n;
    if (n) {
      const col = teinte(n); $("detail").style.borderColor = n.lien ? n.couleur : n.appareil && !n.appareil.actif ? "#8594ad" : col === "#f1f6ff" ? n.couleur : [col].flat()[0];
      $("d-nom").textContent = n.nom; $("d-lignes").replaceChildren(...(n.lien ? lignesLien(n.lien) : lignes(n)).map((l) => ligne(...l))); passage(n);
      $("b-connu").hidden = !estNeuf(n.id); commandes(n);
      const nas = n.id === "nas" && n.nas.charge, seul = nas && vueNas === "charge"; $("d-vues").hidden = !nas; $("d-lignes").hidden = $("d-histoire").hidden = seul; $("d-charge").hidden = !(seul || n.service);
      for (const b of $("d-vues").children) b.setAttribute("aria-pressed", b.dataset.v === vueNas);
      if (seul || n.service) peindreCharge(n); if (!seul) histoire(n.lien ? n.lien.a : n);
    }
    const parents = new Set(etat.appareils.map((a) => a.parent));      // un répéteur répéterait le débit des siens
    const top = etat.appareils.filter((a) => a.actif && !a.deduit && !parents.has(a.id) && a.down != null).sort((a, b) => b.down + b.up - a.down - a.up).slice(0, 3);
    const suite = document.createElement("span"); suite.className = "long"; suite.textContent = " en ce moment"; h.replaceChildren("Les plus actifs", suite);
    d.replaceChildren(...(top.length ? top.map((a) => ligne(a.nom, sens(a))) : [ligne("Débits non mesurés", "")]));
  }
  function choisir(id) {
    choisi = id; if (!id) { poserFiche(null); vueNas = "general"; tous = false; } tousFlux = false; repeindre(); fiche(); alerte(); retour();
    const n = noeuds.find((x) => x.id === id), [d, b] = couvert();                 // jamais caché sous sa propre fiche
    if (n && (n.px > larg - d - 30 || n.py > haut - b - 30)) aller(id); else if (!id && ajuste) { cadrer(); repeindre(); }
  }

  // La fiche se déplace par son titre ; fermée, elle reprend sa place habituelle
  let fichePosee = null;
  function poserFiche(p) {
    const s = $("detail").style; fichePosee = p; $("detail").classList.toggle("posee", !!p);
    if (!p) { s.left = s.right = s.top = s.bottom = ""; return; }
    const r = $("detail").getBoundingClientRect(), x = Math.max(0, Math.min(innerWidth - r.width, p[0])), tel = matchMedia("(max-width: 599px), (max-height: 499px)").matches;
    const y = Math.max(0, Math.min(innerHeight - (tel ? 56 : r.height), p[1]));      // sur un ordinateur, la fiche reste entière à l'écran
    fichePosee = [x, y]; s.left = x + "px"; s.top = y + "px"; s.right = s.bottom = "auto"; s.setProperty("--haut", y + "px");
  }
  {
    const h = $("d-nom"); let pris = null;
    h.addEventListener("pointerdown", (e) => { const r = $("detail").getBoundingClientRect(); pris = [e.clientX - r.left, e.clientY - r.top]; h.setPointerCapture(e.pointerId); });
    h.addEventListener("pointermove", (e) => { if (pris) poserFiche([e.clientX - pris[0], e.clientY - pris[1]]); });
    for (const t of ["pointerup", "pointercancel"]) h.addEventListener(t, () => { pris = null; });
    addEventListener("resize", () => { if (fichePosee) poserFiche(fichePosee); });
  }

  // ---------- historique d'un élément : chargé à l'ouverture de sa fiche, puis chaque minute ----------
  const cleHistoire = (n) => (n.id === "livebox" ? "internet" : n.id === "nas" ? n.nas.histoire : n.service || n.disque || n.appareil?.lien === "radio" ? null : n.id);
  let suivi = { cle: null, le: 0 };
  async function histoire(n) {
    const cle = cleHistoire(n), d = $("d-histoire"), t = Date.now();
    if (cle !== suivi.cle) { suivi = { cle, le: 0 }; d.replaceChildren(); }
    if (!cle || t - suivi.le < 60000) return;
    suivi.le = t;
    try {
      const h = enExemple ? exemple.historique(cle) : await api("historique", b64(cle)).then((r) => { if (!r.ok) throw r.status; return r.json(); });
      if (suivi.cle === cle) d.replaceChildren(...tableau(h, etat.memoire, n.appareil ? "Présent" : "En ligne"));
    } catch { if (suivi.cle === cle && !d.firstChild) d.textContent = "Historique non chargé, nouvel essai dans une minute."; }
  }
  function tableau(h, memoire, mot) {
    const titre = document.createElement("h3"); titre.textContent = "Dernières 24 heures";
    if (!memoire) { titre.textContent = "Historique indisponible : la carte ne peut rien enregistrer sur le NAS"; return [titre]; }
    const total = (l) => l.reduce(([d, u, e, p], [, jd, ju, jp, je]) => [jd == null ? d : (d || 0) + jd, ju == null ? u : (u || 0) + ju, e || je, p + jp], [null, null, 0, 0]);
    const ecrire = ([d, u, e]) => (d == null && u == null ? "non mesuré" : `${e ? "≈ " : ""}↓ ${volume(d)}  ↑ ${volume(u)}`);
    const jour = total(h.jours.filter((j) => j[0] === h.aujourdhui)), tout = total(h.jours), date = (j) => new Date(j + "T12:00").toLocaleDateString("fr-FR", { weekday: "short", day: "numeric", month: "short" });
    const jeune = h.debut && (Date.parse(h.aujourdhui) - Date.parse(h.debut)) / 864e5 < 6;
    const o = [ligne("Consommé aujourd'hui", ecrire(jour)), ligne(jeune ? "Depuis le " + date(h.debut) : "Sur 7 jours", ecrire(tout)), ligne(mot + " aujourd'hui", duree(jour[3]))];
    if (tout[2]) o.push(ligne("≈ : estimé, un relevé toutes les 30 s", ""));
    if (h.jours.length > 1) {
      const de = document.createElement("details"), s = document.createElement("summary"); s.textContent = "Jour par jour";
      de.append(s, ...h.jours.map((j) => ligne(`${date(j[0])}, ${mot.toLowerCase()} ${duree(j[3])}`, ecrire(total([j]))))); o.push(de);
    }
    return h.points.length ? [titre, courbe(h, debit, mot), ...o] : [titre, "Il se remplit : premiers chiffres dans dix minutes."];
  }

  // ---------- processeur et mémoire : jauges du NAS, qui consomme, et les dernières 24 heures ----------
  let vueNas = "general", tri = "cpu", tous = false, passe = { cle: null, le: 0 }, jauges = "";
  const COULEURS = { cpu: "#1fa694", mem: "#9a7bea" };
  function part(v, couleur) { const b = document.createElement("i"); b.className = "part"; b.style.setProperty("--p", Math.max(0, Math.min(1, v || 0)) * 100 + "%"); b.style.setProperty("--c", couleur); return b; }
  function peindreCharge(n) {
    const cle = n.service ? n.service.histoire : "nas", d = $("d-charge");
    if (cle !== passe.cle) { passe = { cle, le: 0 }; jauges = ""; d.replaceChildren(document.createElement("div"), document.createElement("div")); }
    if (n.nas) {
      const c = n.nas.charge, qui = [...n.nas.services.map((s) => ({ nom: s.nom, id: "s:" + s.nom, cpu: s.cpu, mem: s.mem })), ...n.nas.processus.map((p) => ({ ...p, nom: p.nom + " (DSM)" }))].filter((x) => x[tri] != null).sort((a, b) => b[tri] - a[tri]);
      const neuf = JSON.stringify([c, qui, tri, tous]);
      if (neuf !== jauges) { jauges = neuf; const foyer = d.contains(document.activeElement) && document.activeElement.dataset.f; d.firstChild.replaceChildren(...consommateurs(c, qui)); if (foyer) d.querySelector(`[data-f="${CSS.escape(foyer)}"]`)?.focus({ preventScroll: true }); }
    }
    if (passe.h && passe.tri !== tri) journee(n);
    if (Date.now() - passe.le < 60000) return; passe.le = Date.now();
    (enExemple ? Promise.resolve(exemple.charge(cle)) : api("charge", b64(cle)).then((r) => { if (!r.ok) throw r.status; return r.json(); })).then((h) => {
      if (passe.cle === cle) { passe.h = h; journee(n); }
    }, () => { if (passe.cle === cle) passe.le = Date.now() - 45000; });
  }
  function journee(n) {                                       // le NAS : la grandeur choisie ; un service : les deux
    const { h } = passe, a = (k) => (!n.nas || k === (tri === "cpu" ? 2 : 3)) && h.points.some((p) => p[k] != null), o = []; passe.tri = tri;
    if (a(2)) o.push(courbeCharge(h, 2, "Processeur", pct, COULEURS.cpu, n.nas ? 100 : 0));
    if (a(3)) o.push(courbeCharge(h, 3, "Mémoire", n.nas ? pct : memoire, COULEURS.mem, n.nas ? 100 : 0));
    if (!o.length && n.nas) { const p = document.createElement("p"); p.className = "note"; p.textContent = "Dernières 24 heures : premiers chiffres dans dix minutes."; o.push(p); }
    $("d-charge").lastChild.replaceChildren(...o);
  }
  function consommateurs(c, qui) {
    const jauge = (nom, v, texte, k) => { const l = ligne(nom, texte), j = document.createElement("div"); j.className = "jauge"; j.append(l, part(v / 100, v >= 90 ? C.panne : COULEURS[k])); return j; };
    const o = [jauge("Processeur", c.cpu, pct(c.cpu), "cpu"), jauge("Mémoire", c.mem, pct(c.mem) + (c.utilise && c.total ? ` · ${memoire(c.utilise)} sur ${memoire(c.total)}` : ""), "mem")];
    const h = document.createElement("h3"); h.textContent = "Ce qui consomme"; o.push(h);
    const choix = document.createElement("div"); choix.className = "choix";
    for (const [k, t] of [["cpu", "Processeur"], ["mem", "Mémoire"]]) { const b = bouton(t, () => { tri = k; fiche(); }); b.dataset.f = k; b.setAttribute("aria-pressed", tri === k); choix.append(b); }
    if (!qui.length) { const p = document.createElement("p"); p.className = "note"; p.textContent = "All-in-One ne donne pas encore le détail par service."; if (!etat.nas.services.some((s) => s.cpu != null || s.mem != null)) return [...o, p]; o.push(choix, p); return o; }
    o.push(choix);
    for (const x of tous ? qui : qui.slice(0, 6)) {
      const b = document.createElement(x.id ? "button" : "div"); b.className = "rang"; b.append(ligne(x.nom, tri === "cpu" ? pct(x.cpu) : memoire(x.mem)), part(x[tri] / (qui[0][tri] || 1), COULEURS[tri]));
      if (x.id) { b.dataset.f = x.id; b.onclick = () => montrer(x.id); } o.push(b);
    }
    if (qui.length > 6) { const b = bouton(tous ? "Voir moins" : `Tout voir (${qui.length})`, () => { tous = !tous; fiche(); }, "plus"); b.dataset.f = "tous"; o.push(b); }
    return o;
  }
  for (const b of $("d-vues").children) b.onclick = () => { vueNas = b.dataset.v; fiche(); };
  $("b-charge").onclick = () => { vueNas = "charge"; montrer("nas"); };

  // ---------- commandes : seulement celles qu'All-in-One annonce, et toujours confirmées ----------
  const VERBES = { allumer: "Allumer", couper: "Couper", demarrer: "Lancer le nettoyage", base: "Renvoyer à la base", redemarrer: "Redémarrer", ouvrir: "Ouvrir", fermer: "Fermer", stop: "Stop" };
  let ordre = { cle: "", confirme: null };
  function commandes(n) {
    if (n.appareil?.volets?.some((v) => v.commandes.length)) return volets(n);
    const l = n.service ? (n.service.commandes || []).flatMap((c) => c.commandes.map((x) => [c.id, x, c.nom, n.service.commandes.length > 1])) : (n.appareil?.commandes || [])
      .filter((x) => !(x === "allumer" && n.appareil.allume === true) && !(x === "couper" && n.appareil.allume === false)).map((x) => [n.id, x, n.nom]);
    const cle = JSON.stringify([n.id, l]); if (n.id === ordre.id && (ordre.confirme || cle === ordre.cle)) return;       // une confirmation ouverte reste en place
    clearTimeout(ordre.confirme); ordre = { id: n.id, cle, confirme: null };
    const lampe = n.appareil?.genre === "lampe", dire = (x) => (lampe && x === "couper" ? "Éteindre" : VERBES[x]);
    $("d-commandes").replaceChildren(...l.map(([id, x, nom, plusieurs]) => bouton(dire(x) + (plusieurs ? " " + nom : ""), () => confirmer(n.id, id, x, nom, dire(x), lampe))));
  }
  const bouton = (t, f, classe = "") => { const b = document.createElement("button"); b.textContent = t; b.className = classe; b.onclick = f; return b; };
  function dit(t, ...suite) { const p = document.createElement("p"); p.setAttribute("role", "status"); p.textContent = t; $("d-commandes").replaceChildren(p, ...suite); }
  function revenir(id, apres = 0) { clearTimeout(ordre.confirme); ordre.confirme = setTimeout(() => { if (ordre.id !== id) return; ordre = { cle: "", confirme: null }; fiche(); }, apres); }
  const demander = async (...a) => { const r = await api(...a); if (r.status === 403) { garder(""); entree(true); } if (!r.ok) throw r.status; return r.json(); };
  // Envoie, puis redemande le résultat avec la même confirmation : rien n'est envoyé deux fois
  async function agir(confirmation, patience = () => {}) {
    if (enExemple) return { ok: true, verifiee: false };
    let r = await demander("agir", confirmation);
    for (const fin = Date.now() + 130000; r.encours && Date.now() < fin;) { patience(); r = await demander("agir", confirmation); }
    if (r.encours) throw 0; return r;
  }
  const SANS_REPONSE = "pas de réponse, regarde si c'est fait avant de recommencer";

  // Les volets, un par un. Ils ne disent pas où ils en sont : position supposée, et Stop proposé seulement après un ordre (à l'arrêt, il les ferait bouger)
  const COURSE = 60000, gestes = {}; let vusVolets = "";
  function volets(n) {
    clearTimeout(ordre.confirme); ordre = { id: n.id, cle: "", confirme: null };
    const t = Date.now(), d = $("d-commandes"), l = n.appareil.volets.map((v) => { const g = gestes[v.id]; if (g && t > g.fin) delete gestes[v.id]; return [v, gestes[v.id]]; });
    const neuf = JSON.stringify(l); if (neuf === vusVolets && d.querySelector(".volet")) return; vusVolets = neuf;
    const foyer = d.contains(document.activeElement) && document.activeElement.dataset.f;
    d.replaceChildren(...l.map(([v, g]) => {
      const r = document.createElement("div"), nom = document.createElement("span"), e = document.createElement("small"); r.className = "volet";
      nom.append(v.nom, document.createElement("br"), e); e.textContent = g ? g.dit : v.etat; if (g) e.setAttribute("role", "status"); r.append(nom);
      const b = (x, texte, f, classe) => { const o = bouton(texte, f, classe); o.dataset.f = v.id + x; o.setAttribute("aria-label", `${texte}, ${v.nom}`); r.append(o); };
      if (g?.confirmation) { b("oui", "Oui, " + VERBES[g.x].toLowerCase(), () => bouger(v, g), "oui"); b("non", "Annuler", () => geste(v, null)); }
      else if (g?.stop) b("stop", "Stop", () => preparer(v, "stop"), "oui");
      else if (!g?.occupe) for (const x of ["ouvrir", "fermer"]) if (v.commandes.includes(x)) b(x, VERBES[x], () => preparer(v, x));
      return r;
    }));
    if (foyer) d.querySelector(`[data-f="${CSS.escape(foyer)}"]`)?.focus({ preventScroll: true });
  }
  function geste(v, g) { if (g) gestes[v.id] = g; else delete gestes[v.id]; if (etat) fiche(); if (g) setTimeout(() => { if (gestes[v.id] === g) geste(v, null); }, g.fin - Date.now() + 50); }
  const rater = (v, e, stop) => geste(v, { dit: "Pas confirmé : " + e, stop, fin: Date.now() + (stop ? COURSE : 8000) });
  async function preparer(v, x) {
    geste(v, { dit: x === "stop" ? "Stop…" : "Un instant…", occupe: true, fin: Date.now() + 25000 });
    try {
      const p = enExemple ? { ok: true, confirmation: "exemple" } : await demander("preparer", b64(v.id), x);
      if (!p.ok) return rater(v, p.erreur, false);
      if (x !== "stop") return geste(v, { dit: VERBES[x] + " ce volet ?", x, confirmation: p.confirmation, fin: Date.now() + 28000 });
      const r = await agir(p.confirmation); if (r.ok) geste(v, { dit: "Stop envoyé", fin: Date.now() + 5000 }); else rater(v, r.erreur, false);      // Stop : sans question, chaque seconde compte
    } catch { rater(v, x === "stop" ? SANS_REPONSE : "la carte ne répond pas", x === "stop" && v.commandes.includes("stop")); }
  }
  async function bouger(v, { x, confirmation }) {
    const stop = v.commandes.includes("stop"), g = { dit: "Envoi…", stop, fin: Date.now() + 130000 }; geste(v, g);
    const suite = (f) => { if (gestes[v.id] === g) f(); };                             // un Stop entre-temps prend la main
    try { const r = await agir(confirmation); suite(() => (r.ok ? geste(v, { dit: "Ordre accepté, mouvement non vérifié", stop, fin: Date.now() + COURSE }) : rater(v, r.erreur, false))); }
    catch { suite(() => rater(v, SANS_REPONSE, stop)); }
  }

  async function confirmer(ici, id, x, nom, verbe, lampe) {
    const effet = x === "couper" && !lampe ? " Ce qui est branché dessus s'éteint." : x === "redemarrer" ? " Il sera coupé un court moment." : "";
    const rate = (e) => { if (ordre.id === ici) { dit("Pas confirmé : " + e + "."); revenir(ici, 6000); } };
    ordre.confirme = 1; dit("Un instant…");
    try {
      const p = enExemple ? { ok: true } : await demander("preparer", b64(id), x); if (ordre.id !== ici) return;
      if (!p.ok) return rate(p.erreur);
      dit(`${verbe} « ${nom} » ?${effet}`, bouton("Oui, " + verbe.toLowerCase(), async () => {
        clearTimeout(ordre.confirme); ordre.confirme = 1; dit("Envoi…");
        try {
          const r = await agir(p.confirmation, () => { if (ordre.id === ici) dit("Envoyé. All-in-One vérifie que c'est fait, jusqu'à deux minutes…"); });
          if (!r.ok) return rate(r.erreur);
          if (ordre.id === ici) { dit("Commande faite. L'état affiché suit dans les 30 secondes."); revenir(ici, 6000); }
        } catch { rate(SANS_REPONSE); }
      }, "oui"), bouton("Annuler", () => revenir(ici)));
      revenir(ici, 28000);
    } catch { rate("la carte ne répond pas"); }
  }

  // ---------- appareil jamais vu ----------
  function alerte() {
    const l = etat.appareils.filter((a) => estNeuf(a.id)), a = l[0]; $("alerte").hidden = !a || !$("detail").hidden; if (!a) return;
    $("alerte").querySelector("p").textContent = `Appareil jamais vu : ${a.nom}` + (l.length > 1 ? ` (et ${l.length - 1} autre${l.length > 2 ? "s" : ""})` : "");
    $("alerte").dataset.id = a.id;
  }
  async function connaitre(id) {
    try { if (!enExemple && !(await api("connu", b64(id))).ok) throw 0; } catch { message("Pas enregistré : la carte ne répond pas. Réessaie."); return; }
    delete etat.nouveaux[id]; if (enExemple) exemple.connu = true; alerte(); fiche(); repeindre();
  }
  const montrer = (id) => { if (!noeuds.some((n) => n.id === id)) filtrerPar(etat.appareils.find((a) => a.id === id)?.actif === false ? "absents" : "tout"); choisir(id); aller(id); };
  $("alerte").querySelector(".voir").onclick = () => montrer($("alerte").dataset.id);
  $("alerte").querySelector(".connu").onclick = () => connaitre($("alerte").dataset.id);
  $("b-connu").onclick = () => connaitre(choisi);

  // Le bouton Retour d'Android ferme la liste ou la fiche au lieu de quitter la carte
  let couche = false, prevu = 0;
  function retour() {
    clearTimeout(prevu); prevu = setTimeout(() => {
      const ouvert = !$("liste").hidden || !$("detail").hidden;
      if (ouvert === couche) return;
      couche = ouvert; if (ouvert) history.pushState(null, ""); else history.back();
    });
  }
  addEventListener("popstate", () => { if (!couche) return; couche = false; if (!$("liste").hidden) ouvrirListe(false); choisir(null); });

  function liste() {
    if ($("liste").hidden) return;
    const q = $("cherche").value.trim().toLocaleLowerCase("fr"), ul = $("liste").querySelector("ul"), y = ul.scrollTop, foyer = document.activeElement?.dataset?.id;
    ul.replaceChildren(...etat.appareils.filter((a) => (a.nom + " " + a.ip + (a.lien === "radio" ? a.infos.join(" ") : "")).toLocaleLowerCase("fr").includes(q)).sort((a, b) => estNeuf(b.id) - estNeuf(a.id) || b.actif - a.actif).map((a) => {
      const li = document.createElement("li"), b = document.createElement("button"), s = document.createElement("small");
      b.dataset.id = a.id; b.append(a.nom, document.createElement("br"), s); li.className = a.actif ? "" : "absent";
      const j = etat.jour?.[a.id]; s.textContent = [estNeuf(a.id) ? "Nouveau" : null, a.actif ? null : "Absent", LIENS[a.lien], a.ip, a.down != null ? sens(a) : null, j && j[0] != null ? "aujourd'hui " + volume(j[0] + (j[1] || 0)) : null].filter(Boolean).map((x) => x.replaceAll(" ", "\u00a0")).join(" · ");
      b.onclick = () => { ouvrirListe(false); montrer(a.id); }; li.append(b); return li;
    }));
    ul.scrollTop = y; if (foyer) ul.querySelector(`[data-id="${CSS.escape(foyer)}"]`)?.focus({ preventScroll: true });
  }
  function ouvrirListe(o) {
    $("liste").hidden = !o; document.body.classList.toggle("liste", o); $("b-liste").setAttribute("aria-expanded", o); $("b-liste").textContent = o ? "Fermer" : "Liste";
    if (o && etat) liste();
    retour();
  }
  function filtrerPar(f) {
    filtre = $("b-filtre").value = f; $("b-filtre").classList.toggle("actif", f !== "tout"); if (!etat) return;
    ajuste = true; appliquer(etat); if (choisi && !element(choisi)) choisir(null);
  }

  // ---------- déplacer les éléments ; les places sont gardées par le serveur, en cases, les mêmes sur tous les écrans ----------
  let sur = 0;
  function aRanger() { clearTimeout(sur); sur = 0; $("b-ranger").textContent = "Tout ranger"; $("b-ranger").hidden = !Object.keys(etat.places || {}).length; }
  // Élément sous le doigt : sa position suit, ses liens aussi
  const auSol = (X, Y) => { const u = (X - cam.x) / cam.s, v = (Y - cam.y) / (ky * cam.s); return [(u + v) / 2, (v - u) / 2]; };
  function saisir(n, X, Y) { const [x, y] = auSol(X, Y); prise = { n, etendue: etendue(), dx: n.x - x, dy: n.y - y, d: [n.x, n.y], ecran: [X, Y], case: [n.cx, n.cy], bouge: false }; repeindre(); }
  function tenir() {
    const { n, dx, dy, ecran } = prise, [x, y] = auSol(...ecran), B = 60 * PAS, borne = (v) => Math.max(-B, Math.min(B, v));
    n.x = borne(x + dx); n.y = borne(y + dy); prise.case = libre(noeuds.filter((m) => m !== n), Math.round(n.x / PAS), Math.round(n.y / PAS));
    for (const l of liens) if (l.a === n || l.de === n) l.pts = route(l.de, l.a);
    noeuds.sort((a, b) => a.x + a.y - b.x - b.y); repeindre();
  }
  function lacher(garder) {
    if (!prise) return;
    const { n, d, bouge, case: c } = prise; prise = null; if (bouge) ajuste = false;
    if (garder && bouge && (c[0] !== n.cx || c[1] !== n.cy)) { (etat.places ||= {})[n.id] = c; enregistrer("place", b64(n.id), ...c); } else [n.x, n.y] = d;
    construire(); if (!grande) cam.base = echelle(); aRanger(); repeindre();
  }
  let ecritures = Promise.resolve(), enAttente = 0, choixLe = 0;
  function enregistrer(...quoi) {
    if (enExemple) return;
    enAttente++; ecritures = ecritures.then(async () => {
      try { const r = await api(...quoi); if (!r.ok) throw r.status; } catch { message("Place non enregistrée : la carte ne répond pas. Refais-le dans un instant."); }
      enAttente--; choixLe = performance.now();
    });
  }
  $("b-filtre").onchange = () => filtrerPar($("b-filtre").value);
  $("b-ranger").onclick = () => {
    if (!sur) { $("b-ranger").textContent = "Tout remettre ? Oui"; sur = setTimeout(aRanger, 5000); return; }      // un deuxième toucher confirme
    for (const k in etat.places) delete etat.places[k]; enregistrer("ranger"); aRanger(); construire(); if (grande) borner(); else cadrer(); repeindre();
  };

  // ---------- arrivée des données ----------
  function appliquer(e) {
    etat = e; if (!sur) aRanger(); $("b-charge").hidden = !e.nas?.charge;
    const nouveau = JSON.stringify([filtre, e.places, e.internet.modele, e.appareils.map((a) => [a.id, a.actif, a.lien, a.nom, a.icone, a.parent, a.suppose]), e.nas && [e.nas.nom, e.nas.parent, e.nas.disques.map((d) => d.id), e.nas.services.map((s) => s.nom)]]);
    if (nouveau !== plan) {
      plan = nouveau;
      if (larg) { construire(); if (ajuste) cadrer(); else borner(); }
    } else {
      const m = new Map(e.appareils.map((a) => [a.id, a]));
      for (const n of noeuds) {
        if (n.appareil) n.appareil = m.get(n.id);
        if (n.nas) n.nas = e.nas;
        if (n.disque) n.disque = e.nas.disques.find((d) => "d:" + d.id === n.id);
        if (n.service) n.service = e.nas.services.find((s) => "s:" + s.nom === n.id);
      }
    }
    $("titre").textContent = document.title = e.titre;
    const nAbs = e.appareils.filter((a) => !a.actif).length; $("b-filtre").options[1].text = `Avec les absents (${nAbs})`;
    repeindre(); fiche(); liste(); alerte();
  }
  function message(t) { $("message").hidden = !t; $("message").textContent = t || ""; }
  function pied() {
    if (!etat) { $("pied").textContent = "Pas encore de données"; return; }
    const n = etat.appareils.filter((a) => a.actif && !a.deduit).length + (etat.nas ? 1 : 0), t = etat.debits_a, age = Date.now() / 1000 - t;
    $("pied").textContent = appareils(n) + " en ligne · " + (!t ? "débits non mesurés" : age > 45 ? `figé depuis ${heure(t)}` : `débits de ${heure(t)}`);
  }
  // Dans un portail : la session ouverte par le code, valable 30 minutes. Gardée ici pour revenir sur l'onglet sans le ressaisir ; jamais le code
  let jeton = ""; const SESSION = "carte-session";
  function garder(j) { jeton = j; try { if (j) localStorage.setItem(SESSION, j); else localStorage.removeItem(SESSION); } catch { /* stockage refusé : code redemandé */ } }
  if (self !== top || /[?&]integre\b/.test(location.search)) try { jeton = localStorage.getItem(SESSION) || ""; } catch { /* idem */ }
  const b64 = (t) => btoa(String.fromCharCode(...new TextEncoder().encode(t))).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
  const api = (quoi, ...args) => fetch(["api", quoi, jeton, ...args].filter((x) => x !== "").join("/"), { headers: { "X-Carte": "1" }, cache: "no-store", signal: AbortSignal.timeout(20000) });
  function entree(oui) {
    if (oui && !$("entree").hidden) return;
    $("entree").hidden = !oui; document.body.classList.toggle("verrou", oui); if (oui) { $("code").value = ""; voir(false); $("code").focus(); }
  }
  function refus(t) { $("refus").hidden = !t; $("refus").textContent = t; }
  function voir(oui) { $("code").type = oui ? "text" : "password"; $("voir").setAttribute("aria-pressed", oui); $("voir").setAttribute("aria-label", oui ? "Masquer le code" : "Afficher le code"); }
  $("voir").onclick = () => voir($("code").type === "password");
  $("entree").onsubmit = async (e) => {
    e.preventDefault(); const b = $("entree").querySelector(".ouvrir"); if (b.disabled) return; b.disabled = true; refus("");
    try {
      const lire = (u) => fetch(u, { signal: AbortSignal.timeout(20000) }), d = await lire("api/defi");
      if (!d.ok) throw new Error(d.status);
      const { defi } = await d.json(), r = await lire(`api/ouvrir/${defi}/${preuve($("code").value.trim(), defi)}`);
      if (r.ok) { garder((await r.json()).jeton); entree(false); message(""); releve(); }
      else if (r.status === 403) { refus("Code incorrect. Vérifie-le et recommence."); $("code").select(); }
      else if (r.status === 429) refus("Trop d'essais avec un code faux. Attends 5 minutes et recommence.");
      else throw new Error(r.status);
    } catch { refus("La carte ne répond pas. Réessaie."); }
    b.disabled = false;
  };
  const tirer = enExemple ? async () => exemple() : async () => {
    const r = await api("etat");
    if (r.status === 401 && self === top) location.reload();        // code changé : l'écran de saisie revient (pas dans une autre appli)
    if (r.status === 403) { garder(""); entree(true); return null; }      // affichée par le portail : pas de session, ou finie
    if (!r.ok) throw new Error(r.status); return r.json();
  };
  let reveil = 0, enCours = false;
  async function releve() {
    if (enCours) return; enCours = true; clearTimeout(reveil);
    let suite = 2;
    if (!document.hidden) {
      try {
        const debut = performance.now(), e = await tirer(); if (e?.places && etat && (enAttente || debut < choixLe)) e.places = etat.places;      // parti avant le dernier choix
        if (!e) { enCours = false; return; }
        suite = e.intervalle || 5; message(e.erreurs.join(" · ")); if (e.pret && !prise) appliquer(e);
      } catch { message("Le serveur de la carte ne répond pas. Nouvel essai en cours."); }
      pied();
    }
    enCours = false; reveil = setTimeout(releve, suite * 1000);
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) releve(); });   // téléphone rallumé : tout de suite à jour

  // ---------- gestes ----------
  const doigts = new Map(); let appui = 0, bouge = 0, dernier = { t: 0, x: 0, y: 0 }, pince = 0, elan = [];
  const zoom = (f, x, y) => { const s = Math.min(Math.max(90, cam.base * 3), Math.max(cam.base, cam.s * f)), r = s / cam.s; cam.x = x - (x - cam.x) * r; cam.y = y - (y - cam.y) * r; cam.s = s; borner(); ajuste = false; vitesse = trajet = null; repeindre(); };
  const ici = (e) => { const r = cv.objets.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  // Élément sous le pointeur : son dessin et son socle entier d'abord, puis son étiquette
  function sous(x, y) {
    const l = noeuds.filter((n) => Math.abs(n.px - x) <= Math.max(24, n.t * cam.s) && y >= n.haut - 6 && y <= n.py + n.t * cam.s * ky + 4);
    const ecart = (n) => Math.hypot(n.px - x, (n.py + n.haut) / 2 - y);
    return l.sort((a, b) => ecart(a) - ecart(b))[0] || noeuds.find((n) => n.boite && x >= n.boite[0] && x <= n.boite[2] && y >= n.boite[1] && y <= n.boite[3]);
  }
  const o = cv.objets;
  o.addEventListener("pointerdown", (e) => { o.setPointerCapture(e.pointerId); doigts.set(e.pointerId, ici(e)); if (doigts.size === 1) { bouge = 0; vitesse = trajet = null; elan = []; const p = ici(e), n = sous(...p); clearTimeout(appui);
      // À la souris, un élément se glisse directement ; au doigt, il faut rester appuyé dessus, sinon la carte défile
      if (n && e.pointerType === "mouse" && !e.button) saisir(n, ...p);
      else if (n && e.pointerType !== "mouse") appui = setTimeout(() => { if (doigts.size === 1 && bouge < 8 && noeuds.includes(n)) { saisir(n, ...p); prise.appui = true; navigator.vibrate?.(15); } }, 450);
    } else { clearTimeout(appui); lacher(false); } pince = 0; });
  o.addEventListener("contextmenu", (e) => { if (doigts.size || prise) e.preventDefault(); });
  o.addEventListener("pointermove", (e) => { if (e.pointerType === "mouse" && !e.buttons && etat) o.style.cursor = sous(...ici(e)) ? "move" : liensSous(...ici(e), 9).length ? "pointer" : ""; });
  o.addEventListener("pointermove", (e) => {
    const av = doigts.get(e.pointerId); if (!av || !etat) return;
    const [x, y] = ici(e); doigts.set(e.pointerId, [x, y]); bouge += Math.hypot(x - av[0], y - av[1]);
    if (prise) { prise.ecran = [x, y]; if (bouge > 6) { prise.bouge = true; tenir(); } return; }
    if (doigts.size === 1) { if (bouge > 6) { cam.x += x - av[0]; cam.y += y - av[1]; borner(); ajuste = false; elan = [...elan.filter((p) => e.timeStamp - p[0] < 90), [e.timeStamp, x, y]]; repeindre(); } return; }
    const [p, q] = [...doigts.values()], d = Math.hypot(p[0] - q[0], p[1] - q[1]);
    cam.x += (x - av[0]) / 2; cam.y += (y - av[1]) / 2; elan = []; if (pince) zoom(d / pince, (p[0] + q[0]) / 2, (p[1] + q[1]) / 2); pince = d; bouge = 99;
  });
  const fin = (e) => {
    if (!doigts.delete(e.pointerId)) return; pince = 0; clearTimeout(appui);
    const n = etat && sous(...ici(e)), flux = etat && !n ? liensSous(...ici(e), e.pointerType === "mouse" ? 9 : 16).map(cleLien) : [];      // avant de lâcher : la carte se reconstruit, les éléments n'ont plus de place à l'écran jusqu'au prochain dessin
    if (prise) { const clic = !prise.bouge && !prise.appui; lacher(e.type === "pointerup"); if (!clic) return; }
    const p = elan.find((q) => e.timeStamp - q[0] < 90), q = elan.at(-1);
    if (e.type === "pointerup" && !doigts.size && p && q[0] - p[0] > 15 && !calme.matches) vitesse = { x: ((q[1] - p[1]) / (q[0] - p[0])) * 1000, y: ((q[2] - p[2]) / (q[0] - p[0])) * 1000 };
    if (e.type !== "pointerup" || bouge > 6 || doigts.size || !etat) return;
    const [x, y] = ici(e), t = performance.now();
    if (t - dernier.t < 320 && Math.hypot(x - dernier.x, y - dernier.y) < 30) { clearTimeout(attente); dernier.t = 0; zoom(cam.s > (grande ? LISIBLE : cam.base) * 1.4 ? (grande ? LISIBLE : cam.base) / cam.s : grande && cam.s < LISIBLE * 0.9 ? LISIBLE / cam.s : 1.8, x, y); return; }
    dernier = { t, x, y };
    clearTimeout(attente); attente = setTimeout(() => {
      autres = flux; choisir(n ? n.id : flux[0] || null);
      const [d, b] = couvert(), dx = Math.min(0, larg - d - 40 - x), dy = Math.min(0, haut - b - 40 - y);             // l'endroit touché reste visible à côté de la fiche
      if (!n && flux.length && (dx || dy)) { const c = { ...cam }; cam.x += dx; cam.y += dy; borner(); trajet = { x: cam.x, y: cam.y }; vitesse = null; ajuste = false; cam.x = c.x; cam.y = c.y; }
    }, 180);
  };
  o.addEventListener("pointerup", fin); o.addEventListener("pointercancel", fin);
  o.addEventListener("wheel", (e) => { e.preventDefault(); if (etat) zoom(Math.exp(-e.deltaY * 0.0015), ...ici(e)); }, { passive: false });
  o.addEventListener("keydown", (e) => {
    if (!etat) return; const d = { ArrowLeft: [40, 0], ArrowRight: [-40, 0], ArrowUp: [0, 40], ArrowDown: [0, -40] }[e.key];
    if (d) { cam.x += d[0]; cam.y += d[1]; borner(); vitesse = trajet = null; ajuste = false; repeindre(); } else if (e.key === "+" || e.key === "-") zoom(e.key === "+" ? 1.25 : 0.8, larg / 2, haut / 2); else return;
    e.preventDefault();
  });
  const viser = (e) => {
    const [a0, b0] = etendue(), r = cv.repere.getBoundingClientRect(), k = RL / (etendue()[2] - a0);
    cam.x = larg / 2 - ((e.clientX - r.left) / k + a0) * cam.s; cam.y = haut / 2 - ((e.clientY - r.top) / k + b0) * cam.s; vitesse = trajet = null; ajuste = false; borner(); repeindre();
  };
  cv.repere.addEventListener("pointerdown", (e) => { cv.repere.setPointerCapture(e.pointerId); viser(e); });
  cv.repere.addEventListener("pointermove", (e) => { if (cv.repere.hasPointerCapture(e.pointerId)) viser(e); });
  addEventListener("keydown", (e) => { if (e.key === "Escape") { if (!$("liste").hidden) { ouvrirListe(false); $("b-liste").focus(); } else if (etat) choisir(null); } });
  $("b-liste").onclick = () => ouvrirListe($("liste").hidden);
  $("b-fermer").onclick = () => choisir(null);
  $("b-vue").onclick = () => { if (etat) { construire(true); cadrer(); choisir(null); } };
  $("cherche").oninput = () => etat && liste();

  document.body.classList.toggle("integre", /[?&]integre\b/.test(location.search));      // affichée dans une appli qui a déjà son titre
  $("demo").hidden = !enExemple;
  const oeil = new ResizeObserver(taille); oeil.observe($("scene")); taille();
  releve(); setInterval(pied, 5000); requestAnimationFrame(boucle);
}
