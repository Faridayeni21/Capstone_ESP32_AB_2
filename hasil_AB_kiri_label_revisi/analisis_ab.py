"""Analisis rekaman uji FDC2214: mode kontinu vs bergantian (on/off), raw vs filter.

Masukan: file .log dari `sensor_live_plot.py --log ...` (tiap baris: waktu_host<TAB>baris_serial).
Penanda (`# MARK idle`, `# MARK tekan`, `# MARK selesai`) dipakai untuk memotong segmen.

Contoh:
    python analisis_ab.py --rekaman A=rekaman/A_kontinu.log B=rekaman/B_bergantian.log --out hasil_ab

Keluaran di folder --out:
    ringkasan.md          tabel siap pindah ke laporan (angka dari rekaman Anda sendiri)
    metrik_kanal.csv      metrik per kanal per rekaman
    idle_jejak.png        sinyal idle tiap kanal (raw dikurangi median), skala Y sama antar-mode
    idle_spektrum.png     spektrum amplitudo idle tiap kanal
    idle_sd.png           simpangan baku idle per kanal, antar-mode
    tekan_raw_filter.png  respons tekan-lepas raw vs median 3 + EMA

Satuan seluruh nilai adalah counts mentah FDC2214 (28 bit), bukan tekanan fisik.
1 count respons aplikasi produksi = 2000 counts mentah.
"""
import argparse
import csv
import math
import os
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ADDRESSES = ("2A", "2B")
KEYS = [(a, c) for a in ADDRESSES for c in range(4)]
FULL_SCALE = 0x0FFFFFFF
PRODUCTION_DIVISOR = 2000
GAP_SECONDS = 0.5


# ----------------------------------------------------------------------------- parsing
def parse_kv(tokens):
    out = {}
    for token in tokens:
        if "=" in token:
            k, v = token.split("=", 1)
            out[k] = v
    return out


def parse_log(path):
    frames = {a: [] for a in ADDRESSES}
    marks, profile, info = [], [], {}
    with open(path, encoding="utf-8", errors="replace") as stream:
        for line in stream:
            line = line.rstrip("\r\n")
            if "\t" not in line:
                continue
            host_text, text = line.split("\t", 1)
            try:
                host = float(host_text)
            except ValueError:
                continue
            if text.startswith("# MARK "):
                marks.append((host, text[7:].strip().lower()))
            elif text.startswith("F1,"):
                f = text.split(",")
                if len(f) != 20 or f[3] not in frames:
                    continue
                try:
                    seq, esp = int(f[1]), int(f[2]) / 1e6
                    raw = [int(f[4 + 4 * c]) for c in range(4)]
                    status = [int(f[5 + 4 * c], 16) for c in range(4)]
                    flags = [int(f[6 + 4 * c], 16) for c in range(4)]
                    error = [int(f[7 + 4 * c]) for c in range(4)]
                except ValueError:
                    continue
                frames[f[3]].append((host, seq, esp, raw, status, flags, error))
            elif text.startswith("FDC_PROFILE"):
                kv = parse_kv(text.split()[1:])
                try:
                    profile.append({k: int(v) for k, v in kv.items()})
                except ValueError:
                    pass
            elif text.startswith("FDC_MODE"):
                info.update(parse_kv(text.split()[1:]))
            elif text.startswith("FDC 0x") and "drive codes=" in text:
                parts = text.split()
                info[f"drive_{parts[1][2:]}"] = parse_kv(parts[2:]).get("codes", "?")
    return frames, sorted(marks), profile, info


# ----------------------------------------------------------------------------- per-sample flags
def channel_error_bits(ch, status):
    return status & 0x0E00 if ((status >> 14) & 3) == ch else 0


def usable(ch, raw, status, error):
    """Ada konversi baru dan raw dalam rentang (warning amplitudo tetap ditampilkan)."""
    return error == 0 and bool(status & (1 << (3 - ch))) and 0 < raw < FULL_SCALE


def strictly_valid(ch, raw, status, flags, error):
    """Sama dengan sample_valid() di fdc2214_test.c."""
    return usable(ch, raw, status, error) and flags == 0 and channel_error_bits(ch, status) == 0


def amplitude_warning(ch, status, flags):
    return bool(flags & 0x1000) or bool(channel_error_bits(ch, status) & 0x0600)


