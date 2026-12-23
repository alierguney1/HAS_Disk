# Ayaklı Posta kutu servisinin testleri / tests for the Walking Mail box service
# Kullanım / usage:  python3 -m unittest discover -s tests -v
import base64
import hashlib
import http.client
import json
import os
import random
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from urllib.parse import quote

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KOK, "posta"))
import posta  # noqa: E402

GUN = 86400


def kimlik(m):
    """Sözleşmedeki formül, koddan bağımsız / the contract's formula, independent of the code."""
    ham = json.dumps([1, m["kime"], m["kimden"], m["yer"], m["metin"], m["tarih"], m["kutu"],
                      m["yanit"], m["kilit"]], ensure_ascii=False, separators=(",", ":"))
    return base64.urlsafe_b64encode(hashlib.sha256(ham.encode()).digest()).decode()[:22]


def elden(**degisen):
    """Başka bir kutudan gelmiş gibi mektup / a letter as if it came from another box."""
    m = {"kime": "Ayşe Yılmaz", "kimden": "Ali Demir", "yer": "Çarşı", "metin": "İyiyiz.",
         "tarih": int(time.time()), "kutu": "Uzak", "yanit": "",
         "kilit": hashlib.sha256(b"gizli").hexdigest()[:32], **degisen}
    m["kimlik"] = kimlik(m)
    return m


class Kutu:
    def __init__(self, ad="Merkez", klasor=None):
        self.gecici = None if klasor else tempfile.TemporaryDirectory()
        self.klasor = klasor or self.gecici.name
        self.yol = os.path.join(self.klasor, "posta.db")
        self.sunucu = posta.Sunucu(posta.Depo(self.yol), ad)
        self.port = self.sunucu.server_address[1]
        threading.Thread(target=self.sunucu.serve_forever, args=(0.02,), daemon=True).start()

    def kapat(self):
        self.sunucu.shutdown()
        self.sunucu.server_close()
        self.sunucu.depo.db.close()

    def ham(self, yontem, yol, govde=None, basliklar=None, baglanti=None):
        c = baglanti or http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(yontem, yol, govde, basliklar or {})
        r = c.getresponse()
        veri = json.loads(r.read())
        if not baglanti:
            c.close()
        return r.status, veri

    def get(self, yol):
        return self.ham("GET", "/posta/api/" + yol)

    def post(self, yol, veri, ip="10.0.0.1"):
        return self.ham("POST", "/posta/api/" + yol, json.dumps(veri).encode(),
                        {"Content-Type": "application/json", "X-Real-IP": ip})

    def yaz(self, ip="10.0.0.1", **alanlar):
        veri = {"kime": "Ayşe Yılmaz", "kimden": "Ali Demir", "yer": "Çarşı", "metin": "Merhaba",
                "yanit": "", "tarih": int(time.time()), **alanlar}
        return self.post("yaz", veri, ip)

    def idler(self):
        return self.get("ozet")[1]["kimlikler"]

    def mektuplar(self, idler):
        return self.post("al", {"kimlikler": idler})[1]["mektuplar"]


class Temel(unittest.TestCase):
    def kutu(self, *a, **k):
        kutu = Kutu(*a, **k)
        if kutu.gecici:
            self.addCleanup(kutu.gecici.cleanup)
        self.addCleanup(kutu.kapat)
        return kutu

    def yama(self, ad, deger):
        p = mock.patch.object(posta, ad, deger)
        p.start()
        self.addCleanup(p.stop)


