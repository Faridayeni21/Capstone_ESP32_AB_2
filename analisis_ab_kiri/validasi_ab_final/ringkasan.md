# Ringkasan uji akuisisi FDC2214

Semua angka dihitung dari file rekaman berikut. Satuan: counts mentah FDC2214 (1 count respons aplikasi produksi = 2000 counts mentah). Filter offline: median 3 sampel + EMA tau = 0.10 s.

- **A**: `xt_A_kiri_final.log`; mode isolated=0, RCOUNT=2304, SETTLECOUNT=2048, I2C=400000 Hz, kode arus 0x2A=?, 0x2B=?; idle 37 s, segmen tekan 28 s
- **B**: `xt_B_kiri_final.log`; mode isolated=1, RCOUNT=2304, SETTLECOUNT=2048, I2C=400000 Hz, kode arus 0x2A=?, 0x2B=?; idle 36 s, segmen tekan 25 s

## 1. Laju akuisisi dan waktu baca

| Rekaman | FDC | Frame | Laju (Hz) | Selang median (ms) | Selang P95 (ms) | Seq hilang | Waktu baca FDC median/maks (ms) | Waktu frame median/maks (ms) |
|---|---|---|---|---|---|---|---|---|
| A | 0x2A | 13.052 | 50,00 | 20,00 | 20,29 | 0 | 2,42 / 2,43 | 5,87 / 6,70 |
| A | 0x2B | 13.052 | 50,00 | 20,00 | 20,29 | 0 | 2,42 / 2,43 | 5,87 / 6,70 |
| B | 0x2A | 11.207 | 50,00 | 20,00 | 20,32 | 0 | 8,64 / 8,65 | 18,34 / 19,17 |
| B | 0x2B | 11.205 | 49,99 | 20,00 | 20,32 | 2 | 8,62 / 8,63 | 18,34 / 19,17 |

## 2. Validitas dan warning per kanal (seluruh rekaman)

| Rekaman | Kanal | Frame | Terpakai (%) | Valid ketat (%) | Warning amplitudo | Watchdog | Error I2C |
|---|---|---|---|---|---|---|---|
| A | 0x2A CH0 | 13.052 | 100,0 | 0,0 | 13.052 | 0 | 0 |
| A | 0x2A CH1 | 13.052 | 100,0 | 0,0 | 13.052 | 0 | 0 |
| A | 0x2A CH2 | 13.052 | 100,0 | 11,2 | 11.587 | 0 | 0 |
| A | 0x2A CH3 | 13.052 | 100,0 | 71,2 | 3.764 | 0 | 0 |
| A | 0x2B CH0 | 13.052 | 100,0 | 10,4 | 11.689 | 0 | 0 |
| A | 0x2B CH1 | 13.052 | 100,0 | 95,3 | 617 | 0 | 0 |
| A | 0x2B CH2 | 13.052 | 100,0 | 0,7 | 12.960 | 0 | 0 |
| A | 0x2B CH3 | 13.052 | 100,0 | 4,3 | 12.496 | 0 | 0 |
| B | 0x2A CH0 | 11.207 | 100,0 | 0,0 | 11.207 | 0 | 0 |
| B | 0x2A CH1 | 11.207 | 100,0 | 0,0 | 11.207 | 0 | 0 |
| B | 0x2A CH2 | 11.207 | 100,0 | 0,0 | 11.207 | 0 | 0 |
| B | 0x2A CH3 | 11.207 | 100,0 | 95,4 | 521 | 0 | 0 |
| B | 0x2B CH0 | 11.205 | 100,0 | 0,0 | 11.205 | 0 | 0 |
| B | 0x2B CH1 | 11.205 | 100,0 | 94,9 | 567 | 0 | 0 |
| B | 0x2B CH2 | 11.205 | 100,0 | 0,0 | 11.205 | 0 | 0 |
| B | 0x2B CH3 | 11.205 | 100,0 | 4,5 | 10.702 | 0 | 0 |

## 3. Noise saat idle (tanpa beban)

SD = simpangan baku setelah tren linear dibuang. Drift = kemiringan tren. Puncak spektrum dicari pada 0,02-5 Hz.

