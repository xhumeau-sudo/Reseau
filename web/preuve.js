// HMAC-SHA256 : prouve que le code saisi est le bon sans l'envoyer. crypto.subtle n'existe pas en http, d'où ce calcul ici.
const preuve = (() => {
  const premiers = []; for (let n = 2; premiers.length < 64; n++) if (premiers.every((p) => n % p)) premiers.push(n);
  const frac = (x) => ((x - Math.floor(x)) * 2 ** 32) | 0, H = premiers.slice(0, 8).map((p) => frac(Math.sqrt(p))), K = premiers.map((p) => frac(Math.cbrt(p)));
  const rot = (x, n) => (x >>> n) | (x << (32 - n));
  function sha256(o) {
    const n = o.length, t = new Uint8Array(((n + 72) >> 6) << 6), v = new DataView(t.buffer), h = [...H], w = new Int32Array(64);
    t.set(o); t[n] = 128; v.setUint32(t.length - 4, n * 8);
    for (let i = 0; i < t.length; i += 64) {
      for (let j = 0; j < 64; j++) {
        if (j < 16) { w[j] = v.getInt32(i + j * 4); continue; }
        const a = w[j - 15], b = w[j - 2];
        w[j] = w[j - 16] + (rot(a, 7) ^ rot(a, 18) ^ (a >>> 3)) + w[j - 7] + (rot(b, 17) ^ rot(b, 19) ^ (b >>> 10));
      }
      let [a, b, c, d, e, f, g, k] = h;
      for (let j = 0; j < 64; j++) {
        const x = (k + (rot(e, 6) ^ rot(e, 11) ^ rot(e, 25)) + ((e & f) ^ (~e & g)) + K[j] + w[j]) | 0;
        const y = ((rot(a, 2) ^ rot(a, 13) ^ rot(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) | 0;
        k = g; g = f; f = e; e = (d + x) | 0; d = c; c = b; b = a; a = (x + y) | 0;
      }
      [a, b, c, d, e, f, g, k].forEach((x, j) => { h[j] = (h[j] + x) | 0; });
    }
    const r = new DataView(new ArrayBuffer(32)); h.forEach((x, j) => r.setInt32(j * 4, x)); return new Uint8Array(r.buffer);
  }
  return (code, defi) => {
    const enc = new TextEncoder(); let c = enc.encode(code); if (c.length > 64) c = sha256(c);
    const cle = new Uint8Array(64); cle.set(c);
    const avec = (m, suite) => sha256(new Uint8Array([...cle.map((x) => x ^ m), ...suite]));
    return [...avec(0x5c, avec(0x36, enc.encode(defi)))].map((x) => x.toString(16).padStart(2, "0")).join("");
  };
})();
if (typeof module !== "undefined") module.exports = preuve;