class Yazma(Temel):
    def test_yaz_ve_sozlesme(self):
        k = self.kutu("  Merkez\u202e  Cami ")
        kod, c = k.yaz(kime=" Ayşe \t  Yılmaz ", metin="a\r\nb\n\n\n\n\nc\x00")
        self.assertEqual(kod, 201)
        m = c["mektup"]
        self.assertEqual(set(m), {"kimlik", *posta.ALANLAR})
        self.assertEqual((m["kime"], m["metin"], m["kutu"]), ("Ayşe Yılmaz", "a\nb\n\nc", "Merkez Cami"))
        self.assertEqual(m["kimlik"], kimlik(m))
        self.assertEqual(m["kilit"], hashlib.sha256(c["anahtar"].encode()).hexdigest()[:32])
        durum = k.get("durum")[1]
        self.assertEqual((durum["surum"], durum["ad"], durum["mektup"]), (1, "Merkez Cami", 1))
        self.assertRegex(durum["kutu"], "^[0-9a-f]{8}$")

    def test_turkce_arama(self):
        k = self.kutu()
        k.yaz(kime="Ayşe Işık", kimden="İbrahim Öztürk")
        k.yaz(kime="Hâlâ Güneş", kimden="Veli Ak")
        say = lambda q: k.get("ara?q=" + quote(q))[1]["toplam"]
        for q in ("ayse", "AYŞE", "ISIK", "ışık", "isi ay", "ibrahim ozturk", "hala gunes", "ayse-isik"):
            self.assertEqual(say(q), 1, q)
        for q in ("yse", "ayse ozturk", "mehmet", "??"):
            self.assertEqual(say(q), 0, q)
        self.assertEqual(k.get("ara?q=a")[0], 400)
        self.assertEqual(k.get("ara")[0], 400)

    def test_temiz_iki_kez_ayni(self):
        abece = "aeİ \n\r\t\x00\u0301\u0300\u0327\u200e\u202e\ud800\ue000\u2000\u2028\u0958\u212b"
        rastgele = random.Random(1)
        for _ in range(3000):
            s = "".join(rastgele.choice(abece) for _ in range(rastgele.randrange(12)))
            for cok in (False, True):
                t = posta.temiz(s, cok)
                self.assertEqual(posta.temiz(t, cok), t, repr(s))


class Tasima(Temel):
    def test_a_dan_b_ye_ayni_kimlik(self):
        a, b = self.kutu("A"), self.kutu("B")
        m = a.yaz()[1]["mektup"]
        tasinan = a.mektuplar(a.idler())
        self.assertEqual(b.post("ver", {"mektuplar": tasinan})[1], {"yeni": 1, "zaten": 0, "red": 0, "silindi": 0})
        self.assertEqual(b.post("ver", {"mektuplar": tasinan})[1]["zaten"], 1)
        self.assertEqual(b.mektuplar([m["kimlik"]]), [m])
        self.assertEqual(b.get("ara?q=ayse")[1]["mektuplar"], [m])

    def test_degistirilen_mektup_reddedilir(self):
        k = self.kutu()
        iyi = elden()
        kotuler = [{**iyi, a: iyi[a] + "x"} for a in ("kimlik", "kime", "kimden", "yer", "metin", "kutu", "kilit")]
        kotuler += [{**iyi, "tarih": iyi["tarih"] + 1}, {**iyi, "fazla": 1}, None, 5, "x", [], {}]
        kotuler.append({a: v for a, v in iyi.items() if a != "yer"})
        # kimliği doğru ama kuralsız / correct kimlik but not canonical or out of range
        kotuler += [elden(**d) for d in (
            {"kime": "Ayşe  Yılmaz"}, {"kime": "Ays\u0327e"}, {"kime": "A"}, {"kimden": "x" * 61},
            {"metin": ""}, {"metin": "a" * 501}, {"metin": "a\n\n\nb"}, {"metin": "a\u202eb"},
            {"yer": " x"}, {"kutu": "a\nb"}, {"tarih": True}, {"tarih": 1.8e9}, {"tarih": 1},
            {"tarih": 10**12}, {"yanit": "kisa"}, {"yanit": None}, {"kilit": "A" * 32}, {"kime": 12})]
        cevap = k.post("ver", {"mektuplar": kotuler[:50] + [iyi]})
        self.assertEqual(cevap, (200, {"yeni": 1, "zaten": 0, "red": len(kotuler), "silindi": 0}))
        vekil = dict(iyi, metin="\ud800")
        self.assertEqual(k.post("ver", {"mektuplar": [vekil]})[1]["red"], 1)
        self.assertEqual(k.idler(), [iyi["kimlik"]])

    def test_yanit_bulma(self):
        k = self.kutu()
        ilk = k.yaz()[1]["mektup"]
        yanit = k.yaz(kime="Ali Demir", kimden="Ayşe Yılmaz", yanit=ilk["kimlik"])[1]["mektup"]
        k.yaz()
        self.assertEqual(k.post("yanitlar", {"kimlikler": [ilk["kimlik"]]}), (200, {"mektuplar": [yanit]}))
        self.assertEqual(k.post("yanitlar", {"kimlikler": []}), (200, {"mektuplar": []}))

    def test_silme_ve_yayilmasi(self):
        a, b = self.kutu("A"), self.kutu("B")
        c = a.yaz()[1]
        m, anahtar = c["mektup"], c["anahtar"]
        b.post("ver", {"mektuplar": [m]})
        self.assertEqual(a.post("ver", {"silinenler": [[m["kimlik"], "yanlis"]]})[1]["silindi"], 0)
        self.assertEqual(a.idler(), [m["kimlik"]])
        self.assertEqual(a.post("ver", {"silinenler": [[m["kimlik"], anahtar]]})[1]["silindi"], 1)
        ozet = a.get("ozet")[1]
        self.assertEqual((ozet["kimlikler"], ozet["silinenler"]), ([], [[m["kimlik"], anahtar]]))
        self.assertEqual(b.post("ver", {"silinenler": ozet["silinenler"]})[1]["silindi"], 1)
        for kutu in (a, b):
            self.assertEqual(kutu.post("ver", {"mektuplar": [m]})[1]["red"], 1)
            self.assertEqual(kutu.idler(), [])
        # Kutuda olmayan mektup için silme kaydı tutulmaz / no tombstone for a letter the box lacks
        bos = self.kutu("C")
        self.assertEqual(bos.post("ver", {"silinenler": [[m["kimlik"], anahtar]]})[1]["silindi"], 0)
        self.assertEqual(bos.get("ozet")[1]["silinenler"], [])

    def test_sahibin_engeli_disari_verilmez(self):
        k = self.kutu()
        c = k.yaz()[1]
        self.assertEqual(k.sunucu.depo.sil(c["mektup"]["kimlik"]), 1)
        ozet = k.get("ozet")[1]
        self.assertEqual((ozet["kimlikler"], ozet["silinenler"]), ([], []))
        self.assertEqual(k.post("ver", {"mektuplar": [c["mektup"]]})[1]["red"], 1)


