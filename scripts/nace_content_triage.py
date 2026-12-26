#!/usr/bin/env python3
"""Nace Drex ile HAS_Disk içerik adaylarına ön eleme (isteğe bağlı).

`config/content.conf` satırlarını (etkin ve yorumlu adaylar) Nace Drex Max v2.5'e sorar:
``offline_arsive_uygun_mu``, ``kategori`` ve ``oncelik``. Yalnız çevrimiçi hazırlık sırasında
kullanılır; Raspberry Pi üzerinde çalışması gerekmez ve `download-content.sh` akışını değiştirmez.
Nace'e yalnız klasör/dosya adı ve yorumdaki boyut/açıklama gider; kişisel veri yoktur.

Anahtar yalnız `NACE_API_KEY` ortam değişkeninden okunur; yazılmaz. `--dry-run` API çağırmaz.

Kullanım:
  python3 scripts/nace_content_triage.py --dry-run
  export NACE_API_KEY="nace_sk_..." && python3 scripts/nace_content_triage.py --limit 6
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONF = ROOT / "config" / "content.conf"
DEFAULT_OUT = ROOT / "config" / "nace_content_triyaji.json"
NACE_URL = "https://console.nace.ai/v1/systemone"
DEFAULT_MODEL = "drex-max-v2.5"
RETRY_STATUS = {429, 500, 503, 529}
FOLDERS = {"wikipedia", "wiktionary", "wikibooks", "wikisource", "wikiquote", "wikivoyage", "ifixit", "phet", "other", "zimit", "stack_exchange"}
_LINE = re.compile(r"^\s*(#\s*)?([a-z_]+)\s+([A-Za-z0-9._-]+)(?:\s*#\s*(.*))?$")

Transport = Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]]

QUESTIONS: dict[str, Any] = {
    "offline_arsive_uygun_mu": {
        "type": "noul",
        "instructions": (
            "Is this Kiwix/ZIM content candidate suitable for an offline Raspberry Pi 5 survival and knowledge "
            "archive (useful reference for disconnected use, appropriate topic, not junk or duplicate)?"
        ),
        "criteria": {
            "true": "Useful offline reference (encyclopedia, health, survival, repair, practical skills, education) and fits the archive.",
            "false": "Irrelevant, duplicate, low-value, unsafe or otherwise unsuitable for this offline archive.",
        },
    },
    "kategori": {
        "type": "choice",
        "instructions": "Which category best fits this offline archive candidate? Pick one.",
        "criteria": {
            "ansiklopedi": "General encyclopedia, dictionary or reference wiki.",
            "saglik": "Medicine, first aid or health information.",
            "hayatta_kalma": "Survival, disaster preparedness, water, food, shelter.",
            "tamir_beceri": "Repair, DIY, engineering or practical skills.",
            "bilim_egitim": "Science, math, education or textbooks.",
            "harita_gezi": "Maps, travel or geography guides.",
            "dil_kultur": "Language, literature, culture or history.",
            "diger_alakasiz": "Other or not relevant to the archive.",
        },
    },
    "oncelik": {
        "type": "choice",
        "instructions": "What priority should this candidate get for inclusion in the offline archive? Pick one.",
        "criteria": {
            "yuksek": "Core, high-value content worth adding early (especially if small/medium size).",
            "orta": "Useful addition when space and time allow.",
            "dusuk": "Marginal value or large size; low priority.",
            "alma": "Do not add.",
        },
    },
}


def parse_content_conf(path: Path) -> list[dict[str, Any]]:
    """Etkin ve yorumlu içerik satırlarını aday olarak çıkarır."""
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        m = _LINE.match(line)
        if not m:
            continue
        active = m.group(1) is None
        folder, prefix, note = m.group(2), m.group(3), (m.group(4) or "").strip()
        if folder not in FOLDERS:
            continue
        key = (folder, prefix)
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "folder": folder,
                "dosya": prefix,
                "etkin": active,
                "not": note[:240],
                "boyut": _boyut(note),
            }
        )
    return out


def _boyut(note: str) -> str:
    m = re.search(r"(~\s*[\d.,]+\s*(?:[KMG]B|TB))", note, re.I)
    return m.group(1).replace("~", "").strip() if m else ""


def build_state(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "kiwix_klasoru": item.get("folder"),
        "dosya_adi": item.get("dosya"),
        "boyut": item.get("boyut") or None,
        "aciklama": item.get("not") or None,
        "halihazirda_listede": bool(item.get("etkin")),
    }


def build_payload(item: dict[str, Any], model: str = DEFAULT_MODEL) -> dict[str, Any]:
    return {"model": model, "state": build_state(item), "questions": QUESTIONS}


def _default_transport(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers=headers)
    last: Exception | None = None
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in RETRY_STATUS and attempt == 1:
                time.sleep(0.5)
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as exc:
            last = exc
            if attempt == 1:
                time.sleep(0.5)
                continue
            raise
    raise RuntimeError(f"Nace request failed: {last}")


def _p(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def triage_one(
    item: dict[str, Any],
    *,
    api_key: str,
    model: str | None = None,
    transport: Transport | None = None,
    timeout: float = 15.0,
    api_url: str | None = None,
) -> dict[str, Any]:
    used_model = model or os.environ.get("NACE_MODEL") or DEFAULT_MODEL
    payload = build_payload(item, used_model)
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    started = time.perf_counter()
    try:
        body = (transport or _default_transport)(
            api_url or os.environ.get("NACE_API_URL") or NACE_URL, headers, payload, timeout
        )
    except BaseException as exc:  # noqa: BLE001
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        return {"ok": False, "error": "nace_unavailable", "latency_ms": round((time.perf_counter() - started) * 1000)}
    answers = body.get("answers") if isinstance(body, dict) else None
    if not isinstance(answers, dict):
        return {"ok": False, "error": "invalid_response"}
    uygun = answers.get("offline_arsive_uygun_mu")
    kat = answers.get("kategori")
    onc = answers.get("oncelik")
    p = _p(uygun.get("noul")) if isinstance(uygun, dict) else None
    if (
        p is None
        or not isinstance(kat, dict)
        or kat.get("choice") not in QUESTIONS["kategori"]["criteria"]
        or not isinstance(onc, dict)
        or onc.get("choice") not in QUESTIONS["oncelik"]["criteria"]
    ):
        return {"ok": False, "error": "invalid_response"}
    return {
        "ok": True,
        "model": body.get("model") or used_model,
        "offline_arsive_uygun_mu": p,
        "uygun": p >= 0.5,
        "kategori": kat["choice"],
        "oncelik": onc["choice"],
        "oncelik_guveni": _p(onc.get("confidence")),
        "usage": body.get("usage") or {},
        "request_id": body.get("request_id"),
        "latency_ms": round((time.perf_counter() - started) * 1000),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="HAS_Disk içerik adaylarını Nace Drex ile ön ele")
    ap.add_argument("--conf", default=str(DEFAULT_CONF))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sadece-adaylar", action="store_true", help="yalnız yorumlu (etkin olmayan) adaylar")
    ap.add_argument("--model", default=os.environ.get("NACE_MODEL") or DEFAULT_MODEL)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    items = parse_content_conf(Path(args.conf))
    if args.sadece_adaylar:
        items = [x for x in items if not x["etkin"]]
    if args.limit:
        items = items[: args.limit]
    if args.dry_run:
        payload = build_payload(items[0], args.model)
        text = json.dumps(payload, ensure_ascii=False)
        print(f"{len(items)} aday ({sum(1 for x in items if x['etkin'])} etkin) | örnek payload {len(text)} kar (~{len(text) // 4} token)")
        print(json.dumps(payload["state"], ensure_ascii=False, indent=1))
        return 0
    key = os.environ.get("NACE_API_KEY", "").strip()
    if not key:
        print("NACE_API_KEY tanımlı değil.", file=sys.stderr)
        return 1
    rows = []
    for item in items:
        res = triage_one(item, api_key=key, model=args.model)
        rows.append({**item, **res})
    sonuc = {"model": args.model, "kaynak": Path(args.conf).name, "rows": rows}
    Path(args.out).write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = sum(1 for r in rows if r.get("ok"))
    print(f"yazıldı: {args.out} | başarılı {ok}/{len(rows)}")
    return 0 if ok == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
