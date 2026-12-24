// Réseau d'exemple (adresse ?exemple) : appareils et chiffres inventés, pour voir la carte sans être branché.
const exemple = (() => {
  const B = "livebox";
  // nom, dessin, lien, parent, octets/s descendants, montants, présent
  const LISTE = [
    ["Switch", "switch", "cable", B, 9e5, 1.2e6], ["PC du bureau", "bureau", "cable", "Switch", 9e5, 7e4], ["Répéteur étage", "repeteur", "cable", "Switch", 5e5, 2e5],
    ["Décodeur TV", "decodeur", "cable", B, 8e5, 6e4], ["Compteur électrique", "compteur", "wifi", B, 300, 40], ["Téléphone 1", "telephone", "wifi", B, 1.2e5, 1e4],
    ["Tablette", "tablette", "wifi", B, 6e5, 9e3], ["Enceinte cuisine", "enceinte", "wifi", B, 1500, 2e3], ["Télévision", "tele", "wifi", B, 3e4, 4e3],
    ["Lampe table", "ampoule", "wifi", B, 160, 80], ["Lampe entrée", "ampoule", "wifi", B, 160, 80], ["Prise chauffage", "prise", "wifi", B, 400, 300],
    ["Caméra jardin", "camera", "wifi", B, 4e3, 1.6e5], ["Boîtier volets", "maison", "wifi", B, 300, 120], ["Téléphone d'un ami", "telephone", "invite", B, 4e4, 3e3],
    ["Téléphone 2", "telephone", "wifi", "Répéteur étage", 2e4, 1e3], ["PC portable", "ordinateur", "wifi", "Répéteur étage", 3e5, 3e5], ["Aspirateur robot", "aspirateur", "wifi", "Répéteur étage", 20, 20],
    ["Caméra garage", "camera", "wifi", "Répéteur étage", 4e3, 1.4e5], ["Imprimante", "imprimante", "wifi", "Répéteur étage", 160, 80],
    ["Montre", "montre", "wifi", B, 0, 0, false], ["Ancien téléphone", "telephone", "wifi", "Répéteur étage", 0, 0, false]];
  const SERVICES = [["Maison", "maison"], ["Vidéos", "film"], ["Jellyfin", "jellyfin"], ["Quiz", "quiz"], ["Surveillance", "surveillance"], ["Radarr", "radarr"], ["Sonarr", "sonarr"],
    ["Recherche", "recherche"], ["Caméras", "camera"], ["Administration", "reglages", false]];
  const v = {};
  const va = (cle, base) => { v[cle] = Math.min(4, Math.max(0.2, (v[cle] || 1) * (0.72 + Math.random() * 0.6))); return base * v[cle]; };
  const debut = Date.now() / 1000, total = Object.fromEntries(LISTE.filter((l) => l[6] !== false).map(([nom, , , , d, u]) => [nom, [d * 30000, u * 30000]]));
  const f = () => {
    const t = Date.now() / 1000;
    const appareils = LISTE.map(([nom, icone, lien, parent, d, u, actif = true], i) => ({ id: nom, nom, icone, lien, parent, actif, bande: lien === "wifi" ? "5 GHz" : "",
      suppose: nom === "Switch" || parent === "Switch", deduit: nom === "Switch", ip: "192.0.2." + (20 + i), vu: "", infos: [], releve_lent: parent === "Répéteur étage",
      allume: icone === "ampoule" ? nom === "Lampe table" : icone === "prise" ? true : null, genre: icone === "ampoule" ? "lampe" : icone,
      commandes: icone === "ampoule" || icone === "prise" ? ["allumer", "couper"] : icone === "aspirateur" ? ["demarrer", "base"] : [], valeur: icone === "compteur" ? Math.round(va("va", 600)) + " VA" : icone === "prise" ? "43 W" : "", down: actif ? va(nom + "d", d) : null, up: actif ? va(nom + "u", u) : null, mesure: t }));
    appareils.push({ id: "volets", nom: "4 volets", icone: "volet", lien: "radio", parent: "Boîtier volets", actif: true, suppose: false, deduit: true, ip: "", vu: "", bande: "",
      infos: [["Salon", "ouvert"], ["Cuisine", "ouvert à 40 %"], ["Chambre 1", "fermé"], ["Chambre 2", "fermé"]], valeur: "", down: null, up: null, mesure: null,
      volets: [["Salon", "ouvert"], ["Cuisine", "ouvert à 40 %"], ["Chambre 1", "fermé"], ["Chambre 2", "fermé"]].map(([nom, e]) => ({ id: "v" + nom, nom, etat: e + " (supposé)", commandes: ["ouvrir", "fermer", "stop"] })) });
    const somme = (k, f) => appareils.filter(f).reduce((s, a) => s + (a[k] || 0), 0), wifi = (a) => a.lien !== "cable" && a.parent === B, seul = (a) => !a.deduit && a.icone !== "repeteur";
    return { pret: true, heure: t, debits_a: t, intervalle: 2, titre: "Réseau en direct", erreurs: [],
      internet: { enligne: true, latence: 9, modele: "Livebox", down: somme("down", seul), up: somme("up", seul), mesure: t },
      wifi: { down: somme("down", wifi), up: somme("up", wifi), mesure: t },
      memoire: true, jour: total, places: f.places, nouveaux: exemple.connu ? {} : { "Téléphone d'un ami": debut },
      nas: { id: "nas", histoire: "nas", nom: "NAS", ip: "192.0.2.10", parent: "Switch", suppose: true, down: va("nd", 3e5), up: va("nu", 1.1e6), mesure: t,
        charge: { cpu: Math.round(va("cpu", 14)), mem: 46, utilise: 4.6 * 2 ** 30, total: 10 * 2 ** 30, mesure: t }, processus: [{ nom: "Indexation", cpu: va("ix", 3), mem: 210 * 2 ** 20 }, { nom: "Sauvegarde", cpu: va("sv", 1.2), mem: 90 * 2 ** 20 }],
        infos: [["Processeur", Math.round(v.cpu * 14) + " %"], ["Mémoire", "46 %"], ["Température", "36 °C"]],
        disques: [1, 2].map((i) => ({ id: "d" + i, nom: "Disque " + i, lecture: va("l" + i, 4e6), ecriture: va("e" + i, 1.5e6), infos: [["État", "bon"]] })),
        services: SERVICES.map(([nom, icone, ok = true], i) => ({ nom, icone, ok, port: 8000 + i, conteneurs: [], histoire: "s:" + nom, down: ok ? va("x" + nom, 9e4 / (i + 1)) : null, up: ok ? va("y" + nom, 4e5 / (i + 1)) : null, cpu: ok ? va("c" + nom, 5 / (i + 1)) : null, mem: ok ? (900 / (1 + (i * 3) % 7)) * 2 ** 20 : null })),
        connexions: [["Jellyfin", "Télévision", 2], ["Jellyfin", "internet", 1], ["Maison", "Téléphone 1", 3], ["Maison", "Tablette", 1], ["Vidéos", "internet", 4]].map(([s, a, k]) => ({ service: "s:" + s, avec: a, nombre: k })) },
      appareils };
  };
  f.places = {};
  f.historique = (id) => {                                          // une journée inventée, avec une absence et un trou
    const t = Date.now() / 1000, [d, u] = total[id]?.map((x) => x / 30000) || [2e6, 4e5], points = [];
    for (let i = 287; i >= 0; i--) {
      if (i > 200 && i < 216) continue; const la = i > 160 || i < 90, onde = Math.max(0.05, Math.sin(i / 17) + Math.sin(i / 5.3) * 0.5);
      points.push([t - i * 300, 300, la, la ? d * 300 * onde : null, la ? u * 300 * onde : null]);
    }
    const jour = (k) => new Date(Date.now() - k * 864e5).toLocaleDateString("sv");
    return { heure: t, pas: 300, aujourdhui: jour(0), debut: jour(20), points, jours: [0, 1, 2, 3, 4, 5, 6].map((k) => [jour(k), d * 3e4 * (1 + k % 3), u * 3e4, 40000 + k * 3000, 0]) };
  };
  f.charge = (id) => {
    const t = Date.now() / 1000, points = [];
    for (let i = 287; i >= 0; i--) if (i < 200 || i > 215) { const o = Math.max(0.1, 1 + Math.sin(i / 17) * 0.5 + Math.sin(i / 5.3) * 0.4); points.push([t - i * 300, 300, id === "nas" ? 14 * o : 2 * o, id === "nas" ? 44 + 3 * o : (300 + 20 * o) * 2 ** 20]); }
    return { heure: t, points };
  };
  return f;
})();
