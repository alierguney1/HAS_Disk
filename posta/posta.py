#!/usr/bin/env python3
# Ayaklı Posta: telefonların mahalleler arasında taşıdığı açık mektupları saklayan kutu servisi.
# Walking Mail: the box service that holds the open letters phones carry between neighbourhoods.
#
# Kullanım / usage:  posta.py sun | liste [isim] | sil <kimlik> | temizle   [--db dosya]
# Ortam / environment:  STATE_DIRECTORY  POSTA_AD  POSTA_PORT=8097
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import unicodedata
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

KAPASITE = 5000
OMUR = 30 * 86400
TARIH_ALT, TARIH_UST = 1767225600, 4102444800
EN_BUYUK_GOVDE = 512 * 1024
SILINEN_SINIRI = 5000
YAZ_SINIRI, YAZ_PENCERE = 10, 600
VER_SINIRI, VER_PENCERE = 3000, 3600
SINIR_KAYDI = 1000  # hız sınırı tablosundaki en çok IP / most IPs a rate-limit table remembers
simdi, saat = time.time, time.monotonic

# kimlik bu sırayla hesaplanır / kimlik is computed in this order
ALANLAR = ("kime", "kimden", "yer", "metin", "tarih", "kutu", "yanit", "kilit")
SINIRLAR = {"kime": (2, 60), "kimden": (2, 60), "yer": (0, 60), "metin": (1, 500), "kutu": (0, 60)}
ADLAR = {"kime": "Alıcı adı", "kimden": "Gönderen adı", "yer": "Mahalle", "metin": "Mektup"}
KIMLIK = re.compile(r"[A-Za-z0-9_-]{22}")
KILIT = re.compile(r"[0-9a-f]{32}")
ANAHTAR = re.compile(r"[A-Za-z0-9_-]{1,64}")
VEKIL = re.compile(r"[\ud800-\udfff]")
YONLU = set("\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")

SEMA = """
CREATE TABLE IF NOT EXISTS mektup(sira INTEGER PRIMARY KEY, kimlik TEXT NOT NULL UNIQUE,
  kime TEXT, kimden TEXT, yer TEXT, metin TEXT, tarih INTEGER, kutu TEXT, yanit TEXT, kilit TEXT,
  aranan TEXT, kaynak TEXT);
CREATE INDEX IF NOT EXISTS mektup_kaynak ON mektup(kaynak);
CREATE INDEX IF NOT EXISTS mektup_yanit ON mektup(yanit);
CREATE TABLE IF NOT EXISTS silinen(kimlik TEXT PRIMARY KEY, anahtar TEXT);
CREATE TABLE IF NOT EXISTS ayar(ad TEXT PRIMARY KEY, deger TEXT);
"""


def temiz(s, cok_satir=False):
    s = s.replace("\r\n", "\n")
    s = "".join(c for c in s if (c == "\n" and cok_satir)
                or (c not in YONLU and unicodedata.category(c) not in ("Cc", "Cs", "Co")))
    # Silmeden SONRA normalize et, yoksa ikinci temizlik sonucu değiştirebilir.
    # Normalise AFTER dropping characters, otherwise a second pass could change the result.
    s = unicodedata.normalize("NFC", s)
    s = re.sub(r"\n{3,}", "\n\n", s) if cok_satir else re.sub(r"\s+", " ", s)
    return s.strip()


def katla(s):
    """Arama için Türkçe duyarsız biçim / Turkish-insensitive form used for search."""
    s = unicodedata.normalize("NFD", s.translate(str.maketrans("İIı", "iii")).lower())
    return " ".join("".join(c if c.isalnum() else " " for c in s
                            if not unicodedata.category(c).startswith("M")).split())


def kilit_hesapla(anahtar):
    return hashlib.sha256(anahtar.encode()).hexdigest()[:32]


def kimlik_hesapla(m):
    ham = json.dumps([1] + [m[a] for a in ALANLAR], ensure_ascii=False, separators=(",", ":"))
    return base64.urlsafe_b64encode(hashlib.sha256(ham.encode()).digest()).decode()[:22]


def gecerli(m):
    """Telefondan gelen mektup güvenilmezdir / a letter brought by a phone is untrusted."""
    if type(m) is not dict or set(m) != {"kimlik", *ALANLAR}:
        return False
    for alan, (alt, ust) in SINIRLAR.items():
        v = m[alan]
        if type(v) is not str or not alt <= len(v) <= ust or temiz(v, alan == "metin") != v:
            return False
    return (type(m["tarih"]) is int and TARIH_ALT <= m["tarih"] <= TARIH_UST
            and type(m["yanit"]) is str and (not m["yanit"] or bool(KIMLIK.fullmatch(m["yanit"])))
            and type(m["kilit"]) is str and bool(KILIT.fullmatch(m["kilit"]))
            and m["kimlik"] == kimlik_hesapla(m))


