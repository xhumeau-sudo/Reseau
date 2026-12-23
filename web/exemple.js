// Réseau d'exemple (adresse ?exemple) : appareils et chiffres inventés, pour voir la carte sans être branché.
const exemple = (() => {
  const NOMS = [
    ["PC du bureau", "cable"], ["Décodeur TV", "cable"], ["Console", "cable"], ["Compteur Linky", "wifi"],
    ["Téléphone 1", "wifi"], ["Téléphone 2", "wifi"], ["Téléphone 3", "wifi"], ["Tablette", "wifi"], ["PC portable", "wifi"],
    ["Enceinte cuisine", "wifi"], ["Aspirateur robot", "wifi"], ["Lampe table", "wifi"], ["Lampe entrée", "wifi"],
    ["Lampe canapé", "wifi"], ["Prise coffre", "wifi"], ["Caméra jardin", "wifi"], ["Caméra garage", "wifi"],
    ["Imprimante", "wifi"], ["Montre", "wifi", 0], ["Ancien téléphone", "wifi", 0], ["Téléphone d'un ami", "invite"]];
  const BASE = { "PC du bureau": 9e5, "Décodeur TV": 8e5, "Téléphone 1": 1.2e5, "PC portable": 3e5, "Caméra jardin": 4e3, "Téléphone d'un ami": 4e4 };
  const SERVICES = [["Maison", "maison", 2], ["Vidéos", "film", 1], ["Jellyfin", "jellyfin", 1], ["Quiz", "quiz", 0], ["Surveillance", "surveillance", 0],
    ["Recherche", "recherche", 0], ["Caméras", "camera", 1], ["Administration", "reglages", 0, false]];
  const v = {};
  const va = (cle, base) => { v[cle] = Math.min(6, Math.max(0.15, (v[cle] || 1) * (0.72 + Math.random() * 0.6))); return base * v[cle]; };
  return () => {
    const appareils = NOMS.map(([nom, lien, actif = 1], i) => ({
      id: "x" + i, nom, lien, actif: !!actif, ip: "192.0.2." + (20 + i), type: "", icone: "", vu: "",
      down: actif ? va(nom + "d", BASE[nom] || 160) : null,
      up: actif ? va(nom + "u", nom.startsWith("Caméra") ? 1.6e5 : (BASE[nom] || 900) / 12) : null,
      services: nom === "Décodeur TV" ? ["Jellyfin"] : nom === "Téléphone 1" ? ["Maison"] : undefined }));
    const somme = (k) => appareils.reduce((s, a) => s + (a[k] || 0), 0);
    return { pret: true, heure: Date.now() / 1000, intervalle: 2, titre: "Réseau en direct", source: "exemple", liste_ok: true, erreurs: [],
      internet: { enligne: true, latence: 9, modele: "Livebox", down: somme("down") + va("nd", 4e4), up: somme("up") / 2 },
      nas: { nom: "NAS", ip: "192.0.2.10", cpu: Math.round(va("cpu", 14)), ram: 46, down: va("nd2", 3e5), up: va("nu", 1.1e6),
        disques: [{ nom: "sata1", lecture: va("l1", 6e6), ecriture: va("e1", 1.5e6) }, { nom: "sata2", lecture: va("l2", 5e6), ecriture: va("e2", 1.5e6) }],
        services: SERVICES.map(([nom, icone, connexions, ok = true]) => ({ nom, icone, ok, connexions, port: 0 })) },
      appareils };
  };
})();
