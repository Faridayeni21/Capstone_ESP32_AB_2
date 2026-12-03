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
             "(ambang deskriptif). Alamat FDC tercantum pada label. Hasil persen eksploratif bila jumlah siklus otomatis berbeda dari percobaan.", ""]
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
    lines += ["", "Jika pemetaan mengikuti respons dominan, verifikasi dengan koneksi fisik sebelum menarik kesimpulan crosstalk."]
    with open(os.path.join(args.out, "ringkasan_crosstalk.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(args.out, "crosstalk_matriks.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["rekaman", "sensor_ditekan", "sensor_diamati", "kanal_target", "kanal_diamati", "fdc_sama", "respons_counts",
                    "respons_counts_aplikasi", "crosstalk_pct", "sd_idle_diamati", "signifikan"])
        for r in results:
            for k in SENSORS:
                for j in SENSORS:
                    v = r["counts"][k - 1, j - 1]
                    w.writerow([r["label"], k, j, sensor_label(side, k), sensor_label(side, j), int(same_fdc(side, j, k)),
                                round(v, 1) if np.isfinite(v) else "",
                                round(v / PRODUCTION_DIVISOR, 3) if np.isfinite(v) else "",
                                round(r["matrix"][k - 1, j - 1], 3) if np.isfinite(r["matrix"][k - 1, j - 1]) else "",
                                round(r["idle_sd"].get(j, float("nan")), 1), int(significant(r, j, k))])


def make_figures(results, args):
    from matplotlib.colors import SymLogNorm
    side = args.side
    labels = [sensor_label(side, s) for s in SENSORS]
    vals = np.concatenate([r["counts"].ravel() for r in results]) / 1000
    lim = max(1, np.nanmax(np.abs(vals)))
    norm = SymLogNorm(linthresh=10, vmin=-lim, vmax=lim)
    fig, axes = plt.subplots(1, len(results), figsize=(7.8 * len(results), 7.6),
                             squeeze=False, layout="constrained")
    for ax, r in zip(axes[0], results):
        m = r["counts"] / 1000
        im = ax.imshow(m, cmap="RdBu_r", norm=norm)
        for k, j in np.ndindex(m.shape):
            value = m[k, j]
            if np.isfinite(value):
                ax.text(j, k, f"{value:+.0f}", ha="center", va="center", fontsize=8,
                        color="white" if abs(norm(value) - .5) > .30 else "#17212b",
                        weight="bold" if k == j else "normal")
            if k == j:
                ax.add_patch(plt.Rectangle((j-.5,k-.5),1,1,fill=False,ec="#283741",lw=1.2))
        ax.set_xticks(range(8), labels, rotation=45, ha="right", fontsize=8)
        ax.set_yticks(range(8), labels, fontsize=8)
        ax.set_xlabel("Sensor yang diamati")
        ax.set_ylabel("Penanda sensor ditekan")
        press = ", ".join(f"S{k}={r['presses'].get(k, 0)}" for k in SENSORS)
        ax.set_title(f"Mode {r['label']} | Siklus terdeteksi\n{press}", fontsize=10)
    fig.colorbar(im, ax=axes[0].tolist(), shrink=.8, label="Perubahan, ribu counts (skala warna symlog)")
    fig.suptitle("Matriks respons tekan-lepas | Median lepas dikurangi median tekan\n"
                 "Kotak diagonal: kanal target. Hasil otomatis bersifat eksploratif bila siklus tidak cocok.")
    fig.savefig(os.path.join(args.out, "crosstalk_matriks.png"), dpi=155)
    plt.close(fig)

    fig, axes = plt.subplots(8, len(results), figsize=(7.8*len(results), 15),
                             squeeze=False, sharex=True, sharey="row", layout="constrained")
    order = ["idle", *SENSORS]
    for col, r in enumerate(results):
        for row, sensor in enumerate(SENSORS):
            ax = axes[row,col]
            key = MAPPING[side][sensor]
            idle = r["seg"].get("idle")
            ref = np.nanmedian(channel_series(r["frames"], key, *idle)[1]) if idle else None
            for i, segment in enumerate(order):
                span = r["seg"].get(segment)
                if not span:
                    continue
                t, x = channel_series(r["frames"], key, *span)
                if len(t) < 2 or t[-1] <= t[0]:
                    continue
                baseline = ref if ref is not None else np.nanmedian(x)
                progress = (t-t[0])/(t[-1]-t[0])
                ax.plot(i+progress, (baseline-median_ema(t,x,args.tau))/1000,
                        color="#245c84",lw=.65)
            ax.axvspan(row+1,row+2,color="#cf7a3b",alpha=.20)
            for i in range(1,len(order)):
                ax.axvline(i,color="#a3aab1",lw=.45)
            ax.axhline(0,color="#555",lw=.4)
            ax.grid(axis="y",alpha=.2)
            ax.tick_params(labelsize=8)
            if col == 0:
                ax.set_ylabel(labels[row], fontsize=8)
        axes[0,col].set_title(f"Mode {r['label']} | kolom mengikuti penanda tekan")
        axes[-1,col].set_xticks(np.arange(len(order))+.5,["Idle",*[f"S{s}" for s in SENSORS]])
        axes[-1,col].set_xlabel("Lebar segmen disamakan untuk membandingkan urutan")
    axes[0,0].set_xlim(0,len(order))
    fig.suptitle("Jejak FDC kiri | Baseline dikurangi sinyal terfilter, dalam ribu counts\n"
                 "Oranye: kanal target. Skala Y sama untuk A dan B pada setiap baris.")
    fig.savefig(os.path.join(args.out, "crosstalk_jejak.png"), dpi=145)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rekaman", nargs="+", required=True, metavar="LABEL=FILE")
    parser.add_argument("--side", required=True, choices=["LEFT", "RIGHT"])
    parser.add_argument("--out", default="hasil_crosstalk")
    parser.add_argument("--tau", type=float, default=0.10)
    parser.add_argument("--kanal", help="Delapan kanal S1 sampai S8, mis. 2A/0,2A/1,...")
    args = parser.parse_args()
    if args.kanal:
        try:
            channels = [(a.upper().removeprefix("0X"), int(c))
                        for a, c in (field.strip().split("/") for field in args.kanal.split(","))]
        except ValueError:
            parser.error("--kanal harus berisi pasangan alamat/kanal")
        expected = {(a,c) for a in ("2A","2B") for c in range(4)}
        if len(channels) != 8 or set(channels) != expected:
            parser.error("--kanal harus memuat delapan kanal unik 2A/0 sampai 2B/3")
        MAPPING[args.side] = dict(zip(SENSORS, channels))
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
