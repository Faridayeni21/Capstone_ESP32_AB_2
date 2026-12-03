# Diagnostik akuisisi FDC2214 Smart Insole

Paket uji untuk pembacaan dua FDC2214 pada setiap insole (8 kanal per kaki). Kaki kiri dan kanan memakai ESP32 masing-masing, sehingga ada dua port COM. Firmware diagnostik mengirim data lewat USB serial.

- `main/fdc2214_test.c`: pengaturan kode arus, waktu konversi, waktu stabilisasi, sweep arus, dan konversi kontinu atau bergantian (on/off). Grafik memakai alamat I2C dan kanal fisik FDC (0x2A/0x2B, CH0-CH3). Cocokkan kanal dengan label fisik pada PCB saat menyebut lokasi sensor.
- `main/i2c_scanner.c`: memeriksa respons alamat perangkat pada bus.
- `sensor_live_plot.py`: grafik raw counts dan hasil median 3 + EMA. Opsi `--log` menyimpan semua baris serial beserta waktu dan penanda. Judul jendela menampilkan port, sehingga jendela kiri dan kanan tidak tertukar.
- `sensor_baseline.py`: baseline tanpa beban untuk tampilan relatif. Nilai relatif ini tidak menyatakan tekanan dalam satuan fisik.
- `analisis_ab.py`: metrik dan grafik perbandingan mode kontinu vs bergantian (raw dan filter).
- `analisis_sweep.py`: tabel dan peta hasil sweep arus penggerak.

Kode arus mode tuning (`FDC_DEFAULT_DRIVE=OFF`) disamakan dengan firmware produksi (sweep idle 17 November 2026). Kode diagnostik sebelumnya tetap dicatat sebagai komentar di `fdc2214_test.c`.

## Persiapan (sekali)

```powershell
python -m pip install pyserial numpy matplotlib
mkdir rekaman
```

Buka ESP-IDF PowerShell di folder ini. Cek di Device Manager port COM untuk ESP kiri dan kanan. Contoh di bawah memakai **kiri = COM4, kanan = COM3**; sesuaikan.

Karena kiri dan kanan berbeda `INSOLE_SIDE`, setiap mode perlu dua build (folder `-left` dan `-right`). Satu port hanya boleh dibuka satu program: tutup grafik sebelum flash.

## Kondisi yang harus sama di semua rekaman

Insole, papan, daya, posisi insole di meja, posisi kabel (sebaiknya diselotip), dan cara menekan. Jangan memegang kabel atau papan selama rekaman. Kedua insole tanpa beban saat ESP dinyalakan.

## Protokol satu sesi rekaman (dua kaki bersamaan, sekitar 3 menit)

1. Build dan flash kedua ESP untuk mode yang diuji (perintah di bawah).
2. Buka dua terminal biasa (tidak harus ESP-IDF) di folder ini, lalu jalankan satu grafik per kaki, mis.:
   - `python .\sensor_live_plot.py --port COM4 --baud 921600 --log rekaman\B_bergantian_tuning_kiri.log`
   - `python .\sensor_live_plot.py --port COM3 --baud 921600 --log rekaman\B_bergantian_tuning_kanan.log`
3. Tunggu sampai kedua jendela menampilkan delapan grafik (sekitar 10 detik).
4. Ketik `idle` lalu klik **Tandai** di **kedua** jendela, berurutan. Jangan sentuh insole maupun kabel selama **120 detik** (2 menit). Dua menit cukup untuk SD, drift, dan spektrum; fluktuasi lambat dengan periode sampai sekitar 60 detik masih terlihat minimal dua siklus. Bila ingin melihat fluktuasi yang lebih lambat, perpanjang idle (tidak membebani perangkat).
5. Ketik `tekan`, klik **Tandai** di kedua jendela. Tekan-lepas **sensor tumit kanan** 10 kali (tekan sekitar 1 detik, lepas sekitar 1 detik), lalu **sensor tumit kiri** 10 kali dengan cara yang sama (total sekitar 40 detik). Catat panel mana yang merespons di tiap jendela.
6. Ketik `selesai`, klik **Tandai** di kedua jendela.
7. Aktifkan **Tampilkan filter** (biarkan **Grafik perubahan (%)** nonaktif) dan ambil screenshot kedua jendela, beri nama sama dengan file log.
8. Catat: tanggal, jam, port, mode, kode arus, dan kejadian khusus.
9. Tutup kedua grafik.

