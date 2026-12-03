"""Analisis sweep arus penggerak FDC2214 (firmware diagnostik dengan FDC_IDLE_TUNING=ON).

Masukan: file .log dari `sensor_live_plot.py --log ...` yang memuat baris CAL_STEP dan CAL_CANDIDATE.

Contoh:
    python analisis_sweep.py --log rekaman/sweep_kanan.log --side RIGHT --out hasil_sweep_kanan

Keluaran: ringkasan_sweep.md, sweep_tabel.csv, sweep_peta.png
"""
import argparse
import csv
import os
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap

CURRENT_UA = [16, 18, 21, 25, 28, 33, 38, 44, 52, 60, 69, 81, 93, 108, 126, 146,
              169, 196, 228, 264, 307, 356, 413, 479, 555, 644, 747, 867, 1006, 1167, 1354, 1571]
# Kode arus firmware produksi (smart_insole_rtos.c, sweep idle 17 November 2026), urut FDC CH0..CH3.
PRODUCTION = {
    "LEFT": {"2A": [24, 28, 28, 22], "2B": [19, 19, 23, 23]},
    "RIGHT": {"2A": [26, 18, 28, 20], "2B": [22, 23, 27, 24]},
}
KEYS = [(a, c) for a in ("2A", "2B") for c in range(4)]


def kv(tokens):
    return dict(t.split("=", 1) for t in tokens if "=" in t)


def parse(path):
    steps, candidates, isolated = {}, {}, None
    with open(path, encoding="utf-8", errors="replace") as stream:
        for line in stream:
            text = line.rstrip("\r\n").split("\t", 1)[-1]
            if text.startswith("CAL_STEP "):
                d = kv(text.split()[1:])
                key = (d["addr"][2:].upper(), int(d["ch"]))
                steps[key, int(d["code"])] = dict(ua=int(d["ua"]), received=int(d["received"]), ok=int(d["ok"]),
                                                   amplitude=int(d["amplitude"]), watchdog=int(d["watchdog"]))
                isolated = d.get("isolated") == "1"
            elif text.startswith("CAL_CANDIDATE "):
                d = kv(text.split()[1:])
                candidates[(d["addr"][2:].upper(), int(d["ch"]))] = int(d["code"])
    return steps, candidates, isolated


