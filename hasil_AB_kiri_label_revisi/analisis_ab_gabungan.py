from __future__ import annotations

import argparse
import csv
from pathlib import Path
from types import SimpleNamespace

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from analisis_ab import channel_series, idle_metrics, median_ema
from analisis_crosstalk_gabungan import MAPPING, analyse, make_figures, write_report

KANAL_KIRI_REVISI = (
    ("2A", 1), ("2B", 2), ("2A", 0), ("2A", 2),
    ("2A", 3), ("2B", 1), ("2B", 3), ("2B", 0),
)


def parse_mapping(text):
    try:
        channels = [(address.strip().upper().removeprefix("0X"), int(channel))
                    for address, channel in (part.split("/") for part in text.split(","))]
    except ValueError as error:
        raise argparse.ArgumentTypeError("Gunakan format 2A/1,2B/2,...") from error
    expected = {(a, c) for a in ("2A", "2B") for c in range(4)}
    if len(channels) != 8 or set(channels) != expected:
        raise argparse.ArgumentTypeError("Masukkan delapan kanal FDC unik dalam urutan S1 sampai S8.")
    return channels


def stage_figure(results, mapping, args):
    fig, axes = plt.subplots(8, 3, figsize=(17, 18), sharex=True, layout="constrained")
    palette = {"A": "#a04d2d", "B": "#17618e"}
    handles = []
    max_duration = 1
    for index, key in mapping.items():
        for result in results:
            label = result["label"]
            color = palette[label]
            frames = result["frames"]
            idle_t, idle = channel_series(frames, key, *result["seg"]["idle"])
            press_t, press = channel_series(frames, key, *result["seg"][index])
            if len(idle_t) < 3 or len(press_t) < 3:
                raise SystemExit(f"Data kurang pada mode {label}, S{index}.")
            baseline = np.nanmedian(idle)
            keep = idle_t >= idle_t[-1] - 10
            relative = press_t - press_t[0]
            max_duration = max(max_duration, relative[-1])
            t = np.r_[idle_t[keep] - idle_t[-1] - 0.02, np.nan, relative]
            raw = np.r_[idle[keep], np.nan, press]
            filtered = np.r_[median_ema(idle_t, idle, args.tau)[keep], np.nan,
                             median_ema(press_t, press, args.tau)]
            stages = (raw, baseline - raw, baseline - filtered)
            for column, values in enumerate(stages):
                ax = axes[index - 1, column]
                line, = ax.plot(t, values / 1000, color=color, lw=.65)
                if column == 0:
                    ax.axhline(baseline / 1000, color=color, ls=":", lw=.6)
                    if index == 1:
                        handles.append(line)
        row = axes[index - 1]
        limit = max(abs(y) for ax in row[1:] for y in ax.get_ylim())
        for ax in row[1:]:
            ax.set_ylim(-limit, limit)
            ax.axhline(0, color="#777", lw=.5)
        for ax in row:
            ax.axvspan(-10, 0, color="#7e8791", alpha=.09)
            ax.axvline(0, color="#66727a", lw=.55, ls="--")
            ax.grid(axis="y", alpha=.22)
            ax.tick_params(labelsize=8)
        row[0].set_ylabel(f"S{index} ({key[0]}/CH{key[1]})\nRibu counts", fontsize=9)
    for col, title in enumerate(("Raw | garis titik = baseline", "Setelah baseline | baseline - raw",
                                 f"Setelah filter | median 3 + EMA {args.tau:g} s")):
        axes[0, col].set_title(title)
        axes[-1, col].set_xlabel("Detik relatif terhadap penanda sensor")
    axes[0, 0].set_xlim(-10, max_duration + .5)
    fig.suptitle("Raw, baseline, dan filter | Mode A dan B\n"
                 "Arsiran: bagian terakhir idle. Waktu diselaraskan ke penanda, bukan ke awal tekanan.")
    fig.legend(handles, ["A | tanpa on/off", "B | dengan on/off"],
               loc="outside lower center", ncols=2, frameon=False)
    fig.savefig(args.out / "perbandingan_raw_baseline_filter_AB.png", dpi=95)
    plt.close(fig)


def write_idle_metrics(results, mapping, args):
    path = args.out / "metrik_raw_baseline_filter.csv"
    with path.open("w", encoding="utf-8", newline="") as stream:
        table = csv.writer(stream)
        table.writerow(["mode", "sensor", "alamat", "kanal", "baseline_counts",
                        "sd_raw_counts", "sd_setelah_baseline_counts", "sd_setelah_filter_counts"])
        for result in results:
            for index, key in mapping.items():
                t, x = channel_series(result["frames"], key, *result["seg"]["idle"])
                metrics = idle_metrics(t, x, args.tau)
                sd = round(metrics.get("sd_detrended", float("nan")), 2) if metrics else float("nan")
                filtered_sd = round(metrics.get("sd_filtered", float("nan")), 2) if metrics else float("nan")
                table.writerow([result["label"], f"S{index}", f"0x{key[0]}", key[1],
                                round(np.nanmedian(x), 2), sd, sd, filtered_sd])


def main():
    parser = argparse.ArgumentParser(description="Analisis gabungan rekaman A/B FDC2214.")
    parser.add_argument("--a", type=Path, required=True)
    parser.add_argument("--b", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("hasil_AB"))
    parser.add_argument("--side", choices=("LEFT", "RIGHT"), default="LEFT")
    parser.add_argument("--kanal", type=parse_mapping, help="Kanal sensor S1-S8 dalam urutan fisik.")
    parser.add_argument("--tau", type=float, default=.10)
    options = parser.parse_args()
    if options.tau <= 0:
        parser.error("--tau harus positif")
    default = KANAL_KIRI_REVISI if options.side == "LEFT" else tuple(MAPPING["RIGHT"].values())
    mapping = dict(enumerate(options.kanal or default, 1))
    MAPPING[options.side] = mapping
    results = []
    for name, path, expected in (("A", options.a, "0"), ("B", options.b, "1")):
        result = analyse(name, str(path), options.side, options.tau)
        if result["info"].get("isolated") != expected:
            parser.error(f"Log {name} harus memuat isolated={expected}: {path}")
        if result["missing"] or "idle" not in result["seg"]:
            parser.error(f"Log {name} memerlukan segmen idle dan S1 sampai S8.")
        results.append(result)
    options.out.mkdir(parents=True, exist_ok=True)
    args = SimpleNamespace(side=options.side, out=options.out, tau=options.tau)
    stage_figure(results, mapping, args)
    write_idle_metrics(results, mapping, args)
    write_report(results, args)
    make_figures(results, args)
    print(f"Hasil disimpan di {options.out.resolve()}")


if __name__ == "__main__":
    main()