class Sinirlar(Temel):
    def test_dolunca_dolduran_kaybeder(self):
        self.yama("KAPASITE", 6)
        k = self.kutu()
        komsular = [k.yaz(ip="10.0.1.%d" % i)[1]["mektup"]["kimlik"] for i in range(4)]
        sel = [elden(metin="sel %d" % i) for i in range(20)]
        self.assertEqual(k.post("ver", {"mektuplar": sel}, ip="10.9.9.9")[1]["yeni"], 20)
        idler = k.idler()
        self.assertEqual(len(idler), 6)
        self.assertTrue(set(komsular) <= set(idler))
        self.assertEqual(idler[:2], [sel[19]["kimlik"], sel[18]["kimlik"]])
        yeni = k.yaz(ip="10.0.2.1")[1]["mektup"]["kimlik"]
        self.assertTrue({yeni, *komsular} <= set(k.idler()))

    def test_eskiyen_mektup(self):
        k = self.kutu()
        eski = k.yaz()[1]["mektup"]
        self.yama("simdi", lambda: time.time() + 31 * GUN)
        taze = elden(tarih=int(time.time()) + 31 * GUN)
        self.assertEqual(k.post("ver", {"mektuplar": [eski, taze]})[1], {"yeni": 1, "zaten": 0, "red": 1, "silindi": 0})
        self.assertEqual(k.idler(), [taze["kimlik"]])
        self.assertEqual(k.yaz()[0], 400)
        # açılışta da silinir / expiry also runs at start
        self.yama("simdi", lambda: time.time() + 99 * GUN)
        self.assertEqual(self.kutu(klasor=k.klasor).idler(), [])

    def test_kutunun_saati_cok_geri(self):
        self.yama("simdi", lambda: 1000.0)
        k = self.kutu()
        self.assertEqual(k.yaz()[0], 201)
        self.assertEqual(k.post("ver", {"mektuplar": [elden(tarih=posta.TARIH_UST)]})[1]["yeni"], 1)
        self.assertEqual(len(k.idler()), 2)

    def test_yazma_siniri(self):
        an = [0.0]
        self.yama("saat", lambda: an[0])
        k = self.kutu()
        self.assertEqual(k.yaz(metin="")[0], 400)  # geçersiz istek hak yemez / invalid ones are free
        self.assertEqual([k.yaz()[0] for _ in range(11)], [201] * 10 + [429])
        self.assertEqual(k.yaz(ip="10.0.0.2")[0], 201)
        an[0] = posta.YAZ_PENCERE
        self.assertEqual(k.yaz()[0], 201)

    def test_getirme_siniri(self):
        self.yama("VER_SINIRI", 3)
        k = self.kutu()
        mektuplar = [elden(metin=str(i)) for i in range(4)]
        self.assertEqual(k.post("ver", {"mektuplar": mektuplar})[1]["yeni"], 4)
        kod, c = k.post("ver", {"mektuplar": [elden(metin="x")]})
        self.assertEqual(kod, 429)
        self.assertIn("hata", c)
        self.assertEqual(k.post("ver", {"silinenler": [[mektuplar[0]["kimlik"], "gizli"]]})[1]["silindi"], 1)
        self.assertEqual(k.post("ver", {"mektuplar": [elden(metin="y")]}, ip="10.0.0.2")[0], 200)

    def test_sinir_tablosu_buyumez(self):
        self.yama("SINIR_KAYDI", 3)
        s = posta.Sinir()
        for i in range(100):
            self.assertTrue(s.kullan(str(i), 1, 10, 600))
        self.assertEqual(len(s.kayit), 3)