Total satu sesi sekitar 3 menit: 10 s menunggu grafik, 120 s idle, sekitar 40 s tekan, sisanya penandaan. Operasi kontinu beberapa menit masih dalam kondisi kerja normal FDC2214 dan ESP32; jeda antarsesi tidak wajib, tetapi beri waktu sekitar 1 menit setelah flash agar suhu papan stabil.

## Urutan pengujian

### 1. Scanner I2C (bukti chip terdeteksi, sekitar 3 menit)

```powershell
idf.py -B build-scanner -D I2C_SCANNER_TEST=ON build
idf.py -B build-scanner -p COM4 flash
idf.py -B build-scanner -p COM3 flash
```

Jalankan grafik untuk COM4 dan COM3 dengan `--baud 115200 --log rekaman\scanner_kiri.log` / `scanner_kanan.log`, biarkan sekitar 15 detik, lalu tutup. Baris `SCAN_SUMMARY` tersimpan di log.

### 2. Sweep arus penggerak (pengulangan sweep 17 November, mode bergantian, tanpa beban)

```powershell
idf.py -B build-sweep-left  -D INSOLE_SIDE=LEFT  -D FDC2214_TEST=ON -D FDC_ISOLATED_SCAN=ON -D FDC_DEFAULT_DRIVE=OFF -D FDC_IDLE_TUNING=ON -D FDC_FAST_UART=ON -D FDC_TARGET_HZ=50 -D FDC_I2C_HZ=400000 -D FDC_RCOUNT=2304 -D FDC_SETTLECOUNT=2048 -D FDC_READ_POLL_MS=1 build
idf.py -B build-sweep-right -D INSOLE_SIDE=RIGHT -D FDC2214_TEST=ON -D FDC_ISOLATED_SCAN=ON -D FDC_DEFAULT_DRIVE=OFF -D FDC_IDLE_TUNING=ON -D FDC_FAST_UART=ON -D FDC_TARGET_HZ=50 -D FDC_I2C_HZ=400000 -D FDC_RCOUNT=2304 -D FDC_SETTLECOUNT=2048 -D FDC_READ_POLL_MS=1 build
```

Sweep berjalan sekali tepat setelah ESP menyala, jadi urutannya per kaki: (1) flash `build-sweep-left` ke COM4; (2) buka grafik `python .\sensor_live_plot.py --port COM4 --baud 921600 --log rekaman\sweep_kiri.log`; (3) setelah grafik terhubung, tekan tombol **EN/RESET** pada ESP kiri agar sweep diulang dari awal dan seluruhnya terekam. Biarkan sampai log menulis `CAL_END` dan `CAL_RESULT` (sekitar 1-2 menit), insole tanpa beban. Ulangi untuk kanan (COM3, `build-sweep-right`, `sweep_kanan.log`). Kedua kaki boleh dijalankan bersamaan di dua jendela.

Hasil sweep hanya untuk analisis. Kode arus firmware produksi tidak diubah otomatis.

### 3. Mode A dan B, kode arus produksi (inti pengujian)

