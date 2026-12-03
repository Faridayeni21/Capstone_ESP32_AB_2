# Ringkasan uji crosstalk terkontrol - kaki kiri

Baris = sensor yang ditekan, kolom = sensor yang diamati. Nilai = respons kanal tersebut sebagai persen respons sensor yang ditekan. Tanda * = respons lebih besar dari 3 x SD idle kanal itu (benar-benar terlihat, bukan noise). Sensor 1-4 dan 5-8 berada di FDC yang berbeda (lihat alamat di judul kolom).

## Rekaman A (xt_A_kiri_final.log, isolated=0)


| Ditekan \ Diamati | S1 (2A/3) | S2 (2A/2) | S3 (2A/1) | S4 (2A/0) | S5 (2B/3) | S6 (2B/2) | S7 (2B/1) | S8 (2B/0) | Jumlah tekan |
|---|---|---|---|---|---|---|---|---|---|
| S1 (2A/3) | **100** (651.534) | -420,01 | 9,11 | -29,89 | 2,63 | -15,55 | 14,23 | -5,13 | 14 |
| S2 (2A/2) | -22,84 | **100** (2.497.096) | -15,49 | 16,87 | -0,93 | 0,98 | -3,35 | 1,20 | 18 |
| S3 (2A/1) | 119,40 | -447,38 | **100** (334.538) | 42,34 | -84,67 | -169,84 | -21,56 | -37,56 | 17 |
| S4 (2A/0) | -66,73 | 395,36* | -42,50 | **100** (861.346) | 36,52 | 48,99 | 6,64 | 19,59 | 12 |
| S5 (2B/3) | 108,65 | 491,58 | -70,18 | 100,32 | **100** (541.671) | 180,25 | 34,30 | 46,12 | 8 |
| S6 (2B/2) | -19,15 | 196,05 | -29,01 | 62,29 | 51,37 | **100** (1.029.996) | 110,58* | 25,96 | 15 |
| S7 (2B/1) | 88,52 | 100,33 | -24,56 | 23,42 | 530,00* | 217,73 | **100** (368.274) | 48,16 | 4 |
| S8 (2B/0) | -0,82 | -1,46 | 3,42 | 1,88 | 0,11 | 0,66 | 1,52 | **100** (2.089.576) | 9 |

SD idle per sensor (counts): S1 254.972, S2 1.017.683, S3 190.093, S4 253.679, S5 208.245, S6 456.298, S7 68.614, S8 101.969

## Rekaman B (xt_B_kiri_final.log, isolated=1)


| Ditekan \ Diamati | S1 (2A/3) | S2 (2A/2) | S3 (2A/1) | S4 (2A/0) | S5 (2B/3) | S6 (2B/2) | S7 (2B/1) | S8 (2B/0) | Jumlah tekan |
|---|---|---|---|---|---|---|---|---|---|
| S1 (2A/3) | **100** (49.507) | 19,54 | 2.385,67* | -38,87 | 47,76* | 418,76* | -18,42* | -64,95* | 3 |
| S2 (2A/2) | 96,77* | **100** (114.386) | 50,22* | -10,75 | 20,42* | 2.163,85* | 23,90* | -21,96* | 3 |
| S3 (2A/1) | 309,86* | 337,52* | **100** (41.478) | 2.371,60* | 43,05* | 189,12* | 106,34* | -37,55* | 3 |
| S4 (2A/0) | 1.128,34* | 15.799,82* | 110,85* | **100** (12.649) | 198,47* | 442,70* | 547,18* | -94,28* | 6 |
| S5 (2B/3) | 3.730,12* | 410,02* | 66,04* | 8,21 | **100** (58.565) | 178,66* | 295,47* | -20,15* | 3 |
| S6 (2B/2) | 242,79* | 140,72* | 51,85* | 32,74* | 25,35* | **100** (152.458) | 964,90* | 9,35* | 3 |
| S7 (2B/1) | 106,05* | 70,95* | 22,87* | 11,45* | 457,48* | 50,29* | **100** (352.929) | 19,64* | 3 |
| S8 (2B/0) | 4,52* | 1,99* | 0,08 | 0,21 | 0,88* | 1,22* | 1,51* | **100** (5.257.715) | 3 |

SD idle per sensor (counts): S1 1.923, S2 3.295, S3 3.721, S4 7.926, S5 4.077, S6 1.158, S7 814, S8 850

## Perbandingan antar-mode

| Rekaman | Median crosstalk FDC sama (%) | Maks FDC sama (%) | Median crosstalk beda FDC (%) | Maks beda FDC (%) | Sel signifikan (*) |
|---|---|---|---|---|---|
| A | 44,31 | 530,00 | 22,49 | 491,58 | 3 dari 56 |
| B | 73,53 | 15.799,82 | 58,40 | 3.730,12 | 50 dari 56 |

Cara membaca: on/off hanya mencegah dua FDC berosilasi bersamaan, jadi yang diharapkan turun adalah crosstalk **beda FDC**. Crosstalk antarsensor pada **FDC yang sama** berasal dari deformasi mekanik insole, kopling elektroda, atau efek tangan, dan tidak dihilangkan oleh on/off.