def passing_bands(good):
    bands, start = [], None
    for code in range(33):
        if code < 32 and good[code]:
            start = code if start is None else start
        elif start is not None:
            bands.append((start, code - 1))
            start = None
    return bands


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--log", required=True)
    parser.add_argument("--side", choices=("LEFT", "RIGHT"), required=True)
    parser.add_argument("--out", default="hasil_sweep")
    args = parser.parse_args()
    steps, candidates, isolated = parse(args.log)
    if not steps:
        sys.exit("Tidak ada baris CAL_STEP. Pastikan firmware dibuild dengan FDC_IDLE_TUNING=ON dan rekaman dimulai sebelum sweep.")
    os.makedirs(args.out, exist_ok=True)
    production = PRODUCTION[args.side]
    lines = ["# Ringkasan sweep arus penggerak FDC2214", "",
             f"Rekaman: `{os.path.basename(args.log)}`; insole {args.side}; mode {'bergantian (isolated)' if isolated else 'kontinu'}; "
             "kondisi tanpa beban. Kode lolos = 10 dari 10 sampel valid (tanpa warning amplitudo/watchdog). "
             "Kandidat = kode tengah dari pita lolos terpanjang.", "",
             "| Kanal FDC | Pita kode lolos | Kandidat sweep (kode / µA) | Kode produksi (kode / µA) | Produksi di dalam pita lolos? | Kode dengan warning amplitudo |",
             "|---|---|---|---|---|---|"]
    rows = []
    for key in KEYS:
        good = [bool(steps.get((key, c)) and steps[key, c]["received"] == 10 and steps[key, c]["ok"] == 10) for c in range(32)]
        bands = passing_bands(good)
        band_text = ", ".join(f"{a}-{b}" if a != b else f"{a}" for a, b in bands) or "tidak ada"
        cand = candidates.get(key, -1)
        prod = production[key[0]][key[1]]
        amp_flags = [steps.get((key, c), {}).get("amplitude", 0) > 0 for c in range(32)]
        amp_codes = [c for c in range(32) if amp_flags[c]]
        amp_text = ", ".join(f"{a}-{b}" if a != b else f"{a}" for a, b in passing_bands(amp_flags)) or "tidak ada"
        cand_text = f"{cand} / {CURRENT_UA[cand]}" if cand >= 0 else "tidak ada"
        lines.append(f"| 0x{key[0]} CH{key[1]} | {band_text} | {cand_text} | {prod} / {CURRENT_UA[prod]} | "
                     f"{'ya' if good[prod] else 'tidak'} | {amp_text} |")
        rows.append([f"0x{key[0]} CH{key[1]}", band_text, cand, CURRENT_UA[cand] if cand >= 0 else "", prod,
                     CURRENT_UA[prod], good[prod], len(amp_codes)])
    with open(os.path.join(args.out, "ringkasan_sweep.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(args.out, "sweep_tabel.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["kanal", "pita_lolos", "kandidat_kode", "kandidat_uA", "kode_produksi", "produksi_uA",
                    "produksi_lolos", "jumlah_kode_warning_amplitudo"])
        for row in rows:
            w.writerow(row)
        w.writerow([])
        w.writerow(["kanal", "kode", "uA", "diterima", "valid", "warning_amplitudo", "watchdog"])
        for key in KEYS:
            for code in range(32):
                s = steps.get((key, code))
                if s:
                    w.writerow([f"0x{key[0]} CH{key[1]}", code, s["ua"], s["received"], s["ok"], s["amplitude"], s["watchdog"]])
    # Peta: 0 = tidak ada data, 1 = gagal/timeout, 2 = warning amplitudo, 3 = lolos.
    grid = np.zeros((len(KEYS), 32))
    for i, key in enumerate(KEYS):
        for code in range(32):
            s = steps.get((key, code))
            if not s:
                continue
            grid[i, code] = 3 if s["received"] == 10 and s["ok"] == 10 else 2 if s["amplitude"] > 0 else 1
    fig, ax = plt.subplots(figsize=(13, 4.2))
    cmap = ListedColormap(["#eeeeee", "#c94a3a", "#e8b04a", "#3b8f4a"])
    ax.imshow(grid, cmap=cmap, vmin=-0.5, vmax=3.5, aspect="auto")
    for i, key in enumerate(KEYS):
        prod = production[key[0]][key[1]]
        ax.add_patch(plt.Rectangle((prod - .5, i - .5), 1, 1, fill=False, edgecolor="black", lw=1.6))
        cand = candidates.get(key, -1)
        if cand >= 0:
            ax.plot(cand, i, marker="o", color="white", markeredgecolor="black", ms=6)
    ax.set_yticks(range(len(KEYS)), [f"0x{a} CH{c}" for a, c in KEYS])
    ax.set_xticks(range(32), [f"{c}\n{CURRENT_UA[c]}" for c in range(32)], fontsize=7)
    ax.set_xlabel("kode arus penggerak (baris bawah: µA)")
    ax.set_title(f"Sweep arus penggerak tanpa beban, insole {args.side}: hijau = lolos, kuning = warning amplitudo, "
                 "merah = gagal; kotak = kode produksi, bulatan = kandidat sweep", fontsize=9)
    fig.tight_layout()
    fig.savefig(os.path.join(args.out, "sweep_peta.png"), dpi=150)
    plt.close(fig)
    print(f"Selesai. Lihat {os.path.join(args.out, 'ringkasan_sweep.md')}")


if __name__ == "__main__":
    main()
