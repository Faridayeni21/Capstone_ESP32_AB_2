"""Analisis uji crosstalk terkontrol: tekan satu sensor, lihat respons sensor lain.

Satu rekaman = satu kaki, satu mode. Penanda yang dipakai (tombol "Tandai" di grafik):
    idle   -> insole tanpa beban, jangan disentuh (sekitar 30 s)
    S1     -> tekan-lepas sensor 1 sebanyak 3 kali
    S2 ... S8
    selesai

Contoh (kaki kiri, mode A tanpa on/off dan B dengan on/off):
    python analisis_crosstalk.py --side LEFT --rekaman A=rekaman/xt_A_kiri.log B=rekaman/xt_B_kiri.log --out hasil_xt_kiri

Keluaran di folder --out:
    ringkasan_crosstalk.md     matriks crosstalk (%) per mode + ringkasan A vs B
    crosstalk_matriks.csv      angka lengkap (counts mentah dan %)
    crosstalk_matriks.png      peta warna matriks A dan B berdampingan
    crosstalk_jejak.png        sinyal 8 sensor sepanjang sesi, A dan B berdampingan

Definisi:
    respons kanal j saat sensor k ditekan = median(raw_j saat lepas) - median(raw_j saat tekan)
    crosstalk (%) = respons kanal j / respons kanal yang ditekan x 100
    Fase tekan/lepas ditentukan dari kanal sensor yang ditekan (setelah median 3 + EMA).
Satuan counts mentah FDC2214. 1 count aplikasi = 2000 counts mentah.
"""
import argparse
import csv
import os
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from analisis_ab import parse_log, channel_series, median_ema, fmt, key_name, PRODUCTION_DIVISOR

# Pemetaan nomor sensor -> kanal fisik (Tabel pemetaan, uji tekan 17 November 2026).
MAPPING = {
    "LEFT": {1: ("2A", 3), 2: ("2A", 2), 3: ("2A", 1), 4: ("2A", 0),
             5: ("2B", 3), 6: ("2B", 2), 7: ("2B", 1), 8: ("2B", 0)},
    "RIGHT": {1: ("2B", 0), 2: ("2B", 1), 3: ("2B", 2), 4: ("2B", 3),
              5: ("2A", 0), 6: ("2A", 1), 7: ("2A", 2), 8: ("2A", 3)},
}
SENSORS = list(range(1, 9))
PRESS_FRACTION, RELEASE_FRACTION = 0.5, 0.2


def sensor_label(side, s):
    a, c = MAPPING[side][s]
    return f"S{s} ({a}/{c})"


def segments(marks, end):
    """Kembalikan {'idle': (t0, t1), 1: (t0, t1), ...} dari penanda."""
    out = {}
    for i, (t, text) in enumerate(marks):
        stop = marks[i + 1][0] if i + 1 < len(marks) else end
        name = text.strip().lower()
        if name == "idle":
            out["idle"] = (t, stop)
        elif name.startswith("s") and name[1:].isdigit() and int(name[1:]) in SENSORS:
            out[int(name[1:])] = (t, stop)
    return out


def press_phases(t, x, tau):
    """Status per sampel kanal yang ditekan: 1 tekan, 0 lepas, nan transisi."""
    f = median_ema(t, x, tau)
    ok = np.isfinite(f)
    if ok.sum() < 20:
        return None, 0, f
    top = np.nanpercentile(f, 95)           # lepas = nilai tinggi (raw turun saat ditekan)
    drop = top - f
    full = np.nanpercentile(drop, 99)
    if not full > 0:
        return None, 0, f
    state = np.full(len(f), np.nan)
    state[drop >= PRESS_FRACTION * full] = 1.0
    state[drop <= RELEASE_FRACTION * full] = 0.0
    pressed = np.nan_to_num(state, nan=0.0) > 0.5
    count = int(np.sum(np.diff(pressed.astype(int)) == 1) + (1 if pressed[0] else 0))
    return state, count, f


def classify(t_ref, state, t):
    """Pindahkan status tekan/lepas ke stempel waktu kanal lain (tetangga terdekat)."""
    idx = np.clip(np.searchsorted(t_ref, t), 1, len(t_ref) - 1)
    left, right = t_ref[idx - 1], t_ref[idx]
    idx = np.where(np.abs(t - left) <= np.abs(right - t), idx - 1, idx)
    return state[idx]