| Rekaman | Kanal | Rerata raw | SD raw | SD (ppm) | SD terfilter | Drift (counts/menit) | Puncak-ke-puncak | Periode puncak (s) | Amplitudo puncak | RMS pita 0,02-0,5 Hz |
|---|---|---|---|---|---|---|---|---|---|---|
| A | 0x2A CH0 | 20.404.139 | 253.678,6 | 12.432,70 | 223.880,7 | -315.344,3 | 997.464 | 1,9 | 256.750,6 | 50.292,6 |
| A | 0x2A CH1 | 20.360.654 | 190.092,7 | 9.336,27 | 173.996,4 | -10.895,8 | 1.044.179 | 1,9 | 229.638,0 | 6.982,8 |
| A | 0x2A CH2 | 23.785.535 | 1.017.683,3 | 42.785,81 | 921.052,1 | 22.398,4 | 2.845.640 | 1,9 | 1.096.031,3 | 29.994,8 |
| A | 0x2A CH3 | 27.335.666 | 254.972,4 | 9.327,46 | 229.839,3 | -14.566,5 | 702.690 | 1,9 | 266.512,8 | 7.374,1 |
| A | 0x2B CH0 | 27.814.274 | 101.968,9 | 3.666,06 | 91.754,6 | -71.370,3 | 321.687 | 1,9 | 104.163,1 | 9.852,5 |
| A | 0x2B CH1 | 26.779.039 | 68.613,8 | 2.562,22 | 63.630,4 | -67.976,2 | 212.742 | 1,9 | 81.770,7 | 9.482,0 |
| A | 0x2B CH2 | 25.261.583 | 456.297,8 | 18.062,91 | 409.179,0 | -22.289,1 | 1.448.428 | 1,9 | 475.647,2 | 13.935,3 |
| A | 0x2B CH3 | 26.515.998 | 208.244,8 | 7.853,55 | 190.732,3 | -24.393,1 | 606.167 | 1,9 | 238.459,5 | 7.115,7 |
| B | 0x2A CH0 | 20.274.267 | 7.925,7 | 390,93 | 1.927,9 | -2.022,4 | 235.401 | 8,9 | 1.430,2 | 1.929,9 |
| B | 0x2A CH1 | 20.635.964 | 3.720,6 | 180,30 | 1.830,6 | -7.110,2 | 29.143 | 35,4 | 2.070,5 | 1.900,6 |
| B | 0x2A CH2 | 23.088.875 | 3.294,5 | 142,69 | 832,5 | -3.577,4 | 91.703 | 35,4 | 831,1 | 730,1 |
| B | 0x2A CH3 | 27.489.079 | 1.922,9 | 69,95 | 1.703,2 | -20.698,4 | 18.873 | 35,4 | 1.032,5 | 1.369,4 |
| B | 0x2B CH0 | 27.746.097 | 850,2 | 30,64 | 616,5 | -2.126,7 | 7.032 | 8,9 | 519,2 | 759,1 |
| B | 0x2B CH1 | 26.638.003 | 814,1 | 30,56 | 579,2 | 68,8 | 5.117 | 7,1 | 485,6 | 772,2 |
| B | 0x2B CH2 | 24.983.959 | 1.157,5 | 46,33 | 942,7 | 167,2 | 7.625 | 35,4 | 833,4 | 1.010,2 |
| B | 0x2B CH3 | 26.333.506 | 4.077,4 | 154,84 | 3.708,0 | -30.925,8 | 33.501 | 8,9 | 2.533,3 | 3.494,9 |

Median SD idle seluruh kanal:

- A: raw 230.961,7 counts, terfilter 207.306,5 counts
- B: raw 2.608,7 counts, terfilter 1.322,9 counts

## 4. Respons tekan-lepas

| Rekaman | Kanal | Jumlah tekan | Respons median (counts mentah) | Rentang | Setara counts aplikasi | SNR | SNR (dB) | Tambahan delay filter (ms) |
|---|---|---|---|---|---|---|---|---|
| A | 0x2A CH0 | 30 | 347.384 | 310.761-396.297 | 173,7 | 1 | 2,7 | 80 |
| B | 0x2A CH0 | 85 | 22.956 | 18.284-41.792 | 11,5 | 3 | 9,2 | 0 |

Catatan: SNR = respons tekan median / SD idle kanal yang sama. Delay filter = selisih waktu sinyal terfilter dan raw mencapai 50% respons tiap tekanan.

## 5. Tahapan raw -> baseline -> filter (kanal tekan)

Lihat tahapan_raw_baseline_filter.png (seluruh rekaman) dan tahapan_idle_zoom.png (idle diperbesar).

| Rekaman | Kanal | Baseline (counts) | SD idle raw | SD idle setelah baseline | SD idle setelah filter | Reduksi noise oleh filter |
|---|---|---|---|---|---|---|
| A | 0x2A CH0 | 20.358.265 | 253.678,6 | 253.678,6 | 223.880,7 | 12% |
| B | 0x2A CH0 | 20.272.545 | 7.925,7 | 7.925,7 | 1.927,9 | 76% |

Catatan: pengurangan baseline hanya menggeser sinyal ke nol (SD tidak berubah); yang menurunkan noise adalah tahap filter.