```powershell
# A: tanpa on/off (kedua FDC kontinu)
idf.py -B build-a-tuning-left  -D INSOLE_SIDE=LEFT  -D FDC2214_TEST=ON -D FDC_ISOLATED_SCAN=OFF -D FDC_DEFAULT_DRIVE=OFF -D FDC_IDLE_TUNING=OFF -D FDC_FAST_UART=ON -D FDC_TARGET_HZ=50 -D FDC_I2C_HZ=400000 -D FDC_RCOUNT=2304 -D FDC_SETTLECOUNT=2048 -D FDC_READ_POLL_MS=1 build
idf.py -B build-a-tuning-right -D INSOLE_SIDE=RIGHT -D FDC2214_TEST=ON -D FDC_ISOLATED_SCAN=OFF -D FDC_DEFAULT_DRIVE=OFF -D FDC_IDLE_TUNING=OFF -D FDC_FAST_UART=ON -D FDC_TARGET_HZ=50 -D FDC_I2C_HZ=400000 -D FDC_RCOUNT=2304 -D FDC_SETTLECOUNT=2048 -D FDC_READ_POLL_MS=1 build
idf.py -B build-a-tuning-left  -p COM4 flash
idf.py -B build-a-tuning-right -p COM3 flash
# lalu protokol sesi: rekaman\A_kontinu_tuning_kiri.log dan rekaman\A_kontinu_tuning_kanan.log

# B: dengan on/off (FDC bergantian)
idf.py -B build-b-tuning-left  -D INSOLE_SIDE=LEFT  -D FDC2214_TEST=ON -D FDC_ISOLATED_SCAN=ON -D FDC_DEFAULT_DRIVE=OFF -D FDC_IDLE_TUNING=OFF -D FDC_FAST_UART=ON -D FDC_TARGET_HZ=50 -D FDC_I2C_HZ=400000 -D FDC_RCOUNT=2304 -D FDC_SETTLECOUNT=2048 -D FDC_READ_POLL_MS=1 build
idf.py -B build-b-tuning-right -D INSOLE_SIDE=RIGHT -D FDC2214_TEST=ON -D FDC_ISOLATED_SCAN=ON -D FDC_DEFAULT_DRIVE=OFF -D FDC_IDLE_TUNING=OFF -D FDC_FAST_UART=ON -D FDC_TARGET_HZ=50 -D FDC_I2C_HZ=400000 -D FDC_RCOUNT=2304 -D FDC_SETTLECOUNT=2048 -D FDC_READ_POLL_MS=1 build
idf.py -B build-b-tuning-left  -p COM4 flash
idf.py -B build-b-tuning-right -p COM3 flash
# lalu protokol sesi: rekaman\B_bergantian_tuning_kiri.log dan rekaman\B_bergantian_tuning_kanan.log
```

### 4. Opsional: A dan B dengan kode arus default 0

Ulangi bagian 3 dengan `-D FDC_DEFAULT_DRIVE=ON`, folder build `...-default-left/right`, dan nama file `..._default_kiri/kanan.log`. Jangan membandingkan default di A dengan tuning di B.

### 5. Uji crosstalk terkontrol (tekan satu sensor, lihat sensor lain)

Tujuan: membuktikan bahwa tanpa on/off (A) menekan satu sensor ikut mengubah nilai sensor lain, dan bahwa mode bergantian (B) menghilangkannya. Pakai build `a-tuning` dan `b-tuning` yang sama dengan bagian 3. Satu rekaman = **satu kaki, satu mode**, sekitar 3 menit, jadi total 4 rekaman (A kiri, B kiri, A kanan, B kanan).

Persiapan:
- Tekan dengan **benda nonkonduktif** berujung kecil dan datar (mis. penghapus di ujung pensil, tutup botol plastik). Jari yang mendekat ke elektroda mengubah kapasitansi tanpa ditekan dan bisa terbaca sebagai crosstalk palsu. Tangan yang tidak menekan jauhkan dari insole.
- Pakai benda, posisi, dan kira-kira gaya yang sama untuk semua sensor dan kedua mode. Bila ada, pakai beban yang sama (mis. 1 kg) agar tekanannya terkontrol.
- Tandai pusat elektroda S1-S8 di insole (lihat gambar penomoran) supaya tidak menekan di antara dua sensor.

Protokol per rekaman:
1. Flash mode yang diuji ke ESP kaki tersebut, lalu buka grafik, mis. `python .\sensor_live_plot.py --port COM4 --baud 921600 --log rekaman\xt_A_kiri.log`.
2. Tunggu grafik muncul (sekitar 10 s). Ketik `idle`, klik **Tandai**, jangan sentuh selama **30 s**.
3. Ketik `S1`, klik **Tandai**, lalu tekan-lepas sensor 1 sebanyak **3 kali** (tekan sekitar 2 s, lepas sekitar 2 s).
4. Ulangi untuk `S2` sampai `S8`. Selalu tandai dulu, baru tekan. Penanda harus persis `S1`...`S8`.
5. Ketik `selesai`, klik **Tandai**, ambil screenshot, tutup grafik.