def analyse(label, path, side, tau):
    frames, marks, _, info = parse_log(path)
    hosts = [r[0] for a in ("2A", "2B") for r in frames[a]]
    if not hosts:
        sys.exit(f"{path}: tidak ada baris F1. Pastikan firmware FDC2214_TEST dan opsi --log dipakai.")
    end = max(hosts) + 1
    seg = segments(marks, end)
    missing = [s for s in SENSORS if s not in seg]
    idle_sd = {}
    if "idle" in seg:
        for s in SENSORS:
            t, x = channel_series(frames, MAPPING[side][s], *seg["idle"])
            ok = np.isfinite(x)
            if ok.sum() > 20:
                coef = np.polyfit(t[ok], x[ok], 1)
                idle_sd[s] = float(np.std(x[ok] - np.polyval(coef, t[ok])))
    matrix = np.full((8, 8), np.nan)      # % crosstalk
    counts = np.full((8, 8), np.nan)      # respons counts mentah
    presses = {}
    for k in SENSORS:
        if k not in seg:
            continue
        t_k, x_k = channel_series(frames, MAPPING[side][k], *seg[k])
        state, n, _ = press_phases(t_k, x_k, tau)
        presses[k] = n
        if state is None:
            continue
        for j in SENSORS:
            t_j, x_j = channel_series(frames, MAPPING[side][j], *seg[k])
            if len(t_j) < 10:
                continue
            st = classify(t_k, state, t_j)
            rel, prs = x_j[(st == 0) & np.isfinite(x_j)], x_j[(st == 1) & np.isfinite(x_j)]
            if len(rel) > 5 and len(prs) > 5:
                counts[k - 1, j - 1] = float(np.median(rel) - np.median(prs))
        own = counts[k - 1, k - 1]
        if np.isfinite(own) and own != 0:
            matrix[k - 1] = 100.0 * counts[k - 1] / own
    return dict(label=label, path=path, info=info, frames=frames, seg=seg, missing=missing,
                idle_sd=idle_sd, matrix=matrix, counts=counts, presses=presses)


def same_fdc(side, j, k):
    return MAPPING[side][j][0] == MAPPING[side][k][0]


def group_stats(r, side):
    same, cross = [], []
    for k in SENSORS:
        for j in SENSORS:
            v = r["matrix"][k - 1, j - 1]
            if j == k or not np.isfinite(v):
                continue
            (same if same_fdc(side, j, k) else cross).append(abs(v))
    pick = lambda v: (float(np.median(v)), float(np.max(v))) if v else (float("nan"), float("nan"))
    return pick(same), pick(cross)


def significant(r, j, k):
    sd = r["idle_sd"].get(j)
    v = r["counts"][k - 1, j - 1]
    return sd is not None and np.isfinite(v) and abs(v) > 3 * sd


