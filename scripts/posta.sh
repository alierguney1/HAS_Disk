#!/usr/bin/env bash
# Ayaklı Posta'yı (telefonların taşıdığı mektuplar) kurar ve yönetir. Tekrar çalıştırmak güvenlidir.
# Installs and manages Walking Mail (letters carried by phones). Safe to re-run.
#
# Kullanım / usage:  sudo ./scripts/posta.sh kur "Kutu adı"
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
APP=/usr/local/lib/has-posta
STATE=/var/lib/has-posta
ENVF=/etc/default/has-posta
UNIT=/etc/systemd/system/has-posta.service
SNIP=/etc/nginx/conf.d/has-posta-nginx.conf
WEB=/library/www/html/home

die(){ echo "HATA / ERROR: $*" >&2; exit 1; }
need_root(){ [ "$EUID" -eq 0 ] || die "sudo ile çalıştır / run with sudo"; }
usage(){
  cat >&2 <<'USAGE'
Kullanım / usage:  sudo ./scripts/posta.sh <komut / command>
  kur ["Kutu adı"]   kur ya da güncelle / install or update
  liste [isim]       mektupları göster / list letters
  sil <kimlik>       bir mektubu sil ve engelle / delete and block one letter
  temizle            bütün mektupları sil / delete all letters
  kapat | ac         servisi durdur, başlat / stop or start the service
  kaldir             kaldır, mektuplar kalır / uninstall, letters are kept
USAGE
  exit 1
}

# Adı temizler ve systemd'nin EnvironmentFile biçimine göre tırnaklar.
# Cleans the name and quotes it for systemd's EnvironmentFile.
write_name(){
  if ! python3 -X utf8 -I - "$1" >"$ENVF.tmp" <<'PY'
import re, sys, unicodedata
BIDI = "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
name = re.sub(r"\s+", " ", unicodedata.normalize("NFC", sys.argv[1]))
name = "".join(c for c in name if c not in BIDI and unicodedata.category(c) not in ("Cc", "Cs", "Co"))
name = re.sub(" +", " ", name).strip()[:60].strip()
if not name:
    sys.exit(1)
print('POSTA_AD="%s"' % re.sub(r'(["\\$`])', r"\\\1", name))
PY
  then
    rm -f "$ENVF.tmp"
    die "kutu adı boş / box name is empty"
  fi
  chmod 644 "$ENVF.tmp"
  mv "$ENVF.tmp" "$ENVF"
}

# Ayarı yerine koyar; nginx -t geçmezse eskisine döner, kutunun web sunucusu bozulmaz.
# Installs the snippet; if nginx -t fails the previous state is restored, so the web server never breaks.
install_snippet(){
  local old=""
  if [ -f "$SNIP" ]; then
    old=$(mktemp)   # conf.d dışında: nginx oradaki her dosyayı okur / outside conf.d: nginx reads every file there
    cp -p "$SNIP" "$old"
  fi
  install -m 644 "$REPO/posta/has-posta-nginx.conf" "$SNIP"
  if ! nginx -t; then
    if [ -n "$old" ]; then mv "$old" "$SNIP"; else rm -f "$SNIP"; fi
    die "nginx -t başarısız, nginx ayarı eski haline döndürüldü / nginx -t failed, nginx config restored"
  fi
  [ -z "$old" ] || rm -f "$old"
}