Nama file: `xt_A_kiri.log`, `xt_B_kiri.log`, `xt_A_kanan.log`, `xt_B_kanan.log`.

Analisis (per kaki, `--side` wajib karena pemetaan S1-S8 ke kanal berbeda antara kiri dan kanan):

```powershell
python .\analisis_crosstalk.py --side LEFT  --rekaman A=rekaman\xt_A_kiri.log  B=rekaman\xt_B_kiri.log  --out hasil_xt_kiri
python .\analisis_crosstalk.py --side RIGHT --rekaman A=rekaman\xt_A_kanan.log B=rekaman\xt_B_kanan.log --out hasil_xt_kanan
```

Keluaran: `ringkasan_crosstalk.md` (matriks crosstalk 8 x 8 dalam persen, tanda * bila lebih besar dari 3 x SD idle, serta perbandingan A vs B), `crosstalk_matriks.csv`, `crosstalk_matriks.png` (peta warna A dan B), dan `crosstalk_jejak.png` (sinyal 8 sensor sepanjang sesi, skala Y sama untuk A dan B).

Cara membaca: on/off mencegah dua FDC berosilasi bersamaan, jadi yang diharapkan turun pada mode B adalah crosstalk **beda FDC** (sensor 1-4 terhadap 5-8). Crosstalk antarsensor dalam **FDC yang sama** berasal dari deformasi mekanik insole, kopling antarelektroda, atau tangan, dan tidak dihilangkan oleh on/off.

## Analisis

Bandingkan A dan B **per kaki** (kanal kiri dan kanan adalah sensor yang berbeda):

```powershell
python .\analisis_ab.py --rekaman A=rekaman\A_kontinu_tuning_kiri.log  B=rekaman\B_bergantian_tuning_kiri.log  --out hasil_ab_tuning_kiri
python .\analisis_ab.py --rekaman A=rekaman\A_kontinu_tuning_kanan.log B=rekaman\B_bergantian_tuning_kanan.log --out hasil_ab_tuning_kanan
python .\analisis_sweep.py --log rekaman\sweep_kiri.log  --side LEFT  --out hasil_sweep_kiri
python .\analisis_sweep.py --log rekaman\sweep_kanan.log --side RIGHT --out hasil_sweep_kanan
```

`analisis_ab.py` menghasilkan `ringkasan.md` (laju, waktu baca, validitas/warning, noise idle, puncak spektrum, respons tekan, SNR, delay filter), `metrik_kanal.csv`, `idle_jejak.png`, `idle_spektrum.png`, `idle_sd.png`, `tekan_raw_filter.png`, serta dua grafik tahapan pengolahan: `tahapan_raw_baseline_filter.png` (seluruh rekaman) dan `tahapan_idle_zoom.png` (bagian idle diperbesar). Kedua grafik tahapan berisi tiga baris (1. raw dengan garis baseline, 2. setelah baseline = baseline - raw, 3. setelah filter median 3 + EMA) dan satu kolom per rekaman, jadi A (tanpa on/off) dan B (dengan on/off) tampil berdampingan dengan skala Y yang sama. Raw, baseline, dan filter dihitung dari rekaman yang sama, jadi tidak perlu rekaman terpisah per tahap. Kanal tekan dipilih otomatis; paksa dengan `--press-key 2B/0` bila perlu. `analisis_crosstalk.py` dijelaskan pada bagian 5. `analisis_sweep.py` menghasilkan `ringkasan_sweep.md`, `sweep_tabel.csv`, dan `sweep_peta.png`.

## Setelah uji

Flash kembali firmware produksi (BLE/UDP) yang sesuai dengan tiap insole.

## Dokumentasi dan bukti

Simpan folder `rekaman/` (log + screenshot + catatan) dan semua folder `hasil_*`. Buat cadangan di dua tempat (mis. Google Drive dan GitHub) supaya tidak hilang lagi. Log memuat waktu tiap baris dan penanda, sehingga dapat dipakai sebagai bukti pelaksanaan uji. Bila diunggah ke GitHub, unggah dari akun sendiri; hasil build dan `sdkconfig` tetap diabaikan oleh `.gitignore`. Jelaskan pekerjaan yang benar-benar dilakukan, termasuk bila memakai source bersama dari tim atau alat bantu.
