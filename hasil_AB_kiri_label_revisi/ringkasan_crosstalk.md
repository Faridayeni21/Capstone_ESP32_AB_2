# Ringkasan uji crosstalk terkontrol - kaki kiri

Baris = sensor yang ditekan, kolom = sensor yang diamati. Nilai = respons kanal tersebut sebagai persen respons sensor yang ditekan. Tanda * = respons lebih besar dari 3 x SD idle kanal itu (ambang deskriptif). Alamat FDC tercantum pada label. Hasil persen eksploratif bila jumlah siklus otomatis berbeda dari percobaan.

## Rekaman A (xt_A_kiri_final.log, isolated=0)


| Ditekan \ Diamati | S1 (2A/1) | S2 (2B/2) | S3 (2A/0) | S4 (2A/2) | S5 (2A/3) | S6 (2B/1) | S7 (2B/3) | S8 (2B/0) | Jumlah tekan |
|---|---|---|---|---|---|---|---|---|---|
| S1 (2A/1) | **100** (1.225.236) | 7,12 | -7,09 | -29,24 | 2,91 | -7,11 | -7,97 | -2,91 | 3 |
| S2 (2B/2) | -10,08 | **100** (3.111.531) | 2,51 | 68,48 | -12,71 | 4,03 | 12,79 | 5,21 | 10 |
| S3 (2A/0) | -18,27 | 38,48 | **100** (1.560.276) | 173,78 | -31,15 | 6,87 | 19,18 | 9,93 | 6 |
| S4 (2A/2) | -8,25 | 3,28 | 0,32 | **100** (4.647.332) | -11,42 | -0,47 | 0,97 | 0,70 | 8 |
| S5 (2A/3) | 1,76 | 3,19 | 2,58 | 8,54 | **100** (2.358.796) | 5,87 | 2,69 | -0,79 | 9 |
| S6 (2B/1) | -2,39 | 8,72 | 6,37 | 15,06 | 15,97 | **100** (1.863.001) | 3,94 | -6,22 | 3 |
| S7 (2B/3) | -10,23 | 11,26 | 1,33 | 27,28 | 16,78 | 20,54* | **100** (1.872.934) | 1,84 | 7 |
| S8 (2B/0) | 3,42 | 0,66 | 1,88 | -1,46 | -0,82 | 1,52 | 0,11 | **100** (2.089.576) | 9 |

SD idle per sensor (counts): S1 190.093, S2 456.298, S3 253.679, S4 1.017.683, S5 254.972, S6 68.614, S7 208.245, S8 101.969

## Rekaman B (xt_B_kiri_final.log, isolated=1)


| Ditekan \ Diamati | S1 (2A/1) | S2 (2B/2) | S3 (2A/0) | S4 (2A/2) | S5 (2A/3) | S6 (2B/1) | S7 (2B/3) | S8 (2B/0) | Jumlah tekan |
|---|---|---|---|---|---|---|---|---|---|
| S1 (2A/1) | **100** (1.179.492) | 17,60* | -1,63 | 0,82 | 4,20* | -0,77* | 2,00* | -2,73* | 3 |
| S2 (2B/2) | 2,32* | **100** (2.472.200) | -0,50 | 4,62* | 4,47* | 1,11* | 0,93* | -1,03* | 3 |
| S3 (2A/0) | 4,19* | 7,95* | **100** (982.761) | 14,21* | 13,01* | 4,52* | 1,78* | -1,59* | 3 |
| S4 (2A/2) | 0,66* | 2,77* | 0,58 | **100** (1.997.588) | 7,15* | 3,46* | 1,21* | -0,58* | 3 |
| S5 (2A/3) | 1,79* | 4,78* | 0,25 | 10,95* | **100** (2.190.361) | 7,88* | 2,61* | -0,53* | 3 |
| S6 (2B/1) | 5,39* | 10,39* | 3,39* | 14,57* | 25,16* | **100** (1.472.489) | 2,61* | 0,97* | 3 |
| S7 (2B/3) | 5,01* | 10,97* | 2,50* | 15,48* | 23,13* | 21,84* | **100** (1.618.056) | 4,28* | 3 |
| S8 (2B/0) | 0,08 | 1,22* | 0,21 | 1,99* | 4,52* | 1,51* | 0,88* | **100** (5.257.715) | 3 |

SD idle per sensor (counts): S1 3.721, S2 1.158, S3 7.926, S4 3.295, S5 1.923, S6 814, S7 4.077, S8 850

## Perbandingan antar-mode

| Rekaman | Median crosstalk FDC sama (%) | Maks FDC sama (%) | Median crosstalk beda FDC (%) | Maks beda FDC (%) | Sel signifikan (*) |
|---|---|---|---|---|---|
| A | 6,65 | 173,78 | 6,12 | 68,48 | 1 dari 56 |
| B | 1,71 | 21,84 | 3,08 | 25,16 | 49 dari 56 |

Jika pemetaan mengikuti respons dominan, verifikasi dengan koneksi fisik sebelum menarik kesimpulan crosstalk.