def watchdog_warning(ch, status, flags):
    return bool(flags & 0x2000) or bool(channel_error_bits(ch, status) & 0x0800)


# ----------------------------------------------------------------------------- signal helpers
def median_ema(t, x, tau):
    """Median 3 sampel kausal lalu EMA berbasis waktu; sama dengan ChannelFilter di grafik."""
    out = np.full(len(x), np.nan)
    window, last_t, value = [], None, None
    for i, (ti, xi) in enumerate(zip(t, x)):
        if not np.isfinite(xi) or (last_t is not None and not 0 < ti - last_t <= GAP_SECONDS):
            window, value = [], None
            if not np.isfinite(xi):
                last_t = None
                continue
        dt = ti - last_t if last_t is not None else 0.0
        last_t = ti
        window = (window + [xi])[-3:]
        if len(window) < 3:
            continue
        m = float(np.median(window))
        value = m if value is None else value + (-math.expm1(-dt / tau)) * (m - value)
        out[i] = value
    return out


def segment_bounds(marks, label, start, end):
    """Rentang waktu host [mulai, akhir) untuk penanda yang memuat `label`."""
    for i, (t, text) in enumerate(marks):
        if label in text:
            stop = marks[i + 1][0] if i + 1 < len(marks) else end
            return t, stop
    return None


def channel_series(frames, key, t0=None, t1=None):
    address, ch = key
    rows = [r for r in frames[address] if (t0 is None or r[0] >= t0) and (t1 is None or r[0] < t1)]
    t = np.array([r[2] for r in rows], dtype=float)
    x = np.array([r[3][ch] if usable(ch, r[3][ch], r[4][ch], r[6][ch]) else np.nan for r in rows], dtype=float)
    return t, x


def amplitude_spectrum(t, x, fs=50.0):
    ok = np.isfinite(x)
    if ok.sum() < 200:
        return None
    tt, xx = t[ok], x[ok]
    if np.max(np.diff(tt)) > GAP_SECONDS:
        return None
    grid = np.arange(tt[0], tt[-1], 1.0 / fs)
    y = np.interp(grid, tt, xx)
    y = y - np.polyval(np.polyfit(grid - grid[0], y, 1), grid - grid[0])
    w = np.hanning(len(y))
    spec = np.abs(np.fft.rfft(y * w)) * 2.0 / w.sum()
    freq = np.fft.rfftfreq(len(y), 1.0 / fs)
    return freq, spec


# ----------------------------------------------------------------------------- metrics
def rate_metrics(frames, profile):
    out = {}
    for address in ADDRESSES:
        rows = frames[address]
        if len(rows) < 2:
            continue
        seq = np.array([r[1] for r in rows])
        esp = np.array([r[2] for r in rows])
        dseq = np.diff(seq)
        restarts = int(np.sum(dseq <= 0))
        missing = int(np.sum(dseq[dseq > 1] - 1))
        good = dseq > 0
        dt = np.diff(esp)[good] / np.maximum(dseq[good], 1)
        span = esp[-1] - esp[0]
        out[address] = dict(frames=len(rows), duration_s=span,
                            rate_hz=(len(rows) - 1) / span if span > 0 else float("nan"),
                            dt_median_ms=float(np.median(dt) * 1000) if len(dt) else float("nan"),
                            dt_p95_ms=float(np.percentile(dt, 95) * 1000) if len(dt) else float("nan"),
                            missing_seq=missing, restarts=restarts)
    prof = {}
    for k in ("a_us", "b_us", "print_us", "total_us"):
        values = [p[k] for p in profile if k in p]
        if values:
            prof[k] = (float(np.median(values)), float(np.max(values)), len(values))
    return out, prof


def validity_metrics(frames, key, t0=None, t1=None):
    address, ch = key
    rows = [r for r in frames[address] if (t0 is None or r[0] >= t0) and (t1 is None or r[0] < t1)]
    n = len(rows)
    if not n:
        return dict(n=0, usable_pct=float("nan"), valid_pct=float("nan"), amp_warn=0, watchdog=0, i2c_error=0)
    use = sum(usable(ch, r[3][ch], r[4][ch], r[6][ch]) for r in rows)
    val = sum(strictly_valid(ch, r[3][ch], r[4][ch], r[5][ch], r[6][ch]) for r in rows)
    amp = sum(amplitude_warning(ch, r[4][ch], r[5][ch]) for r in rows)
    wd = sum(watchdog_warning(ch, r[4][ch], r[5][ch]) for r in rows)
    err = sum(r[6][ch] != 0 for r in rows)
    return dict(n=n, usable_pct=100 * use / n, valid_pct=100 * val / n, amp_warn=amp, watchdog=wd, i2c_error=err)


