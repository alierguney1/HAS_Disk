/* Ayaklı Posta: telefondaki mektup çantası ve kutuyla eşitleme / the phone's mailbag and box sync.
   DOM'a dokunmaz; index.html ve posta.html ortak kullanır. */
(function () {
  "use strict";
  const KEY = "has-posta", GUN = 86400;
  let bellek = null; // localStorage'a yazılamayan durum / state that could not be saved
  let kuyruk = Promise.resolve(); // eşitlemeler sırayla / one sync at a time

  const simdi = () => Math.floor(Date.now() / 1000);
  const dizi = x => Array.isArray(x) ? x : [];
  const mektupMu = m => !!m && typeof m.tarih === "number" &&
    ["kimlik", "kime", "kimden", "yer", "metin", "kutu", "yanit"].every(a => typeof m[a] === "string");

  function yukle() {
    let d = bellek;
    if (!d) try { d = JSON.parse(localStorage.getItem(KEY)); } catch (e) { d = null; }
    d = d && d.v === 1 ? d : {};
    return {
      v: 1,
      kurye: d.kurye === true,
      benim: dizi(d.benim).filter(b => b && mektupMu(b.mektup) && typeof b.anahtar === "string"),
      tasinan: dizi(d.tasinan).filter(mektupMu),
      silinen: dizi(d.silinen).filter(Array.isArray),
      kutular: d.kutular && typeof d.kutular === "object" ? d.kutular : {},
      teslim: Number(d.teslim) || 0,
    };
  }

  function buda(d) {
    const sinir = simdi() - 30 * GUN, yarin = simdi() + GUN;
    const silik = new Set(d.silinen.map(s => s[0]));
    const taze = m => m.tarih >= sinir && !silik.has(m.kimlik);
    const sira = m => m.tarih > yarin ? 0 : m.tarih; // ileri tarihli, en eski sayılır / future dates sort last
    d.benim = d.benim.filter(b => taze(b.mektup));
    d.tasinan = d.kurye ? d.tasinan.filter(taze).sort((a, b) => sira(b) - sira(a)).slice(0, 2000) : [];
    d.silinen = d.silinen.slice(-1000);
  }

  const kotaMi = e => !!e && (e.name === "QuotaExceededError" || e.name === "NS_ERROR_DOM_QUOTA_REACHED" || e.code === 22);

  function kaydet(d) {
    buda(d);
    for (;;) {
      try { localStorage.setItem(KEY, JSON.stringify(d)); bellek = null; return true; }
      catch (e) {
        if (kotaMi(e) && d.tasinan.length) { d.tasinan = d.tasinan.slice(0, d.tasinan.length >> 1); continue; }
        bellek = d;
        return false;
      }
    }
  }

  // Oku-değiştir-yaz tek adımda: iki sekme açık olabilir / load-modify-save in one synchronous step
  function degistir(fn) {
    const d = yukle();
    fn(d);
    kaydet(d);
    return d;
  }

  // Gizli sekmede ya da Wi-Fi giriş penceresinde false olabilir
  function kalici() {
    if (bellek) return false;
    try {
      localStorage.setItem(KEY + "-deneme", "1");
      localStorage.removeItem(KEY + "-deneme");
      return true;
    } catch (e) {
      try { return kotaMi(e) && localStorage.getItem(KEY) !== null; } catch (x) { return false; }
    }
  }

  async function istek(yol, govde) {
    const ayar = govde === undefined ? { cache: "no-store" }
      : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(govde) };
    const dur = window.AbortController ? new AbortController() : null;
    if (dur) ayar.signal = dur.signal;
    const sure = setTimeout(() => { if (dur) dur.abort(); }, 20000);
    let durum = 0, j = null;
    try {
      const r = await fetch("/posta/api/" + yol, ayar);
      durum = r.status;
      j = await r.json();
      if (r.ok && j) return j;
    } catch (e) { /* aşağıda ele alınır / handled below */ }
    finally { clearTimeout(sure); }
    const hata = new Error(j && typeof j.hata === "string" ? j.hata
      : "Kutuya ulaşılamadı. Wi-Fi bağlantını kontrol edip tekrar dene.");
    hata.durum = durum;
    throw hata;
  }

  function sirayla(is) {
    const sonuc = kuyruk.then(is);
    kuyruk = sonuc.catch(() => {});
    return sonuc;
  }

  const kimlikleri = d => new Set([].concat(
    d.benim.map(b => b.mektup.kimlik), d.tasinan.map(m => m.kimlik), d.silinen.map(s => s[0])));

  async function calis() {
    const ozet = await istek("ozet");
    const kutuda = new Set(ozet.kimlikler);

    let d = degistir(d => {
      d.kutular[ozet.kutu] = { ad: ozet.ad, son: simdi() };
      const bilinen = new Set(d.silinen.map(s => s[0]));
      // Başa eklenir: kendi sildiklerimiz sınırda en son düşer / our own tombstones are trimmed last
      d.silinen = ozet.silinenler.filter(s => !bilinen.has(s[0])).concat(d.silinen);
    });

    // Kutu, silme haberini yalnızca mektup elindeyse kabul eder
    const silinecek = d.silinen.filter(s => kutuda.has(s[0]));
    const silik = new Set(d.silinen.map(s => s[0]));
    const verilecek = d.benim.map(b => b.mektup).concat(d.tasinan)
      .filter(m => !kutuda.has(m.kimlik) && !silik.has(m.kimlik));
    let verilen = 0, alinan = 0;
    try {
      for (let i = 0; i < silinecek.length; i += 100) await istek("ver", { silinenler: silinecek.slice(i, i + 100) });
      for (let i = 0; i < verilecek.length; i += 50) {
        const c = await istek("ver", { mektuplar: verilecek.slice(i, i + 50) });
        verilen += c.yeni;
        degistir(d => { d.teslim += c.yeni; });
      }
    } catch (e) { if (e.durum !== 429) throw e; } // kutunun saatlik sınırı: almaya devam

    d = yukle();
    if (d.kurye) {
      const bende = kimlikleri(d);
      const eksik = ozet.kimlikler.slice(0, 2000).filter(k => !bende.has(k));
      for (let i = 0; i < eksik.length; i += 200) {
        const c = await istek("al", { kimlikler: eksik.slice(i, i + 200) });
        let gelen = [];
        const son = degistir(d => {
          if (!d.kurye) return; // beklerken kapatılmış olabilir
          const bende = kimlikleri(d);
          gelen = c.mektuplar.filter(m => mektupMu(m) && !bende.has(m.kimlik));
          d.tasinan = d.tasinan.concat(gelen);
        });
        const kalan = new Set(son.tasinan.map(m => m.kimlik));
        alinan += gelen.filter(m => kalan.has(m.kimlik)).length;
      }
    }
    return { verilen, alinan, ad: ozet.ad };
  }

  window.Posta = {
    yukle, kaydet, degistir, kalici, istek,
    esitle: () => sirayla(calis),
    ekle: (mektup, anahtar) => degistir(d => { d.benim.push({ mektup, anahtar }); }),
    // Kapatınca başkalarının mektupları silinir (buda)
    kurye: acik => degistir(d => { d.kurye = !!acik; }),
    // Silme haberi hemen saklanır; bu kutuya da devam eden eşitlemeden sonra gönderilir
    geriAl(kimlik) {
      let cift = null;
      degistir(d => {
        const b = d.benim.find(b => b.mektup.kimlik === kimlik);
        if (b) d.silinen.push(cift = [kimlik, b.anahtar]);
      });
      if (!cift) return Promise.resolve();
      return sirayla(() => istek("ver", { silinenler: [cift] }));
    },
  };
})();