def mektup(satir):
    return {a: satir[a] for a in ("kimlik", *ALANLAR)}


class Depo:
    """Tek bağlantı, tek kilit / one connection, one lock."""

    def __init__(self, yol):
        self.lock = threading.Lock()
        self.db = sqlite3.connect(yol, timeout=10, isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        # Elektrik kesintisi olağan; silinen mektuplar diskte kalmasın.
        # Power cuts are normal; deleted letters should not linger on disk.
        for ayar in ("journal_mode=WAL", "synchronous=FULL", "secure_delete=ON"):
            self.db.execute("PRAGMA " + ayar)
        self.db.executescript(SEMA)
        with self.islem() as db:
            db.execute("INSERT OR IGNORE INTO ayar VALUES('kutu',?),('tuz',?)",
                       (secrets.token_hex(4), secrets.token_hex(16)))
        ayarlar = dict(self.oku("SELECT ad, deger FROM ayar"))
        self.kutu, self.tuz = ayarlar["kutu"], ayarlar["tuz"].encode()

    @contextmanager
    def islem(self):
        """Yazma işlemi: ya hepsi ya hiçbiri / a write transaction: all or nothing."""
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                # Kutunun saati geriyse hiçbir şey eskimez / a slow box clock expires nothing
                self.db.execute("DELETE FROM mektup WHERE tarih < ?", (int(simdi()) - OMUR,))
                yield self.db
                self.db.execute("COMMIT")
            finally:
                if self.db.in_transaction:
                    self.db.execute("ROLLBACK")

    def oku(self, sql, degerler=()):
        with self.lock:
            return self.db.execute(sql, degerler).fetchall()

    def bul(self, isim=None):
        """En son gelen önce / newest arrival first. isim=None: hepsi / all."""
        satirlar = self.oku("SELECT * FROM mektup ORDER BY sira DESC")
        if isim is None:
            return satirlar
        kelimeler = katla(isim).split()
        return [s for s in satirlar if kelimeler and any(
            all(any(p.startswith(k) for p in ad.split()) for k in kelimeler)
            for ad in s["aranan"].split("\n"))]

    def _koy(self, db, m, kaynak):
        sutunlar = ("kimlik", *ALANLAR, "aranan", "kaynak")
        degerler = [m["kimlik"], *(m[a] for a in ALANLAR),
                    katla(m["kime"]) + "\n" + katla(m["kimden"]), kaynak]
        db.execute("INSERT INTO mektup(%s) VALUES(%s)"
                   % (",".join(sutunlar), ",".join("?" * len(sutunlar))), degerler)

    def _buda(self, db):
        # Yer açarken en çok mektup getirenin en eskisi gider: kutuyu dolduran yalnız kendininkini iter.
        # Eviction takes the oldest letter of the biggest source: a flooder only pushes out their own.
        fazla = db.execute("SELECT COUNT(*) FROM mektup").fetchone()[0] - KAPASITE
        for _ in range(fazla):
            db.execute("DELETE FROM mektup WHERE sira = (SELECT MIN(sira) FROM mektup WHERE kaynak = "
                       "(SELECT kaynak FROM mektup GROUP BY kaynak ORDER BY COUNT(*) DESC, MIN(sira) LIMIT 1))")
        db.execute("DELETE FROM silinen WHERE rowid NOT IN "
                   "(SELECT rowid FROM silinen ORDER BY rowid DESC LIMIT ?)", (SILINEN_SINIRI,))

    def yaz(self, m, kaynak):
        with self.islem() as db:
            self._koy(db, m, kaynak)
            self._buda(db)

    def ver(self, mektuplar, taslar, kaynak):
        """Bir telefonun getirdikleri, tek işlemde (SD kart yavaş) / one transaction, SD cards are slow."""
        say = {"yeni": 0, "zaten": 0, "red": 0, "silindi": 0}
        with self.islem() as db:
            for m in mektuplar:
                if m is None or db.execute("SELECT 1 FROM silinen WHERE kimlik=?", (m["kimlik"],)).fetchone():
                    say["red"] += 1
                elif db.execute("SELECT 1 FROM mektup WHERE kimlik=?", (m["kimlik"],)).fetchone():
                    say["zaten"] += 1
                elif m["tarih"] < int(simdi()) - OMUR:
                    say["red"] += 1
                else:
                    self._koy(db, m, kaynak)
                    say["yeni"] += 1
            for kimlik, anahtar in taslar:
                satir = db.execute("SELECT kilit FROM mektup WHERE kimlik=?", (kimlik,)).fetchone()
                if satir and satir["kilit"] == kilit_hesapla(anahtar):
                    db.execute("DELETE FROM mektup WHERE kimlik=?", (kimlik,))
                    db.execute("INSERT INTO silinen VALUES(?,?)", (kimlik, anahtar))
                    say["silindi"] += 1
            self._buda(db)
        return say

    def sil(self, kimlik=None):
        """Kutu sahibi siler ve engeller; kimlik=None: hepsi / owner deletes and blocks; None: all."""
        kosul, degerler = ("", ()) if kimlik is None else (" WHERE kimlik=?", (kimlik,))
        with self.islem() as db:
            db.execute("INSERT OR IGNORE INTO silinen SELECT kimlik, NULL FROM mektup%s ORDER BY sira"
                       % kosul, degerler)
            n = db.execute("DELETE FROM mektup" + kosul, degerler).rowcount
            self._buda(db)
        return n


class Sinir:
    """IP başına sabit pencereli sayaç, belleği sınırlı / per-IP fixed window counter, bounded memory."""

    def __init__(self):
        self.lock, self.kayit = threading.Lock(), {}

    def kullan(self, ip, n, sinir, pencere):
        with self.lock:
            an = saat()
            k = self.kayit.get(ip)
            if k is None or an - k[0] >= pencere:
                self.kayit.pop(ip, None)
                if len(self.kayit) >= SINIR_KAYDI:
                    self.kayit = {i: v for i, v in self.kayit.items() if an - v[0] < pencere}
                if len(self.kayit) >= SINIR_KAYDI:
                    del self.kayit[next(iter(self.kayit))]
                k = self.kayit[ip] = [an, 0]
            if k[1] >= sinir:
                return False
            k[1] += n
            return True


class Hata(Exception):
    def __init__(self, kod, mesaj):
        super().__init__(kod, mesaj)


def _sabit_yok(_):
    raise ValueError("NaN")


def _liste(veri, alan, en_cok):
    v = veri.get(alan)
    if type(v) is not list or len(v) > en_cok:
        raise Hata(400, "Geçersiz istek.")
    return v


def _kimlikler(veri, en_cok):
    v = _liste(veri, "kimlikler", en_cok)
    if not all(type(k) is str and KIMLIK.fullmatch(k) for k in v):
        raise Hata(400, "Geçersiz mektup kimliği.")
    return v


# İstek günlüğü yok: isimler kişisel veri / no request log: names are personal data
class Istek(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 30  # yavaş istemci iş parçacığını tutamasın / a slow client cannot pin a thread

    def log_message(self, *_):
        pass

    def version_string(self):
        return "posta"

    def do_GET(self):
        if self.headers.get("Content-Length") or self.headers.get("Transfer-Encoding"):
            self.close_connection = True  # okunmayan gövde sonraki isteği bozar / unread body
        self._calistir(self._get)

    def do_POST(self):
        self._calistir(self._post)

    def _calistir(self, is_):
        try:
            kod, veri = is_()
        except Hata as h:
            kod, veri = h.args[0], {"hata": h.args[1]}
        except OSError:
            raise
        except Exception as e:
            print("posta:", type(e).__name__, e if isinstance(e, sqlite3.Error) else "", file=sys.stderr)
            kod, veri = 500, {"hata": "Kutuda bir sorun oluştu. Biraz sonra yeniden dene."}
        govde = json.dumps(veri, ensure_ascii=False).encode()
        self.send_response(kod)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(govde)))
        self.send_header("Cache-Control", "no-store")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(govde)

    def _govde(self):
        uzunluk = set(self.headers.get_all("Content-Length") or ["0"])
        deger = uzunluk.pop()
        if uzunluk or "Transfer-Encoding" in self.headers or not re.fullmatch(r"[0-9]{1,12}", deger):
            self.close_connection = True
            raise Hata(400, "Geçersiz istek.")
        n = int(deger)
        if n > EN_BUYUK_GOVDE:
            self.close_connection = True
            # Yanıt bağlantı sıfırlanmadan ulaşsın / drain some so the client gets the answer, not a reset
            kalan = min(n, 4 * EN_BUYUK_GOVDE)
            while kalan > 0 and (parca := self.rfile.read(min(kalan, 65536))):
                kalan -= len(parca)
            raise Hata(413, "İstek çok büyük.")
        ham = self.rfile.read(n)
        if len(ham) < n:
            self.close_connection = True
            raise Hata(400, "İstek yarım kaldı.")
        return ham

    def _post(self):
        ham = self._govde()  # önce oku ki bağlantı açık kalabilsin / read first so keep-alive survives
        isleyici = {"/posta/api/yaz": self._yaz, "/posta/api/al": self._al,
                    "/posta/api/ver": self._ver, "/posta/api/yanitlar": self._yanitlar}.get(self.path)
        if not isleyici:
            raise Hata(404, "Böyle bir adres yok.")
        if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
            raise Hata(415, "İstek JSON olmalı.")
        try:
            veri = json.loads(ham.decode("utf-8"), parse_constant=_sabit_yok)
        except (ValueError, RecursionError):
            raise Hata(400, "Geçersiz istek.") from None
        if type(veri) is not dict:
            raise Hata(400, "Geçersiz istek.")
        return isleyici(veri)

    def _get(self):
        yol, _, sorgu = self.path.partition("?")
        depo = self.server.depo
        ortak = {"kutu": depo.kutu, "ad": self.server.ad}
        if yol == "/posta/api/durum":
            return 200, {"surum": 1, **ortak, "mektup": depo.oku("SELECT COUNT(*) FROM mektup")[0][0]}
        if yol == "/posta/api/ozet":
            idler = depo.oku("SELECT kimlik FROM mektup ORDER BY sira DESC")
            # anahtarı olmayan silme kutu sahibinindir, dışarı verilmez / owner blocks stay local
            taslar = depo.oku("SELECT kimlik, anahtar FROM silinen WHERE anahtar IS NOT NULL")
            return 200, {**ortak, "kimlikler": [s[0] for s in idler],
                         "silinenler": [list(s) for s in taslar]}
        if yol == "/posta/api/ara":
            q = parse_qs(sorgu).get("q", [""])[0].strip()
            if not 2 <= len(q) <= 100:
                raise Hata(400, "Aramak için en az 2 harf yaz.")
            bulunan = depo.bul(q)
            return 200, {"mektuplar": [mektup(s) for s in bulunan[:50]], "toplam": len(bulunan)}
        raise Hata(404, "Böyle bir adres yok.")

    def _ip(self):
        return (self.headers.get("X-Real-IP") or self.client_address[0])[:64]

    def _kaynak(self):
        return hmac.new(self.server.depo.tuz, self._ip().encode(), hashlib.sha256).hexdigest()[:12]

    def _yaz(self, veri):
        if set(veri) - {"kime", "kimden", "yer", "metin", "yanit", "tarih"}:
            raise Hata(400, "Geçersiz istek.")
        m = {}
        for alan, ad in ADLAR.items():
            v = veri.get(alan, "" if alan == "yer" else None)
            alt, ust = SINIRLAR[alan]
            # Uzunluğu normalize etmeden önce sınırla / bound the length before normalising
            if type(v) is not str or len(v) > 4 * ust or VEKIL.search(v):
                raise Hata(400, ad + " geçersiz ya da çok uzun.")
            m[alan] = temiz(v, alan == "metin")
            if not alt <= len(m[alan]) <= ust:
                raise Hata(400, "%s %d ile %d karakter arasında olmalı." % (ad, alt, ust))
        yanit, tarih = veri.get("yanit", ""), veri.get("tarih")
        if type(yanit) is not str or (yanit and not KIMLIK.fullmatch(yanit)):
            raise Hata(400, "Geçersiz istek.")
        # İleri tarih kabul: geri kalan kutunun saati olabilir / future dates are fine, the box may be slow
        if type(tarih) is not int or not max(TARIH_ALT, simdi() - OMUR) <= tarih <= TARIH_UST:
            raise Hata(400, "Telefonunun tarihi yanlış görünüyor.")
        if not self.server.yaz_siniri.kullan(self._ip(), 1, YAZ_SINIRI, YAZ_PENCERE):
            raise Hata(429, "Çok fazla mektup yazdın. 10 dakika sonra yeniden dene.")
        anahtar = secrets.token_urlsafe(16)
        m.update(tarih=tarih, kutu=self.server.ad, yanit=yanit, kilit=kilit_hesapla(anahtar))
        m["kimlik"] = kimlik_hesapla(m)
        self.server.depo.yaz(m, self._kaynak())
        return 201, {"mektup": m, "anahtar": anahtar}

    def _al(self, veri):
        v = _kimlikler(veri, 200)
        satirlar = self.server.depo.oku(
            "SELECT * FROM mektup WHERE kimlik IN (%s)" % ",".join("?" * len(v)), v)
        return 200, {"mektuplar": [mektup(s) for s in satirlar]}

    def _yanitlar(self, veri):
        v = _kimlikler(veri, 100)
        satirlar = self.server.depo.oku(
            "SELECT * FROM mektup WHERE yanit IN (%s) ORDER BY sira DESC LIMIT 200"
            % ",".join("?" * len(v)), v)
        return 200, {"mektuplar": [mektup(s) for s in satirlar]}

    def _ver(self, veri):
        if set(veri) - {"mektuplar", "silinenler"}:
            raise Hata(400, "Geçersiz istek.")
        veri = {"mektuplar": [], "silinenler": [], **veri}
        mektuplar = _liste(veri, "mektuplar", 100)
        taslar = [t for t in _liste(veri, "silinenler", 100)
                  if type(t) is list and len(t) == 2 and all(type(x) is str for x in t)
                  and KIMLIK.fullmatch(t[0]) and ANAHTAR.fullmatch(t[1])]
        sinir, ip = self.server.ver_siniri, self._ip()
        # Yalnız silme getiren istek sınıra takılmaz / deletion-only requests are never limited
        if mektuplar and not sinir.kullan(ip, 0, VER_SINIRI, VER_PENCERE):
            raise Hata(429, "Bu telefon çok fazla mektup getirdi. Bir saat sonra yeniden dene.")
        say = self.server.depo.ver([m if gecerli(m) else None for m in mektuplar], taslar, self._kaynak())
        sinir.kullan(ip, say["yeni"], VER_SINIRI, VER_PENCERE)
        return 200, say