def write_report(results, args):
    side = args.side
    lines = [f"# Ringkasan uji crosstalk terkontrol - kaki {'kiri' if side == 'LEFT' else 'kanan'}", "",
             "Baris = sensor yang ditekan, kolom = sensor yang diamati. Nilai = respons kanal tersebut sebagai "
             "persen respons sensor yang ditekan. Tanda * = respons lebih besar dari 3 x SD idle kanal itu "
             "(benar-benar terlihat, bukan noise). Sensor 1-4 dan 5-8 berada di FDC yang berbeda (lihat alamat di judul kolom).", ""]
    for r in results:
        mode = r["info"].get("isolated", "?")
        lines += [f"## Rekaman {r['label']} ({os.path.basename(r['path'])}, isolated={mode})", ""]
        if r["missing"]:
            lines.append(f"Penanda tidak ditemukan untuk: {', '.join('S%d' % s for s in r['missing'])}")
        if "idle" not in r["seg"]:
            lines.append("Penanda idle tidak ada; uji signifikansi (*) tidak dihitung.")
        head = "| Ditekan \\ Diamati | " + " | ".join(sensor_label(side, s) for s in SENSORS) + " | Jumlah tekan |"
        lines += ["", head, "|" + "---|" * 10]
        for k in SENSORS:
            cells = []
            for j in SENSORS:
                v = r["matrix"][k - 1, j - 1]
                if j == k:
                    cells.append(f"**100** ({fmt(r['counts'][k - 1, j - 1], 0)})" if np.isfinite(v) else "-")
                else:
                    cells.append((fmt(v, 2) + ("*" if significant(r, j, k) else "")) if np.isfinite(v) else "-")
            lines.append(f"| {sensor_label(side, k)} | " + " | ".join(cells) + f" | {r['presses'].get(k, 0)} |")
        lines.append("")
        lines.append("SD idle per sensor (counts): " + ", ".join(
            f"S{s} {fmt(r['idle_sd'][s], 0)}" for s in SENSORS if s in r["idle_sd"]))
        lines.append("")
    lines += ["## Perbandingan antar-mode", "",
              "| Rekaman | Median crosstalk FDC sama (%) | Maks FDC sama (%) | Median crosstalk beda FDC (%) | Maks beda FDC (%) | Sel signifikan (*) |",
              "|---|---|---|---|---|---|"]
    for r in results:
        (ms, xs), (mc, xc) = group_stats(r, side)
        n_sig = sum(significant(r, j, k) for k in SENSORS for j in SENSORS if j != k)
        lines.append(f"| {r['label']} | {fmt(ms, 2)} | {fmt(xs, 2)} | {fmt(mc, 2)} | {fmt(xc, 2)} | {n_sig} dari 56 |")
    lines += ["", "Cara membaca: on/off hanya mencegah dua FDC berosilasi bersamaan, jadi yang diharapkan turun "
              "adalah crosstalk **beda FDC**. Crosstalk antarsensor pada **FDC yang sama** berasal dari "
              "deformasi mekanik insole, kopling elektroda, atau efek tangan, dan tidak dihilangkan oleh on/off."]
    with open(os.path.join(args.out, "ringkasan_crosstalk.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(args.out, "crosstalk_matriks.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["rekaman", "sensor_ditekan", "sensor_diamati", "fdc_sama", "respons_counts",
                    "respons_counts_aplikasi", "crosstalk_pct", "sd_idle_diamati", "signifikan"])
        for r in results:
            for k in SENSORS:
                for j in SENSORS:
                    v = r["counts"][k - 1, j - 1]
                    w.writerow([r["label"], k, j, int(same_fdc(side, j, k)),
                                round(v, 1) if np.isfinite(v) else "",
                                round(v / PRODUCTION_DIVISOR, 3) if np.isfinite(v) else "",
                                round(r["matrix"][k - 1, j - 1], 3) if np.isfinite(r["matrix"][k - 1, j - 1]) else "",
                                round(r["idle_sd"].get(j, float("nan")), 1), int(significant(r, j, k))])


def make_figures(results, args):
    side = args.side
    labels = [sensor_label(side, s) for s in SENSORS]
    off = [abs(r["matrix"][k, j]) for r in results for k in range(8) for j in range(8)
           if k != j and np.isfinite(r["matrix"][k, j])]
    lim = max(1.0, float(np.percentile(off, 99))) if off else 1.0
    # Group boundary: sensor 1-4 dan 5-8 berada di FDC berbeda pada kedua kaki.
    fig, axes = plt.subplots(1, len(results), figsize=(6.4 * len(results), 5.8), squeeze=False)
    for ax, r in zip(axes[0], results):
        m = r["matrix"].copy()
        np.fill_diagonal(m, np.nan)
        im = ax.imshow(m, cmap="RdBu_r", vmin=-lim, vmax=lim)
        for k in range(8):
            for j in range(8):
                if k == j:
                    ax.text(j, k, "100", ha="center", va="center", fontsize=7, color="#888")
                elif np.isfinite(r["matrix"][k, j]):
                    v = r["matrix"][k, j]
                    star = "*" if significant(r, j + 1, k + 1) else ""
                    ax.text(j, k, f"{v:.1f}{star}", ha="center", va="center", fontsize=7,
                            color="white" if abs(v) > 0.6 * lim else "black")
        ax.axhline(3.5, color="black", lw=1.2)
        ax.axvline(3.5, color="black", lw=1.2)
        ax.set_xticks(range(8), labels, rotation=45, ha="right", fontsize=8)
        ax.set_yticks(range(8), labels, fontsize=8)
        ax.set_xlabel("sensor yang diamati")
        ax.set_ylabel("sensor yang ditekan")
        (_, _), (mc, _) = group_stats(r, side)
        ax.set_title(f"{r['label']} (isolated={r['info'].get('isolated', '?')})\n"
                     f"median crosstalk beda FDC {mc:.2f}%", fontsize=10)
    fig.colorbar(im, ax=axes[0].tolist(), shrink=0.8, label="crosstalk (% respons sensor yang ditekan)")
    fig.suptitle("Matriks crosstalk (kuadran kanan-atas dan kiri-bawah = beda FDC; * = > 3 x SD idle)", fontsize=11)
    fig.savefig(os.path.join(args.out, "crosstalk_matriks.png"), dpi=150, bbox_inches="tight")
    plt.close(fig)
    # Traces: one row per sensor, one column per recording, zoomed on crosstalk.
    fig, axes = plt.subplots(8, len(results), figsize=(7 * len(results), 13), squeeze=False, sharex="col")
    row_span = {s: 0.0 for s in SENSORS}
    for c, r in enumerate(results):
        frames, seg = r["frames"], r["seg"]
        starts = [v[0] for v in seg.values()]
        t_start = min(starts) if starts else None
        for s in SENSORS:
            ax = axes[s - 1, c]
            t, x = channel_series(frames, MAPPING[side][s], t_start)
            if len(t) < 10:
                continue
            base = np.nanmedian(channel_series(frames, MAPPING[side][s], *seg["idle"])[1]) if "idle" in seg \
                else np.nanpercentile(x, 95)
            y = base - median_ema(t, x, args.tau)
            ax.plot(t - t[0], y, lw=0.8, color="#2467aa")
            own = seg.get(s)
            # Zoom on crosstalk: Y range from samples outside this sensor's own segment.
            host_rows = [row[0] for row in frames[MAPPING[side][s][0]] if t_start is None or row[0] >= t_start]
            host = np.array(host_rows[:len(t)])
            outside = np.isfinite(y)
            if own is not None and len(host) == len(t):
                outside &= ~((host >= own[0]) & (host < own[1]))
            span = np.nanpercentile(np.abs(y[outside]), 99.5) if outside.sum() > 10 else np.nanmax(np.abs(y))
            span = max(span, 3 * r["idle_sd"].get(s, 1.0))
            row_span[s] = max(row_span[s], span)
            for name, (a, b) in seg.items():
                if name == "idle":
                    continue
                if len(host) == len(t):
                    i0, i1 = np.searchsorted(host, a), np.searchsorted(host, b)
                    if i0 < len(t):
                        t0, t1 = t[i0] - t[0], t[min(i1, len(t) - 1)] - t[0]
                        ax.axvspan(t0, t1, color="#c0632b" if name == s else "#999",
                                   alpha=0.18 if name == s else 0.06)
                        if s == 1:
                            ax.text((t0 + t1) / 2, 1.05, f"S{name}", transform=ax.get_xaxis_transform(),
                                    ha="center", fontsize=7)
            ax.set_ylabel(f"S{s}\n{MAPPING[side][s][0]}/{MAPPING[side][s][1]}", fontsize=8)
            ax.grid(alpha=.3)
            ax.tick_params(labelsize=7)
        axes[0, c].set_title(f"{r['label']} (isolated={r['info'].get('isolated', '?')})\n", fontsize=10)
        axes[-1, c].set_xlabel("waktu sejak penanda pertama (s)")
    for s in SENSORS:  # skala Y sama untuk A dan B pada sensor yang sama
        if row_span[s] > 0:
            for ax in axes[s - 1]:
                ax.set_ylim(-1.3 * row_span[s], 1.3 * row_span[s])
    fig.suptitle("baseline - raw setelah filter per sensor (counts). Sumbu Y diperbesar ke crosstalk; "
                 "respons tekan sensor itu sendiri (latar oranye) sengaja terpotong. Skala Y sama antar-mode.", fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    fig.savefig(os.path.join(args.out, "crosstalk_jejak.png"), dpi=130)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rekaman", nargs="+", required=True, metavar="LABEL=FILE")
    parser.add_argument("--side", required=True, choices=["LEFT", "RIGHT"])
    parser.add_argument("--out", default="hasil_crosstalk")
    parser.add_argument("--tau", type=float, default=0.10)
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    results = []
    for item in args.rekaman:
        if "=" not in item:
            sys.exit(f"Format salah: {item}. Gunakan LABEL=FILE")
        label, path = item.split("=", 1)
        results.append(analyse(label, path, args.side, args.tau))
    write_report(results, args)
    make_figures(results, args)
    print(f"Selesai. Lihat {os.path.join(args.out, 'ringkasan_crosstalk.md')}")


if __name__ == "__main__":
    main()