def idle_metrics(t, x, tau):
    ok = np.isfinite(x)
    if ok.sum() < 50:
        return None
    tt, xx = t[ok], x[ok]
    mean = float(np.mean(xx))
    coef = np.polyfit(tt - tt[0], xx, 1)
    resid = xx - np.polyval(coef, tt - tt[0])
    filtered = median_ema(t, x, tau)
    fok = np.isfinite(filtered)
    fresid = None
    if fok.sum() > 50:
        ft, fx = t[fok][10:], filtered[fok][10:]
        fresid = fx - np.polyval(np.polyfit(ft - ft[0], fx, 1), ft - ft[0])
    result = dict(mean=mean, sd=float(np.std(xx)), p2p=float(np.ptp(xx)),
                  slope_per_min=float(coef[0] * 60), sd_detrended=float(np.std(resid)),
                  sd_ppm=float(np.std(resid) / mean * 1e6),
                  sd_filtered=float(np.std(fresid)) if fresid is not None else float("nan"),
                  peak_hz=float("nan"), peak_period_s=float("nan"), peak_amp=float("nan"),
                  slow_band_rms=float("nan"))
    spectrum = amplitude_spectrum(t, x)
    if spectrum is not None:
        freq, spec = spectrum
        band = (freq >= 0.02) & (freq <= 5.0)
        if band.any():
            i = np.argmax(np.where(band, spec, -1))
            result.update(peak_hz=float(freq[i]), peak_period_s=float(1 / freq[i]), peak_amp=float(spec[i]))
        slow = (freq >= 0.02) & (freq <= 0.5)
        if slow.any():
            result["slow_band_rms"] = float(np.sqrt(np.sum((spec[slow] / math.sqrt(2)) ** 2)))
    return result


def press_metrics(t, x, baseline, idle_sd, tau):
    ok = np.isfinite(x)
    if ok.sum() < 50 or not np.isfinite(baseline):
        return None
    drop = baseline - x
    filtered = baseline - median_ema(t, x, tau)
    top = np.nanpercentile(drop, 98)
    if not np.isfinite(top) or top <= 0:
        return None
    threshold = 0.5 * top
    above = np.nan_to_num(drop, nan=-np.inf) > threshold
    pulses, i = [], 0
    while i < len(above):
        if above[i]:
            j = i
            while j < len(above) and above[j]:
                j += 1
            if j - i >= 3:
                pulses.append((i, j))
            i = j
        else:
            i += 1
    amplitudes, delays = [], []
    for start, stop in pulses:
        amp = float(np.nanmax(drop[start:stop]))
        amplitudes.append(amp)
        lo = max(0, start - 15)
        half = 0.5 * amp

        def first_cross(series):
            for k in range(lo, stop):
                if np.isfinite(series[k]) and series[k] >= half:
                    return t[k]
            return None
        tr, tf = first_cross(drop), first_cross(filtered)
        if tr is not None and tf is not None:
            delays.append((tf - tr) * 1000)
    if not amplitudes:
        return None
    amp = float(np.median(amplitudes))
    snr = amp / idle_sd if idle_sd and idle_sd > 0 else float("nan")
    return dict(pulses=len(amplitudes), amp_median=amp, amp_min=float(min(amplitudes)),
                amp_max=float(max(amplitudes)), amp_production=amp / PRODUCTION_DIVISOR,
                snr=snr, snr_db=20 * math.log10(snr) if snr and snr > 0 and math.isfinite(snr) else float("nan"),
                filter_delay_ms=float(np.median(delays)) if delays else float("nan"))


# ----------------------------------------------------------------------------- report
def fmt(value, digits=1):
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return "-"
    if isinstance(value, float):
        return f"{value:,.{digits}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{value:,}".replace(",", ".")


def key_name(key):
    return f"0x{key[0]} CH{key[1]}"