class Sunucu(ThreadingHTTPServer):
    request_queue_size = 64

    def __init__(self, depo, ad="", port=0):
        super().__init__(("127.0.0.1", port), Istek)
        self.depo, self.ad = depo, temiz(ad)[:60].strip()
        self.yaz_siniri, self.ver_siniri = Sinir(), Sinir()

    def handle_error(self, request, client_address):  # adres yazılmaz / no client address
        print("posta:", sys.exc_info()[0].__name__, file=sys.stderr)


def main(argv):
    argv, yol = list(argv), None
    if "--db" in argv[:-1]:
        i = argv.index("--db")
        yol = argv[i + 1]
        del argv[i:i + 2]
    if not yol and os.environ.get("STATE_DIRECTORY"):
        yol = os.path.join(os.environ["STATE_DIRECTORY"], "posta.db")
    komut, *kalan = argv or [""]
    # Kimlik "-" ile başlayabilir, o yüzden argparse yok / a kimlik may start with "-", hence no argparse
    if (not yol or komut not in ("sun", "liste", "sil", "temizle")
            or (komut == "sil" and len(kalan) != 1) or (komut in ("sun", "temizle") and kalan)):
        print("Kullanım / usage: posta.py sun | liste [isim] | sil <kimlik> | temizle  [--db dosya]",
              file=sys.stderr)
        return 2
    # root veritabanı yaratırsa servis ona yazamaz / a root-created database locks the service out
    if komut != "sun" and not os.path.isfile(yol):
        print("Mektup kaydı yok / no letter database: " + yol, file=sys.stderr)
        return 1
    os.umask(0o077)
    depo = Depo(yol)
    sys.stdout.reconfigure(errors="replace")
    if komut == "sun":
        port = int(os.environ.get("POSTA_PORT") or 8097)
        with Sunucu(depo, os.environ.get("POSTA_AD", ""), port) as sunucu:
            sunucu.serve_forever()
    elif komut == "liste":
        satirlar = depo.bul(" ".join(kalan) if kalan else None)
        for s in satirlar:
            tarih = time.strftime("%Y-%m-%d %H:%M", time.localtime(s["tarih"]))
            yer = " (%s)" % s["yer"] if s["yer"] else ""
            print("%s  %s  %s -> %s%s" % (s["kimlik"], tarih, s["kimden"], s["kime"], yer))
            for satir in s["metin"].splitlines():
                print("    " + satir)
        print("%d mektup / letters" % len(satirlar))
    elif komut == "sil":
        if not depo.sil(kalan[0]):
            print("Böyle bir mektup yok / no such letter", file=sys.stderr)
            return 1
        print("Silindi ve engellendi / deleted and blocked")
    else:
        print("%d mektup silindi ve engellendi / letters deleted and blocked" % depo.sil())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