class KotuGirdi(Temel):
    def test_kotu_girdiler(self):
        k = self.kutu()
        iyi = {"kime": "Ayşe", "kimden": "Ali", "metin": "m", "tarih": int(time.time())}
        govdeler = [b"", b"{", b"[]", b"null", b"1", b'"x"', b'{"tarih":NaN}', b'{"a":-Infinity}',
                    b"\xff\xfe", b"[" * 100000, b'{"a":' * 50000, b'{"tarih":' + b"9" * 10000 + b"}"]
        for degisen in ({"kime": "A\ud800"}, {"metin": "\udfff"}, {"kime": 5}, {"kime": None},
                        {"kimden": "A"}, {"metin": "a" * 501}, {"metin": "\u0301" * 60000},
                        {"yer": ["x"]}, {"yanit": "x"}, {"yanit": 1}, {"tarih": True},
                        {"tarih": "1"}, {"tarih": 1.8e9}, {"tarih": 10**30}, {"tarih": 0},
                        {"fazla": 1}, {"kutu": "x"}):
            govdeler.append(json.dumps({**iyi, **degisen}).encode())
        json_basligi = {"Content-Type": "application/json; charset=utf-8"}
        for govde in govdeler:
            kod, c = k.ham("POST", "/posta/api/yaz", govde, json_basligi)
            self.assertEqual((kod, "hata" in c), (400, True), govde[:60])
        for yol, veri in (("al", {}), ("al", {"kimlikler": "x"}), ("al", {"kimlikler": ["\ud800" * 22]}),
                          ("al", {"kimlikler": [1]}), ("al", {"kimlikler": ["a" * 22] * 201}),
                          ("yanitlar", {"kimlikler": [[]]}), ("yanitlar", {"kimlikler": ["a" * 22] * 101}),
                          ("ver", {"mektuplar": {}}), ("ver", {"silinenler": 1}), ("ver", {"baska": []}),
                          ("ver", {"mektuplar": [1] * 101})):
            self.assertEqual(k.post(yol, veri)[0], 400, (yol, str(veri)[:40]))
        taslar = [1, [], ["a"], [1, 2], ["a" * 22, "\ud800"], ["\ud800" * 22, "x"]]
        self.assertEqual(k.post("ver", {"silinenler": taslar})[1]["silindi"], 0)
        self.assertEqual(k.get("ara?q=%FF%FE%00")[0], 200)
        self.assertEqual(k.get("ara?q=" + "a" * 101)[0], 400)
        self.assertEqual(k.get("yok")[0], 404)
        self.assertEqual(k.get("durum")[1]["mektup"], 0)

    def test_reddedilen_govde_baglantiyi_bozmaz(self):
        k = self.kutu()
        c = http.client.HTTPConnection("127.0.0.1", k.port, timeout=10)
        self.addCleanup(c.close)
        self.assertEqual(k.ham("POST", "/posta/api/yaz", b"a=1", {"Content-Type": "text/plain"}, c)[0], 415)
        self.assertEqual(k.ham("POST", "/posta/api/yok", b"{}", {"Content-Type": "application/json"}, c)[0], 404)
        self.assertEqual(k.ham("GET", "/posta/api/durum", baglanti=c)[0], 200)
        buyuk = b" " * (posta.EN_BUYUK_GOVDE + 1)
        self.assertEqual(k.ham("POST", "/posta/api/ver", buyuk, {"Content-Type": "application/json"}, c)[0], 413)
        self.assertEqual(k.ham("GET", "/posta/api/durum", baglanti=c)[0], 200)

    def soket(self, k, istek):
        with socket.create_connection(("127.0.0.1", k.port), timeout=5) as s:
            s.sendall(istek)
            yanit = b""
            while parca := s.recv(4096):
                yanit += parca
        return yanit

    def test_bozuk_uzunluk_ve_yavas_istemci(self):
        k = self.kutu()
        bas = b"POST /posta/api/yaz HTTP/1.1\r\nHost: x\r\n"
        for ek in (b"Content-Length: -1\r\n\r\n", b"Content-Length: abc\r\n\r\n",
                   b"Content-Length: " + b"9" * 5000 + b"\r\n\r\n",
                   b"Content-Length: 2\r\nContent-Length: 3\r\n\r\n{}",
                   b"Transfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n0\r\n\r\n"):
            yanit = self.soket(k, bas + ek)
            self.assertTrue(yanit.startswith(b"HTTP/1.1 400"), ek[:40])
            self.assertEqual(yanit.count(b"HTTP/1.1"), 1)
        with mock.patch.object(posta.Istek, "timeout", 0.2):
            self.assertEqual(self.soket(k, bas + b"Content-Length: 100\r\n\r\n{"), b"")
            self.assertEqual(self.soket(k, b"GET /posta"), b"")
        self.assertEqual(k.get("durum")[0], 200)