kur(){
  local f c out up=0
  for c in nginx python3 curl systemctl; do
    command -v "$c" >/dev/null || die "$c yok / not found. Önce Internet-in-a-Box'ı kur / install Internet-in-a-Box first"
  done
  [ -d "$WEB" ] || die "$WEB yok. Önce Internet-in-a-Box'ı kur / install Internet-in-a-Box first"
  for f in posta/posta.py posta/has-posta.service posta/has-posta-nginx.conf \
           www/home/posta.html www/home/posta.js www/home/index.html; do
    [ -f "$REPO/$f" ] || die "$f bulunamadı / missing from the repo"
  done

  if [ $# -eq 1 ]; then write_name "$1"
  elif [ ! -f "$ENVF" ]; then write_name "HAS kutusu"
  fi
  # Repo genelde 0700 ev klasöründe, servisin kullanıcısı oradan okuyamaz.
  # The repo usually sits in a 0700 home directory the service user cannot read.
  install -d -m 755 "$APP"
  install -m 644 "$REPO/posta/posta.py" "$APP/posta.py"
  install_snippet
  install -m 644 "$REPO/posta/has-posta.service" "$UNIT"
  systemctl daemon-reload
  systemctl enable has-posta.service >/dev/null
  systemctl reset-failed has-posta.service 2>/dev/null || true   # art arda kur / repeated runs hit the start limit
  systemctl restart has-posta.service
  systemctl reload nginx

  for _ in 1 2 3 4 5 6 7 8 9 10; do
    if out=$(curl -fsS --noproxy '*' --max-time 3 http://localhost/posta/api/durum 2>/dev/null) \
       && [[ $out == *'"surum"'* ]]; then up=1; break; fi
    sleep 1
  done
  [ "$up" = 1 ] || die "servis yanıt vermiyor / service does not answer: sudo journalctl -u has-posta -n 30"

  install -m 644 "$REPO/www/home/posta.html" "$REPO/www/home/posta.js" "$WEB/"
  bash "$REPO/scripts/install-homepage.sh"
  echo "Ayaklı Posta kuruldu / Walking Mail installed: http://box.lan/home/posta.html"
  echo "Ayar / setting ($ENVF): $(grep '^POSTA_AD=' "$ENVF" || true)"
}

# posta.py'yi kayıtlı mektuplar üzerinde çalıştırır / runs posta.py on the stored letters.
posta_cli(){
  local dir rc=0
  [ -f "$APP/posta.py" ] || die "kurulu değil / not installed: sudo ./scripts/posta.sh kur"
  # Veritabanı yoksa root yaratmasın / never let root create the database
  [ -f "$STATE/posta.db" ] || die "henüz mektup kaydı yok / no letter database yet"
  dir=$(readlink -f "$STATE")
  STATE_DIRECTORY="$dir" python3 -I -X utf8 "$APP/posta.py" "$@" || rc=$?
  # root'un açtığı WAL dosyaları servisin geçici kullanıcısında kalmalı, yoksa servis yazamaz.
  # WAL files opened by root must stay owned by the service's dynamic user, or it cannot write.
  chown -R --reference="$dir" "$dir"
  return "$rc"
}

kaldir(){
  systemctl disable --now has-posta.service >/dev/null 2>&1 || true
  rm -f "$UNIT" "$SNIP" "$WEB/posta.html" "$WEB/posta.js"
  rm -rf "$APP"
  systemctl daemon-reload
  if nginx -t; then systemctl reload nginx
  else echo "Uyarı / warning: nginx -t başarısız, nginx yeniden yüklenmedi / failed, nginx not reloaded" >&2
  fi
  echo "Ayaklı Posta kaldırıldı / Walking Mail removed."
  echo "Mektuplar duruyor / letters are kept in /var/lib/private/has-posta (kutu adı / box name: $ENVF)"
  echo "Onları da silmek için / to delete them too: sudo rm -rf /var/lib/private/has-posta $STATE $ENVF"
}

cmd="${1:-}"
[ $# -eq 0 ] || shift
case "$cmd" in
  kur)     [ $# -le 1 ] || die "kutu adını tırnak içinde yaz / put the box name in quotes"
           need_root; kur "$@" ;;
  liste)   need_root; posta_cli liste "$@" ;;
  sil)     [ $# -eq 1 ] || usage
           need_root; posta_cli sil "$1" ;;
  temizle) need_root
           read -rp "Bu kutudaki BÜTÜN mektuplar silinsin mi / delete ALL letters on this box? (e/y = evet/yes): " ans || ans=""
           case "$ans" in e|E|y|Y) posta_cli temizle ;; *) die "iptal / aborted" ;; esac ;;
  kapat)   need_root; systemctl disable --now has-posta.service
           echo "Ayaklı Posta kapatıldı / Walking Mail stopped" ;;
  ac)      need_root; systemctl enable --now has-posta.service
           echo "Ayaklı Posta açıldı / Walking Mail started" ;;
  kaldir)  need_root; kaldir ;;
  *)       usage ;;
esac
