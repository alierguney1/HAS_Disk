<p align="center"><img src="assets/demo.gif" width="400" alt="HAS_PrepperDisk exploded view"></p>

**[English](#english) · [Türkçe](#türkçe)**

---
## Katkıda Bulunanlar / Contributors

Her katkı gerçek bir Raspberry Pi 5 üzerinde denendi. / Every contribution was tested on a real Raspberry Pi 5.

| PR | Katkıda bulunan / Contributor | TR | EN |
|---|---|---|---|
| [#3](https://github.com/schematrix/HAS_Prepper_Disk/pull/3) | [@turer73](https://github.com/turer73) (doğrulama / verified: [@volthdl](https://github.com/volthdl)) | Emekli ZIM adları düzeltildi; Türkçe Vikikitap/Vikisöz/Vikikaynak/Vikisözlük/PhET/iFixit, katalog sürüm bulma ve SHA-256 doğrulama eklendi | Fixed retired ZIM names; added TR Wikibooks/Wikiquote/Wikisource/Wiktionary/PhET/iFixit, catalog lookup, SHA-256 verification |
| [#10](https://github.com/schematrix/HAS_Prepper_Disk/pull/10) | [@Proxy34](https://github.com/Proxy34) | Kutu saati, doğru ZIM eşleşme, README düzeltmeleri | Box clock on homepage, ZIM matching, README fixes |
| [#11](https://github.com/schematrix/HAS_Prepper_Disk/pull/11) | [@Proxy34](https://github.com/Proxy34) | AFAD/CDC/EPA kaynaklı çevrimdışı Türkçe acil durum sayfası | Offline TR emergency page (AFAD, CDC, EPA) |
| [#12](https://github.com/schematrix/HAS_Prepper_Disk/pull/12) | [@efeesrefinal](https://github.com/efeesrefinal) | Salt okunur sağlık kontrolü (`status.sh`) | Read-only health check (`status.sh`) |
| [#13](https://github.com/schematrix/HAS_Prepper_Disk/pull/13) | [@efeesrefinal](https://github.com/efeesrefinal) | PR'larda ShellCheck CI | ShellCheck CI on PRs |
| [#16](https://github.com/schematrix/HAS_Prepper_Disk/pull/16) | [@Proxy34](https://github.com/Proxy34) | Mobil uyumlu ana sayfa | Phone-friendly homepage |
| [#17](https://github.com/schematrix/HAS_Prepper_Disk/pull/17) | [@Proxy34](https://github.com/Proxy34) | Disk, SSD aşınması ve güç uyarıları | Disk, SSD wear, and power warnings |
| [#28](https://github.com/schematrix/HAS_Prepper_Disk/pull/28) | [@isihussain](https://github.com/isihussain) | RTC pili notu | RTC battery note |
| [#29](https://github.com/schematrix/HAS_Prepper_Disk/pull/29) | [@isihussain](https://github.com/isihussain) | Windows satır sonu ayarı (`.gitattributes`) | Windows line-ending rules (`.gitattributes`) |

İnceleme/test desteği / Reviews & testing: [@volthdl](https://github.com/volthdl), [@FurkanKY](https://github.com/FurkanKY), [@Proxy34](https://github.com/Proxy34), [@ramazansancar](https://github.com/ramazansancar).

## English

Offline Raspberry Pi 5 knowledge archive (Wikipedia, maps, medical & repair guides) served over its own Wi-Fi hotspot. Built on [Internet-in-a-Box](https://github.com/iiab/iiab) and [Kiwix](https://kiwix.org) with ready config, scripts, and a custom homepage.

### Hardware

| Part | Notes |
|---|---|
| Raspberry Pi 5 (4 GB or 8 GB) | Only supported target (`Raspberry Pi OS Lite 64-bit`; no x86/other SBC support) |
| M.2 NVMe HAT + NVMe SSD (256 GB+) | Content (`/library`) |
| microSD (32 GB+) | OS |
| 5V/5A USB-C PSU | Official recommended |
| Active cooler | Pi 5 + SSD run hot |
| Ethernet cable | Recommended for install |
| RTC battery (optional) | Keeps offline time (e.g. official SC1163) |

> **RTC:** Without NTP, power loss resets the clock unless a battery is on J5 (BAT). For official rechargeable Panasonic ML-2020 (SC1163), add `dtparam=rtc_bbat_vchg=3000000` to `/boot/firmware/config.txt`. *Never enable for non-rechargeable CR2032 cells.*

<img width="572" height="774" alt="Screenshot 2026-10-30 at 23 22 21" src="https://github.com/user-attachments/assets/0f8cf21f-2407-4346-a9ec-e466cc926ade" />

### Installation

1. **OS:** Flash **Raspberry Pi OS Lite (64-bit)** via Raspberry Pi Imager (enable SSH, set user/password). Boot with SSD attached and Ethernet plugged in.
2. **Update & clone:**
   ```bash
   sudo apt update && sudo apt full-upgrade -y
   sudo apt install -y git
   git clone https://github.com/schematrix/HAS_Prepper_Disk.git
   cd HAS_Prepper_Disk
   chmod +x install.sh scripts/*.sh
   ```
3. **Mount SSD at `/library`:** Find device via `lsblk` (usually `nvme0n1`). Non-ext4 disks are formatted after confirmation.
   ```bash
   sudo ./scripts/setup-ssd.sh /dev/nvme0n1
   ```
4. **Install (30–60 min):** Prompts for hotspot SSID/password, installs IIAB. If stopped or rebooted, re-run to resume.
   ```bash
   sudo ./install.sh
   ```
   IIAB prompts: `iiab-admin` password (`http://<pi-ip>/admin` — save it), keypress confirming re-run safety, and Enter to reboot. Re-run `sudo ./install.sh` post-reboot to install the homepage.
5. **Download content (~160 GB default, resumable):** Edit `config/content.conf`, then run (resolves latest Kiwix ZIMs, checks free space, verifies SHA-256; aborts if configured SSD isn't mounted — run `sudo mount /library` first):
   ```bash
   sudo ./scripts/download-content.sh
   ```
6. **Maps:** At `http://<pi-ip>/admin` (`iiab-admin`) → **Install Content** → Maps.
7. **Use:** Join hotspot, open **http://box.lan/home**.

### Optional: USB Wi-Fi internet

Built-in Wi-Fi is hotspot-only. For temporary internet without Ethernet, use a USB Wi-Fi adapter (e.g. MediaTek MT7601U, works out of the box) in a **black USB 2.0 port** (blue USB 3.0 interferes with 2.4 GHz).
```bash
ssh user@10.10.10.10   # from hotspot
nmcli device wifi list ifname wlan1
sudo nmcli device wifi connect "NETWORK_NAME" password "PASSWORD" ifname wlan1 name temp-wifi
sudo nmcli connection delete temp-wifi   # when done
```
**Never run `sudo iiab-network` with a USB Wi-Fi adapter plugged in** — it may move the hotspot to it.

### Health & offline ZIM verification

- `scripts/disk-health.sh` runs every 6 h and 5 min post-boot (manual: `sudo ./scripts/disk-health.sh`). Shows a red homepage banner on: `/library` read-only/FS errors, SMART fail/pre-fail or NVMe ≥90% wear (skipped silently on unsupported USB adapters), disk ≥95% full, or current/past under-voltage.
- `download-content.sh` saves `.zim.sha256` sidecars (copy them alongside archives). Verify offline (skips `.part`; exits `0` pass, `1` fail, `2` cannot start / no complete ZIMs; falls back to `zimcheck` from `sudo apt install zim-tools`):
  ```bash
  ./scripts/verify-content.sh                  # /library/zims/content
  ./scripts/verify-content.sh /media/backup    # dir or single .zim
  ```

### Repo layout

```
install.sh                   main installer
scripts/setup-ssd.sh         mounts SSD at /library
scripts/download-content.sh  downloads/updates Kiwix ZIMs
scripts/install-homepage.sh  installs custom homepage
scripts/status.sh            read-only health check
scripts/verify-content.sh    offline ZIM checksum check
scripts/disk-health.sh       disk/power check (saglik/: systemd timer)
config/iiab-overrides.yml    IIAB settings
config/content.conf          content list
www/home/index.html          homepage
www/home/acil.html           TR emergency page (AFAD, EPA)
```

### Troubleshooting

Run read-only check first (no sudo; checks SD/SSD space, web/Kiwix/hotspot/DHCP, bridge, missing/unindexed `config/content.conf` ZIMs, `.part`, CPU temp, under-voltage; exits `1` on issue, cron-safe):
```bash
./scripts/status.sh
```
- **`ssh user@hostname.local` fails post-install:** IIAB renames host to `box`. Use `ssh user@box.local`, IP (`arp -a` / router list), or over hotspot `ssh user@10.10.10.10`.
- **Chromium profile locked:** Click "Unlock Profile" or `rm -f ~/.config/chromium/Singleton*`.
- **No hotspot:** Over Ethernet check `sudo iiab-diagnostics` and confirm `/etc/iiab/install-flags/iiab-complete` exists.
- **Map downloads fail (`connection reset by peer`):** `contabostorage.com` is blocked in some countries (e.g. Turkey). Use Cloudflare WARP temporarily:
  ```bash
  curl -fsSL https://pkg.cloudflareclient.com/pubkey.gpg | sudo gpg --yes --dearmor -o /usr/share/keyrings/cloudflare-warp-archive-keyring.gpg
  echo "deb [signed-by=/usr/share/keyrings/cloudflare-warp-archive-keyring.gpg] https://pkg.cloudflareclient.com/ $(. /etc/os-release; echo $VERSION_CODENAME) main" | sudo tee /etc/apt/sources.list.d/cloudflare-client.list
  sudo apt update && sudo apt install -y cloudflare-warp
  warp-cli --accept-tos registration new && warp-cli --accept-tos connect
  warp-cli --accept-tos disconnect   # after downloads
  ```
- **Book collections stuck loading** (Water Treatment, Knots, Food for Preppers, Post-Disaster, Medicine): iPhone Safari private tabs and captive portal block IndexedDB; open in a normal Safari tab.
- **`invalid WPA passphrase length`:** Must be 8–63 chars. Fix `hostapd_password` (`/etc/iiab/local_vars.yml`) and `wpa_passphrase` (`/etc/hostapd/hostapd.conf`), then `sudo systemctl restart hostapd`.
- **Hotspot visible, "incorrect password" / drops every ~4 s:** Check `sudo journalctl -u hostapd` ("associated → disassociated") and bridge: `ip -br addr show br0` and `bridge link`. If `br0` is DOWN and `wlan0` `state disabled`, empty `/etc/netplan/90-NM-*.yaml` (from `nmcli`) removed the bridge. Fix (expect `br0` UP `10.10.10.10`, `wlan0` `state forwarding`):
  ```bash
  sudo mkdir -p /root/netplan-bak && sudo mv /etc/netplan/90-NM-*.yaml /root/netplan-bak/
  sudo nmcli connection add type bridge ifname br0 con-name iiab-br0 ipv4.method manual ipv4.addresses 10.10.10.10/24 ipv6.method disabled bridge.stp no connection.autoconnect yes
  sudo nmcli connection up iiab-br0
  sudo systemctl restart hostapd dnsmasq
  ```
- **Restore original homepage:** `sudo cp /library/www/html/home/index.html.iiab-original /library/www/html/home/index.html`

### License

Scripts & homepage: [MIT License](LICENSE). IIAB, Kiwix, and downloaded content (Wikipedia, OpenStreetMap, etc.) keep their own licenses. Not affiliated with IIAB or Kiwix.

---

## Türkçe

Raspberry Pi 5 üzerinde çevrimdışı bilgi arşivi (Wikipedia, harita, tıp, tamir rehberleri); kendi Wi-Fi ağı üzerinden sunulur. [Internet-in-a-Box](https://github.com/iiab/iiab) ve [Kiwix](https://kiwix.org) üzerine hazır ayar, betik ve özel ana sayfa ekler.

### Donanım

| Parça | Not |
|---|---|
| Raspberry Pi 5 (4 GB veya 8 GB) | Tek desteklenen hedef (`Raspberry Pi OS Lite 64-bit`; x86/diğer kart desteği yok) |
| M.2 NVMe HAT + NVMe SSD (256 GB+) | İçerik (`/library`) |
| microSD (32 GB+) | İşletim sistemi |
| 5V/5A USB-C adaptör | Resmi önerilir |
| Aktif soğutucu | Pi 5 + SSD ısınır |
| Ethernet kablosu | Kurulumda önerilir |
| RTC pili (isteğe bağlı) | Çevrimdışı saat (örn. resmi SC1163) |

> **RTC:** NTP yokken elektrik kesintisi saati sıfırlar; J5 (BAT) yuvasına pil önerilir. Resmi şarjlı Panasonic ML-2020 (SC1163) için `/boot/firmware/config.txt` dosyasına `dtparam=rtc_bbat_vchg=3000000` ekleyin. *Şarj edilmeyen CR2032'de kesinlikle açmayın.*

### Kurulum

1. **OS:** Raspberry Pi Imager ile **Raspberry Pi OS Lite (64-bit)** yazın (SSH açık, kullanıcı/şifre). SSD ve Ethernet takılı başlatın.
2. **Güncelle ve indir:**
   ```bash
   sudo apt update && sudo apt full-upgrade -y
   sudo apt install -y git
   git clone https://github.com/schematrix/HAS_Prepper_Disk.git
   cd HAS_Prepper_Disk
   chmod +x install.sh scripts/*.sh
   ```
3. **SSD'yi `/library`'ye bağla:** Diski `lsblk` ile bulun (genelde `nvme0n1`). ext4 değilse onay alarak formatlar.
   ```bash
   sudo ./scripts/setup-ssd.sh /dev/nvme0n1
   ```
4. **Kur (30–60 dk):** Wi-Fi adı/şifresi ister, IIAB kurar. Yarıda kalırsa aynı komutu tekrar çalıştırın.
   ```bash
   sudo ./install.sh
   ```
   IIAB soruları: `iiab-admin` şifresi (`http://<pi-ip>/admin`, not edin), tekrar çalıştırma onayı, sonunda yeniden başlatma için Enter. Açılış sonrası ana sayfa için `sudo ./install.sh` komutunu tekrar çalıştırın.
5. **İçerik indir (varsayılan ~160 GB, devam eder):** `config/content.conf` dosyasını düzenleyip çalıştırın (en yeni Kiwix ZIM'lerini bulur, alan kontrolü + SHA-256 yapar; SSD bağlı değilse durur — önce `sudo mount /library`):
   ```bash
   sudo ./scripts/download-content.sh
   ```
6. **Haritalar:** `http://<pi-ip>/admin` (`iiab-admin`) → **Install Content** → Haritalar.
7. **Kullanım:** Hotspot'a bağlanıp **http://box.lan/home** açın.

### İsteğe bağlı: USB Wi-Fi adaptörüyle internet

Dahili Wi-Fi yalnız hotspot içindir. Geçici internet için MediaTek MT7601U yongalı adaptörü **siyah USB 2.0** portuna takın (mavi USB 3.0, 2,4 GHz'de parazit yapar).
```bash
ssh kullanici@10.10.10.10   # hotspot üzerinden
nmcli device wifi list ifname wlan1
sudo nmcli device wifi connect "AG_ADI" password "SIFRE" ifname wlan1 name gecici-wifi
sudo nmcli connection delete gecici-wifi   # bitince
```
**Adaptör takılıyken asla `sudo iiab-network` çalıştırmayın** (hotspot'u taşıyabilir).

### Sağlık ve çevrimdışı ZIM doğrulama

- `scripts/disk-health.sh` 6 saatte bir ve açılıştan 5 dk sonra çalışır (elle: `sudo ./scripts/disk-health.sh`). Uyarılar: `/library` salt okunur/dosya sistemi hatası, SMART arıza/ön-arıza veya NVMe ≥%90 ömür (desteklemeyen USB adaptörde sessizce atlanır), ≥%95 doluluk, anlık/geçmiş düşük voltaj.
- `download-content.sh` `.zim.sha256` dosyasını saklar (elle kopyalarken yanında tutun). Doğrulama (`.part` atlanır; `0` geçti, `1` hata, `2` başlayamadı/tam ZIM yok; kayıt yoksa `zimcheck`, kurulum: `sudo apt install zim-tools`):
  ```bash
  ./scripts/verify-content.sh                  # /library/zims/content
  ./scripts/verify-content.sh /media/backup    # klasör veya tek .zim
  ```

### Repo yapısı

```
install.sh                   ana kurulum betiği
scripts/setup-ssd.sh         SSD'yi /library'ye bağlar
scripts/download-content.sh  Kiwix ZIM indirir/günceller
scripts/install-homepage.sh  özel ana sayfayı kurar
scripts/status.sh            salt okunur sağlık kontrolü
scripts/verify-content.sh    çevrimdışı ZIM sağlama kontrolü
scripts/disk-health.sh       disk/güç denetimi (saglik/: systemd zamanlayıcısı)
config/iiab-overrides.yml    IIAB ayarları
config/content.conf          indirilecek içerik listesi
www/home/index.html          ana sayfa
www/home/acil.html           TR acil durum sayfası (AFAD, EPA)
```

### Sorun giderme

Önce salt okunur kontrolü çalıştırın (sudo gerekmez; SD/SSD alanı, web/Kiwix/hotspot/DHCP, köprü, `config/content.conf` eksik/eklenmemiş ZIM'ler, `.part`, CPU sıcaklığı, düşük voltaj; sorunda `1` döner, cron uyumlu):
```bash
./scripts/status.sh
```
- **`ssh kullanici@hostname.local` çalışmıyor:** IIAB adı `box` yapar. `ssh kullanici@box.local`, IP (`arp -a` / modem) veya hotspot'ta `ssh kullanici@10.10.10.10` kullanın.
- **Chromium profil kilitli:** "Unlock Profile" veya `rm -f ~/.config/chromium/Singleton*`.
- **Hotspot yok:** Ethernet ile `sudo iiab-diagnostics` ve `/etc/iiab/install-flags/iiab-complete` dosyasını kontrol edin.
- **Harita indirme `connection reset by peer`:** `contabostorage.com` Türkiye gibi ülkelerde engelli. Geçici Cloudflare WARP:
  ```bash
  curl -fsSL https://pkg.cloudflareclient.com/pubkey.gpg | sudo gpg --yes --dearmor -o /usr/share/keyrings/cloudflare-warp-archive-keyring.gpg
  echo "deb [signed-by=/usr/share/keyrings/cloudflare-warp-archive-keyring.gpg] https://pkg.cloudflareclient.com/ $(. /etc/os-release; echo $VERSION_CODENAME) main" | sudo tee /etc/apt/sources.list.d/cloudflare-client.list
  sudo apt update && sudo apt install -y cloudflare-warp
  warp-cli --accept-tos registration new && warp-cli --accept-tos connect
  warp-cli --accept-tos disconnect   # bitince
  ```
- **Kitap koleksiyonları sürekli yükleniyor** (Su Arıtma, Düğümler, Gıda, Afet Sonrası, Tıp): iPhone Safari gizli sekme ve captive portal yerel DB'yi engeller; normal Safari sekmesinde açın.
- **`invalid WPA passphrase length`:** Şifre 8–63 karakter olmalı. `/etc/iiab/local_vars.yml` (`hostapd_password`) ve `/etc/hostapd/hostapd.conf` (`wpa_passphrase`) düzeltip `sudo systemctl restart hostapd`.
- **Hotspot var ama "hatalı şifre" / ~4 sn'de kopuyor:** `sudo journalctl -u hostapd` ("associated → disassociated") ve köprüyü kontrol edin: `ip -br addr show br0`, `bridge link`. `br0` DOWN ve `wlan0` `state disabled` ise `nmcli` `/etc/netplan/90-NM-*.yaml` dosyalarını boşaltmış demektir. Çözüm (sonuç: `br0` UP `10.10.10.10`, `wlan0` `state forwarding`):
  ```bash
  sudo mkdir -p /root/netplan-bak && sudo mv /etc/netplan/90-NM-*.yaml /root/netplan-bak/
  sudo nmcli connection add type bridge ifname br0 con-name iiab-br0 ipv4.method manual ipv4.addresses 10.10.10.10/24 ipv6.method disabled bridge.stp no connection.autoconnect yes
  sudo nmcli connection up iiab-br0
  sudo systemctl restart hostapd dnsmasq
  ```
- **Orijinal ana sayfaya dönüş:** `sudo cp /library/www/html/home/index.html.iiab-original /library/www/html/home/index.html`

### Lisans

Betikler ve ana sayfa: [MIT Lisansı](LICENSE). IIAB, Kiwix ve indirilen içerikler (Wikipedia, OpenStreetMap vb.) kendi lisanslarına tabidir; proje IIAB veya Kiwix ile bağlantılı değildir.

## Nace Drex içerik ön triyajı (isteğe bağlı) / Optional content pre-triage

`scripts/nace_content_triage.py` reads `config/content.conf` (active and commented candidate lines) and asks Nace Drex Max v2.5: `offline_arsive_uygun_mu`, `kategori` and `oncelik` (`yuksek/orta/dusuk/alma`). It is an online preparation helper only; it never changes `download-content.sh` or anything on the Pi. Only the Kiwix folder/file name and the comment note are sent. The API key is read from `NACE_API_KEY` only and never stored.

```bash
python3 scripts/nace_content_triage.py --dry-run                # no API call
export NACE_API_KEY="nace_sk_..." && python3 scripts/nace_content_triage.py
python3 scripts/nace_content_triage.py --sadece-adaylar --limit 4
python3 -m pytest tests/test_nace_content_triage.py -q          # offline tests
```