class KaliciVeKomut(Temel):
    def test_yeniden_baslatma(self):
        k = self.kutu()
        kalan, silinen = k.yaz()[1], k.yaz()[1]
        k.post("ver", {"silinenler": [[silinen["mektup"]["kimlik"], silinen["anahtar"]]]})
        once = k.get("ozet")[1]
        yeni = self.kutu(klasor=k.klasor)
        self.assertEqual(yeni.get("ozet")[1], once)
        self.assertEqual(yeni.mektuplar([kalan["mektup"]["kimlik"]]), [kalan["mektup"]])

    def komut(self, *args, **ortam):
        return subprocess.run([sys.executable, "-I", os.path.join(KOK, "posta", "posta.py"), *args],
                              capture_output=True, text=True, encoding="utf-8",
                              env={"PATH": os.environ["PATH"], **ortam}, timeout=20)

    def test_komutlar(self):
        k = self.kutu()
        tireli = next(m for m in (elden(metin="satır 1\nsatır %d" % i) for i in range(2000))
                      if m["kimlik"].startswith("-"))
        k.post("ver", {"mektuplar": [tireli, elden(kime="Veli Ak")]})
        ortam = {"STATE_DIRECTORY": k.klasor}
        r = self.komut("liste", "ayşe", "yıl", **ortam)
        self.assertEqual(r.returncode, 0, r.stderr)
        for parca in (tireli["kimlik"], "Ali Demir -> Ayşe Yılmaz (Çarşı)", "    satır 1\n", "1 mektup"):
            self.assertIn(parca, r.stdout)
        self.assertIn("2 mektup", self.komut("liste", "--db", k.yol).stdout)
        self.assertEqual(self.komut("sil", tireli["kimlik"], **ortam).returncode, 0)
        self.assertEqual(self.komut("sil", tireli["kimlik"], **ortam).returncode, 1)
        self.assertIn("1 mektup silindi", self.komut("temizle", **ortam).stdout)
        self.assertEqual((k.idler(), k.get("ozet")[1]["silinenler"]), ([], []))
        self.assertEqual(k.post("ver", {"mektuplar": [tireli]})[1]["red"], 1)
        self.assertEqual(self.komut("sil", **ortam).returncode, 2)
        self.assertEqual(self.komut("liste").returncode, 2)

    def test_komut_veritabani_yaratmaz(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.komut("liste", STATE_DIRECTORY=d).returncode, 1)
            self.assertEqual(os.listdir(d), [])


if __name__ == "__main__":
    unittest.main()