def analyse(label, path, args):
    frames, marks, profile, info = parse_log(path)
    all_hosts = [r[0] for a in ADDRESSES for r in frames[a]]
    if not all_hosts:
        sys.exit(f"{path}: tidak ada baris F1. Pastikan firmware FDC2214_TEST dan opsi --log dipakai.")
    start, end = min(all_hosts), max(all_hosts) + 1
    idle = segment_bounds(marks, args.idle_label, start, end)
    press = segment_bounds(marks, args.press_label, start, end)
    notes = []
    if idle is None:
        idle = (start + 3, min(end, start + 3 + args.idle_seconds))
        notes.append(f"penanda '{args.idle_label}' tidak ada; idle = {args.idle_seconds:.0f} s pertama setelah 3 s")
    if press is None:
        press = (idle[1], end)
        notes.append(f"penanda '{args.press_label}' tidak ada; tekan = setelah segmen idle")
    rates, prof = rate_metrics(frames, profile)
    per_key = {}
    for key in KEYS:
        t, x = channel_series(frames, key, *idle)
        per_key[key] = dict(validity=validity_metrics(frames, key), idle=idle_metrics(t, x, args.tau),
                            idle_series=(t, x))
    press_key = args.press_key
    if press_key is None:
        spreads = {}
        for key in KEYS:
            _, x = channel_series(frames, key, *press)
            if np.isfinite(x).sum() > 50:
                spreads[key] = np.nanpercentile(x, 95) - np.nanpercentile(x, 5)
        press_key = max(spreads, key=spreads.get) if spreads else None
    press_result, press_series, stage_series = None, None, None
    if press_key is not None:
        t, x = channel_series(frames, press_key, *press)
        idle_info = per_key[press_key]["idle"]
        baseline = float(np.nanmedian(per_key[press_key]["idle_series"][1])) if idle_info else float(np.nanpercentile(x, 95))
        idle_sd = idle_info["sd_detrended"] if idle_info else float("nan")
        press_result = press_metrics(t, x, baseline, idle_sd, args.tau)
        press_series = (t, x, baseline)
        tf, xf = channel_series(frames, press_key, idle[0], press[1])
        stage_series = (tf, xf, baseline, float(t[0]) if len(t) else None)
    return dict(label=label, path=path, info=info, marks=marks, notes=notes, idle_seg=idle, press_seg=press,
                rates=rates, profile=prof, per_key=per_key, press_key=press_key,
                press=press_result, press_series=press_series, stage_series=stage_series)


