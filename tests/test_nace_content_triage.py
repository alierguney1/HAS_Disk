import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import nace_content_triage as nc  # noqa: E402

ITEM = {"folder": "wikipedia", "dosya": "wikipedia_tr_all_maxi", "etkin": False, "not": "~9 GB ansiklopedi", "boyut": "9 GB"}
BODY = {
    "model": "drex-max-v2.5",
    "answers": {
        "offline_arsive_uygun_mu": {"type": "noul", "noul": 0.93},
        "kategori": {"type": "choice", "choice": "ansiklopedi", "confidence": 0.9},
        "oncelik": {"type": "choice", "choice": "yuksek", "confidence": 0.8},
    },
    "usage": {"input_tokens": 150, "output_tokens": 4},
    "request_id": "req_has",
}


def test_conf_parser_adaylari_ve_etkinleri_ayirir(tmp_path):
    p = tmp_path / "content.conf"
    p.write_text(
        "# yorum\nwikipedia wikipedia_tr_all_maxi # ~9 GB\n# wikipedia wikipedia_en_all_nopic # ~55 GB, resimsiz\n# notlar satiri burada\nother zimgit-water_en # ~20 MB su\n",
        encoding="utf-8",
    )
    items = nc.parse_content_conf(p)
    assert [(x["folder"], x["dosya"], x["etkin"]) for x in items] == [
        ("wikipedia", "wikipedia_tr_all_maxi", True),
        ("wikipedia", "wikipedia_en_all_nopic", False),
        ("other", "zimgit-water_en", True),
    ]
    assert items[1]["boyut"] == "55 GB"


def test_state_payload_ve_triage():
    state = nc.build_state(ITEM)
    assert state["dosya_adi"] == "wikipedia_tr_all_maxi" and state["boyut"] == "9 GB"
    assert set(nc.build_payload(ITEM)["questions"]) == {"offline_arsive_uygun_mu", "kategori", "oncelik"}
    seen = {}
    r = nc.triage_one(ITEM, api_key="k", transport=lambda u, h, p, t: seen.update(a=h["Authorization"]) or BODY)
    assert seen["a"] == "Bearer k"
    assert r["ok"] and r["uygun"] is True and r["kategori"] == "ansiklopedi" and r["oncelik"] == "yuksek"


def test_hatalar():
    assert nc.triage_one(ITEM, api_key="k", transport=lambda *a: {"answers": {}})["error"] == "invalid_response"
    assert nc.triage_one(ITEM, api_key="k", transport=lambda *a: (_ for _ in ()).throw(TimeoutError()))["ok"] is False
    out = nc.parse_content_conf(nc.DEFAULT_CONF)
    assert len(out) > 10
    assert nc.main(["--dry-run", "--sadece-adaylar", "--limit", "3"]) == 0


def test_gercek_conf_dry_run(capsys=None):
    # import sırasında değil, çağrıda doğrula
    assert nc.main(["--dry-run", "--limit", "2"]) == 0