def write_report(results, args):
    os.makedirs(args.out, exist_ok=True)
    lines = ["# Ringkasan uji akuisisi FDC2214", "",
             "Semua angka dihitung dari file rekaman berikut. Satuan: counts mentah FDC2214 "
             f"(1 count respons aplikasi produksi = {PRODUCTION_DIVISOR} counts mentah). "
             f"Filter offline: median 3 sampel + EMA tau = {args.tau:.2f} s.", ""]
    for r in results:
        lines.append(f"- **{r['label']}**: `{os.path.basename(r['path'])}`; mode isolated={r['info'].get('isolated', '?')}, "
                     f"RCOUNT={r['info'].get('rcount', '?')}, SETTLECOUNT={r['info'].get('settle', '?')}, "
                     f"I2C={r['info'].get('i2c_hz', '?')} Hz, kode arus 0x2A={r['info'].get('drive_2A', '?')}, "
                     f"0x2B={r['info'].get('drive_2B', '?')}; idle {r['idle_seg'][1]-r['idle_seg'][0]:.0f} s, "
                     f"segmen tekan {r['press_seg'][1]-r['press_seg'][0]:.0f} s"
                     + (f" ({'; '.join(r['notes'])})" if r["notes"] else ""))
    lines += ["", "## 1. Laju akuisisi dan waktu baca", "",
              "| Rekaman | FDC | Frame | Laju (Hz) | Selang median (ms) | Selang P95 (ms) | Seq hilang | Waktu baca FDC median/maks (ms) | Waktu frame median/maks (ms) |",
              "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        for address in ADDRESSES:
            m = r["rates"].get(address)
            if not m:
                continue
            p = r["profile"].get("a_us" if address == "2A" else "b_us")
            total = r["profile"].get("total_us")
            lines.append(f"| {r['label']} | 0x{address} | {fmt(m['frames'])} | {fmt(m['rate_hz'], 2)} | {fmt(m['dt_median_ms'], 2)} | "
                         f"{fmt(m['dt_p95_ms'], 2)} | {fmt(m['missing_seq'])} | "
                         f"{fmt(p[0]/1000, 2) + ' / ' + fmt(p[1]/1000, 2) if p else '-'} | "
                         f"{fmt(total[0]/1000, 2) + ' / ' + fmt(total[1]/1000, 2) if total else '-'} |")
    lines += ["", "## 2. Validitas dan warning per kanal (seluruh rekaman)", "",
              "| Rekaman | Kanal | Frame | Terpakai (%) | Valid ketat (%) | Warning amplitudo | Watchdog | Error I2C |",
              "|---|---|---|---|---|---|---|---|"]
    for r in results:
        for key in KEYS:
            v = r["per_key"][key]["validity"]
            lines.append(f"| {r['label']} | {key_name(key)} | {fmt(v['n'])} | {fmt(v['usable_pct'])} | {fmt(v['valid_pct'])} | "
                         f"{fmt(v['amp_warn'])} | {fmt(v['watchdog'])} | {fmt(v['i2c_error'])} |")
    lines += ["", "## 3. Noise saat idle (tanpa beban)", "",
              "SD = simpangan baku setelah tren linear dibuang. Drift = kemiringan tren. Puncak spektrum dicari pada 0,02-5 Hz.", "",
              "| Rekaman | Kanal | Rerata raw | SD raw | SD (ppm) | SD terfilter | Drift (counts/menit) | Puncak-ke-puncak | Periode puncak (s) | Amplitudo puncak | RMS pita 0,02-0,5 Hz |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        for key in KEYS:
            m = r["per_key"][key]["idle"]
            if not m:
                lines.append(f"| {r['label']} | {key_name(key)} | data idle kurang | | | | | | | | |")
                continue
            lines.append(f"| {r['label']} | {key_name(key)} | {fmt(m['mean'], 0)} | {fmt(m['sd_detrended'])} | {fmt(m['sd_ppm'], 2)} | "
                         f"{fmt(m['sd_filtered'])} | {fmt(m['slope_per_min'])} | {fmt(m['p2p'], 0)} | {fmt(m['peak_period_s'], 1)} | "
                         f"{fmt(m['peak_amp'])} | {fmt(m['slow_band_rms'])} |")
    lines += ["", "Median SD idle seluruh kanal:", ""]
    for r in results:
        sds = [r["per_key"][k]["idle"]["sd_detrended"] for k in KEYS if r["per_key"][k]["idle"]]
        fsd = [r["per_key"][k]["idle"]["sd_filtered"] for k in KEYS if r["per_key"][k]["idle"]]
        if sds:
            lines.append(f"- {r['label']}: raw {fmt(float(np.median(sds)))} counts, terfilter {fmt(float(np.nanmedian(fsd)))} counts")
    lines += ["", "## 4. Respons tekan-lepas", "",
              "| Rekaman | Kanal | Jumlah tekan | Respons median (counts mentah) | Rentang | Setara counts aplikasi | SNR | SNR (dB) | Tambahan delay filter (ms) |",
              "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        p = r["press"]
        if not p:
            lines.append(f"| {r['label']} | {key_name(r['press_key']) if r['press_key'] else '-'} | tidak terdeteksi | | | | | | |")
            continue
        lines.append(f"| {r['label']} | {key_name(r['press_key'])} | {p['pulses']} | {fmt(p['amp_median'], 0)} | "
                     f"{fmt(p['amp_min'], 0)}-{fmt(p['amp_max'], 0)} | {fmt(p['amp_production'], 1)} | {fmt(p['snr'], 0)} | "
                     f"{fmt(p['snr_db'], 1)} | {fmt(p['filter_delay_ms'], 0)} |")
    lines += ["", "Catatan: SNR = respons tekan median / SD idle kanal yang sama. Delay filter = selisih waktu "
              "sinyal terfilter dan raw mencapai 50% respons tiap tekanan."]
    lines += ["", "## 5. Tahapan raw -> baseline -> filter (kanal tekan)", "",
              "Lihat tahapan_raw_baseline_filter.png (seluruh rekaman) dan tahapan_idle_zoom.png (idle diperbesar).", "",
              "| Rekaman | Kanal | Baseline (counts) | SD idle raw | SD idle setelah baseline | SD idle setelah filter | Reduksi noise oleh filter |",
              "|---|---|---|---|---|---|---|"]
    for r in results:
        k = r["press_key"]
        m = r["per_key"][k]["idle"] if k else None
        if not m or r.get("stage_series") is None:
            lines.append(f"| {r['label']} | {key_name(k) if k else '-'} | - | | | | |")
            continue
        red = 100 * (1 - m["sd_filtered"] / m["sd_detrended"]) if m["sd_detrended"] else float("nan")
        lines.append(f"| {r['label']} | {key_name(k)} | {fmt(r['stage_series'][2], 0)} | {fmt(m['sd_detrended'])} | "
                     f"{fmt(m['sd_detrended'])} | {fmt(m['sd_filtered'])} | {fmt(red, 0)}% |")
    lines += ["", "Catatan: pengurangan baseline hanya menggeser sinyal ke nol (SD tidak berubah); "
              "yang menurunkan noise adalah tahap filter."]
    with open(os.path.join(args.out, "ringkasan.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(args.out, "metrik_kanal.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["rekaman", "kanal", "frame", "terpakai_pct", "valid_pct", "warning_amplitudo", "watchdog",
                    "rerata_raw", "sd_idle", "sd_ppm", "sd_terfilter", "drift_per_menit", "p2p", "periode_puncak_s",
                    "amplitudo_puncak", "rms_0p02_0p5hz"])
        for r in results:
            for key in KEYS:
                v, m = r["per_key"][key]["validity"], r["per_key"][key]["idle"] or {}
                w.writerow([r["label"], key_name(key), v["n"], round(v["usable_pct"], 2), round(v["valid_pct"], 2),
                            v["amp_warn"], v["watchdog"]] +
                           [round(m.get(k, float("nan")), 3) for k in ("mean", "sd_detrended", "sd_ppm", "sd_filtered",
                                                                     "slope_per_min", "p2p", "peak_period_s", "peak_amp",
                                                                     "slow_band_rms")])


def make_figures(results, args):
    colors = ["#2467aa", "#c0632b", "#3b8f4a", "#7a4fa3"]
    # Idle traces, same Y range per channel across recordings.
    fig, axes = plt.subplots(4, 2, figsize=(12, 10), sharex=True)
    for col, address in enumerate(ADDRESSES):
        for ch in range(4):
            ax, key, span = axes[ch][col], (address, ch), 0
            for i, r in enumerate(results):
                t, x = r["per_key"][key]["idle_series"]
                if np.isfinite(x).sum() < 10:
                    continue
                y = x - np.nanmedian(x)
                span = max(span, np.nanpercentile(np.abs(y), 99.5))
                ax.plot(t - t[0], y, lw=0.7, color=colors[i % len(colors)], label=r["label"])
            if span:
                ax.set_ylim(-1.15 * span, 1.15 * span)
            ax.set_title(key_name(key), fontsize=10)
            ax.grid(alpha=.3)
            if col == 0:
                ax.set_ylabel("raw - median (counts)")
    axes[-1][0].set_xlabel("waktu idle (s)")
    axes[-1][1].set_xlabel("waktu idle (s)")
    axes[0][0].legend(fontsize=8)
    fig.suptitle("Sinyal idle per kanal (skala Y sama antar-rekaman)")
    fig.tight_layout()
    fig.savefig(os.path.join(args.out, "idle_jejak.png"), dpi=150)
    plt.close(fig)
    # Idle spectra.
    fig, axes = plt.subplots(4, 2, figsize=(12, 10), sharex=True)
    for col, address in enumerate(ADDRESSES):
        for ch in range(4):
            ax, key = axes[ch][col], (address, ch)
            for i, r in enumerate(results):
                t, x = r["per_key"][key]["idle_series"]
                spectrum = amplitude_spectrum(t, x)
                if spectrum is None:
                    continue
                freq, spec = spectrum
                keep = freq > 0
                ax.loglog(freq[keep], spec[keep], lw=0.7, color=colors[i % len(colors)], label=r["label"])
            ax.set_title(key_name(key), fontsize=10)
            ax.grid(alpha=.3, which="both")
            if col == 0:
                ax.set_ylabel("amplitudo (counts)")
    axes[-1][0].set_xlabel("frekuensi (Hz)")
    axes[-1][1].set_xlabel("frekuensi (Hz)")
    axes[0][0].legend(fontsize=8)
    fig.suptitle("Spektrum amplitudo sinyal idle")
    fig.tight_layout()
    fig.savefig(os.path.join(args.out, "idle_spektrum.png"), dpi=150)
    plt.close(fig)
    # Idle SD bars.
    fig, ax = plt.subplots(figsize=(10, 4.5))
    width = 0.8 / max(1, len(results))
    xs = np.arange(len(KEYS))
    for i, r in enumerate(results):
        sd = [r["per_key"][k]["idle"]["sd_detrended"] if r["per_key"][k]["idle"] else np.nan for k in KEYS]
        ax.bar(xs + (i - (len(results) - 1) / 2) * width, sd, width, color=colors[i % len(colors)], label=r["label"])
    ax.set_xticks(xs, [key_name(k) for k in KEYS], rotation=30)
    ax.set_ylabel("SD idle (counts)")
    ax.set_title("Simpangan baku sinyal idle per kanal")
    ax.grid(axis="y", alpha=.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(os.path.join(args.out, "idle_sd.png"), dpi=150)
    plt.close(fig)
    # Press raw vs filter.
    rows = [r for r in results if r["press_series"] is not None]
    if rows:
        fig, axes = plt.subplots(len(rows), 1, figsize=(12, 3.2 * len(rows)), squeeze=False)
        for ax, r in zip(axes[:, 0], rows):
            t, x, baseline = r["press_series"]
            ax.plot(t - t[0], baseline - x, color="#a2aeb7", lw=0.9, label="raw")
            ax.plot(t - t[0], baseline - median_ema(t, x, args.tau), color="#2467aa", lw=1.2,
                    label=f"median 3 + EMA {args.tau:.2f} s")
            ax.set_title(f"{r['label']} - {key_name(r['press_key'])}: perubahan raw terhadap baseline idle", fontsize=10)
            ax.set_ylabel("baseline - raw (counts)")
            ax.grid(alpha=.3)
            ax.legend(fontsize=8)
        axes[-1, 0].set_xlabel("waktu sejak penanda tekan (s)")
        fig.tight_layout()
        fig.savefig(os.path.join(args.out, "tekan_raw_filter.png"), dpi=150)
        plt.close(fig)


def _stage_rows(t, x, baseline, tau):
    """Tiga tahap pengolahan dari satu rekaman: raw, setelah baseline, setelah filter."""
    return x, baseline - x, baseline - median_ema(t, x, tau)


def _shared_span(values, pct=99.5):
    vals = [np.abs(v[np.isfinite(v)]) for v in values if v is not None and np.isfinite(v).any()]
    return max((np.nanpercentile(v, pct) for v in vals), default=0.0)


def make_stage_figures(results, args):
    """Grafik raw -> setelah baseline -> setelah filter, satu kolom per rekaman (A, B)."""
    cols = [r for r in results if r.get("stage_series") is not None]
    if not cols:
        return
    for zoom in (False, True):
        fig, axes = plt.subplots(3, len(cols), figsize=(6.2 * len(cols), 9), squeeze=False, sharex="col")
        data = []
        for r in cols:
            t, x, baseline, press_t0 = r["stage_series"]
            t_rel = t - t[0]
            press_rel = (press_t0 - t[0]) if press_t0 is not None else None
            if zoom and press_rel is not None:
                keep = t_rel < press_rel
                t, x, t_rel = t[keep], x[keep], t_rel[keep]
            raw, based, filt = _stage_rows(t, x, baseline, args.tau)
            data.append((r, t_rel, raw, based, filt, baseline, press_rel))
        span_raw = _shared_span([d[2] - d[5] for d in data])
        span_b = _shared_span([d[3] for d in data])
        lo_b = min((np.nanpercentile(d[3], 0.5) for d in data if np.isfinite(d[3]).any()), default=0.0)
        hi_b = max((np.nanpercentile(d[3], 99.5) for d in data if np.isfinite(d[3]).any()), default=0.0)
        for c, (r, t_rel, raw, based, filt, baseline, press_rel) in enumerate(data):
            ax0, ax1, ax2 = axes[0, c], axes[1, c], axes[2, c]
            ax0.plot(t_rel, raw, color="#5f6b75", lw=0.7, label="raw")
            ax0.axhline(baseline, color="#c0632b", ls="--", lw=1.2, label=f"baseline = {baseline:,.0f}".replace(",", "."))
            ax1.plot(t_rel, based, color="#5f6b75", lw=0.7, label="baseline - raw")
            ax1.axhline(0, color="#c0632b", ls="--", lw=1.0)
            ax2.plot(t_rel, based, color="#c4ccd2", lw=0.7, label="baseline - raw (sebelum filter)")
            ax2.plot(t_rel, filt, color="#2467aa", lw=1.2, label=f"median 3 + EMA {args.tau:.2f} s")
            ax2.axhline(0, color="#c0632b", ls="--", lw=1.0)
            if span_raw:
                ax0.set_ylim(baseline - 1.15 * span_raw, baseline + 1.15 * span_raw)
            if zoom and span_b:
                ax1.set_ylim(-1.15 * span_b, 1.15 * span_b)
                ax2.set_ylim(-1.15 * span_b, 1.15 * span_b)
            elif hi_b > lo_b:
                pad = 0.08 * (hi_b - lo_b)
                ax1.set_ylim(lo_b - pad, hi_b + pad)
                ax2.set_ylim(lo_b - pad, hi_b + pad)
            for ax in (ax0, ax1, ax2):
                ax.grid(alpha=.3)
                if not zoom and press_rel is not None:
                    ax.axvspan(0, press_rel, color="#3b8f4a", alpha=0.06)
                    ax.axvline(press_rel, color="#3b8f4a", lw=1.0, ls=":")
                ax.legend(fontsize=7, loc="lower left" if ax is not ax0 else "best")
            sd_raw = np.nanstd(based[np.isfinite(based)]) if zoom else None
            title = f"{r['label']} - {key_name(r['press_key'])}"
            if zoom and np.isfinite(filt).any():
                title += f"\nSD raw {sd_raw:.0f} | SD terfilter {np.nanstd(filt):.0f} counts"
            ax0.ticklabel_format(axis="y", useOffset=False, style="plain")
            ax0.set_title(title, fontsize=10)
            ax2.set_xlabel("waktu sejak awal idle (s)")
            if c == 0:
                ax0.set_ylabel("1. raw (counts)")
                ax1.set_ylabel("2. setelah baseline\nbaseline - raw (counts)")
                ax2.set_ylabel("3. setelah filter\n(counts)")
        if zoom:
            fig.suptitle("Tahapan pengolahan saat idle (diperbesar): raw -> baseline -> filter", fontsize=11)
            name = "tahapan_idle_zoom.png"
        else:
            fig.suptitle("Tahapan pengolahan seluruh rekaman: raw -> baseline -> filter "
                         "(latar hijau = idle, garis titik = mulai tekan)", fontsize=11)
            name = "tahapan_raw_baseline_filter.png"
        fig.text(0.5, 0.005, "Baseline = median segmen idle kanal ini (dihitung saat analisis). "
                 "Bagi baseline - raw dengan 2000 untuk mendapat counts aplikasi.", ha="center", fontsize=8, color="#555")
        fig.tight_layout(rect=(0, 0.02, 1, 0.97))
        fig.savefig(os.path.join(args.out, name), dpi=150)
        plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rekaman", nargs="+", required=True, metavar="LABEL=FILE",
                        help="mis. A=rekaman/A_kontinu.log B=rekaman/B_bergantian.log")
    parser.add_argument("--out", default="hasil_ab")
    parser.add_argument("--tau", type=float, default=0.10, help="konstanta waktu EMA (s); grafik memakai 0,10")
    parser.add_argument("--idle-label", default="idle")
    parser.add_argument("--press-label", default="tekan")
    parser.add_argument("--idle-seconds", type=float, default=60.0, help="dipakai bila tidak ada penanda idle")
    parser.add_argument("--press-key", default=None, help="mis. 2B/0 untuk 0x2B CH0; default otomatis")
    args = parser.parse_args()
    if args.press_key:
        address, ch = args.press_key.upper().replace("0X", "").split("/")
        args.press_key = (address, int(ch))
    results = []
    for item in args.rekaman:
        if "=" not in item:
            sys.exit(f"Format salah: {item}. Gunakan LABEL=FILE")
        label, path = item.split("=", 1)
        results.append(analyse(label, path, args))
    write_report(results, args)
    make_figures(results, args)
    make_stage_figures(results, args)
    print(f"Selesai. Lihat {os.path.join(args.out, 'ringkasan.md')} dan gambar PNG di folder yang sama.")


if __name__ == "__main__":
    main()
