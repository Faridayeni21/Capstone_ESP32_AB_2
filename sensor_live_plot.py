"""Eight independent live capacitive plots. Uses Tkinter and the existing serial parser."""
import argparse
import os
from collections import deque
import math
from statistics import median
import sys
import time
import tkinter as tk
from tkinter import ttk, messagebox

import serial

from sensor_live_monitor import STALE_SECONDS, clean_line, parse_imu, parse_line
from sensor_noise_template import PeriodicCompensator
from sensor_baseline import Baseline


WINDOW_SECONDS = 30.0
MAX_POINTS = 6000
ADDRESSES = ("0x2A", "0x2B")
INK, MUTED, LINE, WARNING = "#263642", "#566672", "#2467aa", "#895209"
SURFACE, GRID = "#fafbf9", "#dde3e5"
RAW_LINE = "#a2aeb7"
FILTER_TAU_SECONDS = .10
MEDIAN_SAMPLES = 3


class ChannelFilter:
    """Causal median + time-aware EMA, never shared between sensor channels."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.window = deque(maxlen=MEDIAN_SAMPLES)
        self.timestamp = None
        self.value = None

    def update(self, timestamp, raw):
        if raw is None or not 0 < raw < 0x0fffffff:
            self.reset()
            return None
        if self.timestamp is not None and not 0 < timestamp - self.timestamp <= .5:
            self.reset()
        dt = timestamp - self.timestamp if self.timestamp is not None else 0.
        self.timestamp = timestamp
        self.window.append(raw)
        if len(self.window) < MEDIAN_SAMPLES:
            return None
        middle = median(self.window)
        if self.value is None:
            self.value = float(middle)
        else:
            alpha = -math.expm1(-dt / FILTER_TAU_SECONDS)
            self.value += alpha * (middle - self.value)
        return self.value


class PlotData:
    def __init__(self, compensator=None):
        self.compensator = compensator
        self.clear()

    def clear(self):
        self.history = {(a, c): deque(maxlen=MAX_POINTS) for a in ADDRESSES for c in range(4)}
        self.filtered = {key: deque(maxlen=MAX_POINTS) for key in self.history}
        self.filters = {key: ChannelFilter() for key in self.history}
        self.compensated = {key: deque(maxlen=MAX_POINTS) for key in self.history}
        self.comp_filters = {key: ChannelFilter() for key in self.history}
        if self.compensator:
            self.compensator.reset()
        self.latest = {}

    def add(self, sample, now):
        address = sample["address"]
        old = self.latest.get(address)
        reset = old is not None and (sample["sequence"] < old["sequence"] or sample["uptime"] < old["uptime"])
        if reset:
            self.clear()  # A reboot starts a new ESP timeline for both boards.
            old = None
        if old and sample["sequence"] == old["sequence"]:
            return False
        gap = old is not None and (sample["sequence"] > old["sequence"] + 1 or
                                  sample["uptime"] - old["uptime"] > .5 or
                                  now - old["received_at"] > STALE_SECONDS)
        if self.compensator:
            self.compensator.observe(sample)
        for channel, value in enumerate(sample["channels"]):
            key = address, channel
            points, filtered, smoother = self.history[key], self.filtered[key], self.filters[key]
            if gap:
                points.append((sample["uptime"], None))
                filtered.append((sample["uptime"], None))
                smoother.reset()
                self.compensated[key].append((sample["uptime"], None))
                self.comp_filters[key].reset()
            points.append((sample["uptime"], value["raw"]))
            # Amplitude-warning values remain visible, but never become warning-free after filtering.
            unusable = any(reason in value["label"] for reason in ("timeout", "rentang", "bukan data baru"))
            result = smoother.update(sample["uptime"], None if unusable else value["raw"])
            filtered.append((sample["uptime"], result))
            corrected = self.compensator.correct(f"{address}/CH{channel}", sample["uptime"], value["raw"]) if self.compensator else None
            corrected = self.comp_filters[key].update(sample["uptime"], None if unusable else corrected)
            self.compensated[key].append((sample["uptime"], corrected))
            for history in (points, filtered, self.compensated[key]):
                while history and history[0][0] < sample["uptime"] - WINDOW_SECONDS:
                    history.popleft()
        self.latest[address] = dict(sample, received_at=now)
        return reset

    def end_time(self, now):
        return max((s["uptime"] + max(0, now - s["received_at"]) for s in self.latest.values()), default=WINDOW_SECONDS)


def visible_segments(points, start, end):
    segments, current, values = [], [], []
    for timestamp, raw in points:
        if not start <= timestamp <= end:
            continue
        if raw is None:
            if current:
                segments.append(current)
                current = []
        else:
            current.append((timestamp, raw))
            values.append(raw)
    if current:
        segments.append(current)
    if not values:
        return segments, (0., 1.)
    low, high = min(values), max(values)
    padding = max((high - low) * .12, 10.)
    return segments, (low - padding, high + padding)


class SensorPlots:
    def __init__(self, root, port, baud=115200, log_path=None):
        self.root = root
        self.log_file = None
        self.log_path = log_path
        if log_path:
            folder = os.path.dirname(os.path.abspath(log_path))
            os.makedirs(folder, exist_ok=True)
            self.log_file = open(log_path, "a", encoding="utf-8", newline="\n")
            self.log_file.write(f"{time.time():.6f}\t# REKAM_MULAI port={port} baud={baud}\n")
            self.log_file.flush()
        self.device = None
        self.baud = baud
        self.isolated_mode = False
        self.pending = bytearray()
        try:
            compensator = PeriodicCompensator.load_default()
            self.profile_error = None
        except (OSError, ValueError, TypeError, KeyError) as error:
            compensator = None
            self.profile_error = str(error)
        self.data = PlotData(compensator)
        self.baseline = Baseline()
        self.imu = None
        self.imu_history = {(kind, axis): deque(maxlen=MAX_POINTS)
                            for kind in ("accel", "gyro") for axis in range(3)}
        self.imu_window = None
        self.imu_canvases = {}
        self.paused = False
        self.next_draw = 0.
        root.title(f"Smart Insole | Grafik kapasitif | {port}" + (f" | rekam: {os.path.basename(log_path)}" if log_path else ""))
        root.geometry("1320x900")
        root.minsize(950, 730)
        root.configure(background=SURFACE)
        style = ttk.Style(root)
        style.configure("TFrame", background=SURFACE)
        style.configure("TLabel", background=SURFACE, foreground=INK, font=("Segoe UI", 10))
        outer = ttk.Frame(root, padding=16)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="Kapasitif: tekan dan amati", font=("Segoe UI", 18, "bold")).pack(anchor="w")
        self.legend = tk.StringVar(value="Abu-abu: raw  |  Biru: median + EMA  |  Hijau: kompensasi periodik (uji)  |  Skala Y per kanal")
        ttk.Label(outer, textvariable=self.legend).pack(anchor="w", pady=(3, 12))
        toolbar = ttk.Frame(outer)
        toolbar.pack(fill="x")
        ttk.Label(toolbar, text="Port:").pack(side="left")
        self.port = tk.StringVar(value=port)
        self.port_entry = ttk.Entry(toolbar, textvariable=self.port, width=10)
        self.port_entry.pack(side="left", padx=(6, 8))
        self.connect_button = ttk.Button(toolbar, text="Hubungkan", command=self.toggle_connection)
        self.connect_button.pack(side="left")
        self.pause_button = ttk.Button(toolbar, text="Jeda tampilan", command=self.toggle_pause)
        self.pause_button.pack(side="left", padx=8)
        ttk.Button(toolbar, text="Grafik IMU", command=self.show_imu).pack(side="left", padx=4)
        ttk.Button(toolbar, text="Hapus riwayat", command=self.clear).pack(side="left")
        self.filter_enabled = tk.BooleanVar(value=True)
        ttk.Checkbutton(toolbar, text="Tampilkan filter", variable=self.filter_enabled).pack(side="left", padx=12)
        self.phase_button = ttk.Button(toolbar, text="Kalibrasi fase idle (30 s)", command=self.begin_phase,
                                       state="normal" if compensator else "disabled")
        self.phase_button.pack(side="left")
        markbar = ttk.Frame(outer)
        markbar.pack(fill="x", pady=(8, 0))
        ttk.Label(markbar, text="Penanda rekaman:").pack(side="left")
        self.mark_text = tk.StringVar(value="idle")
        ttk.Entry(markbar, textvariable=self.mark_text, width=24).pack(side="left", padx=(6, 8))
        ttk.Button(markbar, text="Tandai", command=self.add_mark,
                   state="normal" if self.log_file else "disabled").pack(side="left")
        self.log_text = tk.StringVar(value=f"Merekam ke {log_path}" if self.log_file else
                                     "Tidak merekam (jalankan dengan --log nama_file.log untuk menyimpan data)")
        ttk.Label(markbar, textvariable=self.log_text).pack(side="left", padx=12)
        basebar = ttk.Frame(outer)
        basebar.pack(fill="x", pady=(8, 0))
        ttk.Button(basebar, text="Ambil baseline (10 s)", command=self.begin_baseline).pack(side="left")
        self.normalized = tk.BooleanVar(value=False)
        ttk.Checkbutton(basebar, text="Grafik perubahan (%)", variable=self.normalized).pack(side="left", padx=12)
        self.baseline_text = tk.StringVar(value=self.baseline.status)
        ttk.Label(basebar, textvariable=self.baseline_text, wraplength=650).pack(side="left")
        self.message = tk.StringVar(value="Belum terhubung. Tidak ada data simulasi.")
        ttk.Label(outer, textvariable=self.message, wraplength=1200).pack(anchor="w", pady=(10, 8))
        plots = ttk.Frame(outer)
        plots.pack(fill="both", expand=True)
        self.canvases = {}
        for column, address in enumerate(ADDRESSES):
            plots.columnconfigure(column, weight=1, uniform="plots")
            for channel in range(4):
                plots.rowconfigure(channel, weight=1, uniform="plots")
                canvas = tk.Canvas(plots, background=SURFACE, highlightthickness=1, highlightbackground=GRID)
                canvas.grid(row=channel, column=column, sticky="nsew", padx=(0, 8) if column == 0 else (0, 0), pady=(0, 8))
                self.canvases[address, channel] = canvas
        self.imu_text = tk.StringVar(value="IMU: menunggu data accel / gyro")
        ttk.Label(outer, textvariable=self.imu_text).pack(side="bottom", anchor="w", before=plots, pady=(4, 2))
        self.comp_text = tk.StringVar(value="Kompensasi belum aktif.")
        ttk.Label(outer, textvariable=self.comp_text, wraplength=900).pack(side="bottom", anchor="w", before=plots)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.tick()

    def toggle_connection(self):
        if self.device is not None:
            self.disconnect()
            self.message.set("Port ditutup. Grafik adalah riwayat, bukan data live.")
            return
        port = self.port.get().strip()
        if not port:
            self.message.set("Isi nomor port terlebih dahulu, misalnya COM3.")
            return
        device = serial.Serial(port=None, baudrate=self.baud, timeout=0)
        device.dtr = False
        device.rts = False
        device.port = port
        try:
            device.open()
            device.reset_input_buffer()
        except (serial.SerialException, OSError) as error:
            device.close()
            self.message.set(f"Gagal membuka {port}: {error}. Tutup monitor serial lain, lalu coba lagi.")
            return
        self.clear()
        self.isolated_mode = False
        self.phase_button.configure(state="normal" if self.data.compensator else "disabled")
        self.device = device
        self.pending.clear()
        self.connect_button.configure(text="Putuskan")
        self.port_entry.configure(state="disabled")
        self.message.set(f"{port} terbuka. Menunggu nilai raw dari firmware FDC2214_TEST, bukan scanner.")

    def disconnect(self):
        self.baseline.reset()
        if self.device is not None:
            try:
                self.device.close()
            finally:
                self.device = None
        self.connect_button.configure(text="Hubungkan")
        self.port_entry.configure(state="normal")

    def toggle_pause(self):
        self.paused = not self.paused
        self.pause_button.configure(text="Lanjutkan tampilan" if self.paused else "Jeda tampilan")

    def begin_baseline(self):
        if self.device is None:
            self.message.set("Hubungkan COM sebelum mengambil baseline.")
            return
        if not messagebox.askokcancel("Baseline tanpa beban", "Lepaskan tekanan dari SEMUA sensor dan diamkan kabel.\nKlik OK untuk merekam baseline 10 detik."):
            return
        self.baseline.begin(time.monotonic())
        self.paused = False
        self.pause_button.configure(text="Jeda tampilan")
        self.normalized.set(True)

    def begin_phase(self):
        if self.isolated_mode:
            self.message.set("Mode FDC bergantian aktif; profil kompensasi lama tidak sesuai mode ini.")
            return
        if self.device is None or not self.data.compensator:
            self.message.set("Hubungkan COM terlebih dahulu. Kalibrasi fase memerlukan sensor idle dan profil tersedia.")
            return
        self.data.compensator.begin()
        for key, points in self.data.compensated.items():
            points.clear()
            self.data.comp_filters[key].reset()
        self.paused = False
        self.pause_button.configure(text="Jeda tampilan")

    def show_imu(self):
        if self.imu_window is not None and self.imu_window.winfo_exists():
            self.imu_window.lift()
            return
        self.imu_window = tk.Toplevel(self.root)
        self.imu_window.title("BMI160 | Accel dan gyro — raw counts, belum dikalibrasi")
        self.imu_window.geometry("1000x650")
        self.imu_canvases = {}
        for column, kind in enumerate(("accel", "gyro")):
            self.imu_window.columnconfigure(column, weight=1)
            for axis in range(3):
                self.imu_window.rowconfigure(axis, weight=1)
                canvas = tk.Canvas(self.imu_window, background=SURFACE)
                canvas.grid(row=axis, column=column, sticky="nsew", padx=4, pady=4)
                self.imu_canvases[kind, axis] = canvas

    def draw_imu(self, now):
        if self.imu_window is None or not self.imu_window.winfo_exists():
            return
        live = self.imu is not None and self.device is not None and now - self.imu["received_at"] <= STALE_SECONDS
        end = max(WINDOW_SECONDS, self.imu["uptime"] if self.imu else 0.)
        start = end - WINDOW_SECONDS
        for (kind, axis), canvas in self.imu_canvases.items():
            canvas.delete("all")
            w, h = canvas.winfo_width(), canvas.winfo_height()
            segments, (low, high) = visible_segments(self.imu_history[kind, axis], start, end)
            canvas.create_text(12, 16, anchor="w", text=f"{kind.title()} {'XYZ'[axis]} | raw counts | {'LIVE' if live else 'Tidak ada data live'}", fill=INK)
            for fraction in (0., .5, 1.):
                y = h - 28 - fraction * (h - 65)
                canvas.create_line(75, y, w - 15, y, fill=GRID)
                canvas.create_text(68, y, anchor="e", text=f"{low + fraction * (high-low):.0f}", fill=MUTED)
                canvas.create_text(75 + fraction * (w-90), h - 12, text=f"{start + fraction * WINDOW_SECONDS:.1f}s", fill=MUTED)
            for segment in segments:
                xy = [v for t, value in segment for v in
                      (75 + (t-start)/WINDOW_SECONDS*(w-90), h-28-(value-low)/(high-low)*(h-65))]
                if len(xy) >= 4:
                    canvas.create_line(*xy, fill=LINE if live else MUTED, width=1.5)

    def clear(self):
        self.baseline.reset()
        self.data.clear()
        self.imu = None
        for points in self.imu_history.values():
            points.clear()
        self.paused = False
        self.pause_button.configure(text="Jeda tampilan")
        self.next_draw = 0.

    def read_serial(self, now):
        if self.device is None:
            return
        try:
            self.pending.extend(self.device.read(min(self.device.in_waiting, 16384)))
        except (serial.SerialException, OSError) as error:
            self.disconnect()
            self.message.set(f"Serial terputus: {error}. Grafik yang tersisa hanya riwayat. Hubungkan ulang untuk melanjutkan.")
            return
        while b"\n" in self.pending:
            raw, _, rest = self.pending.partition(b"\n")
            self.pending = bytearray(rest)
            line = clean_line(raw.decode("utf-8", errors="replace"))
            if self.log_file and line:
                self.log_file.write(f"{time.time():.6f}\t{line}\n")
            sample = parse_line(line)
            imu = parse_imu(line)
            if sample:
                if self.data.add(sample, now):
                    self.imu = None
                    self.baseline.reset()
                self.baseline.observe(sample, now)
                self.message.set(f"{self.port.get()}: menerima data. Jeda hanya membekukan tampilan; penerimaan tetap berjalan.")
            elif imu:
                if self.imu and (imu["sequence"] < self.imu["sequence"] or imu["uptime"] < self.imu["uptime"]):
                    for points in self.imu_history.values():
                        points.clear()
                for (kind, axis), points in self.imu_history.items():
                    if self.imu and (imu["sequence"] > self.imu["sequence"] + 1 or now - self.imu["received_at"] > STALE_SECONDS):
                        points.append((imu["uptime"], None))
                    points.append((imu["uptime"], imu[kind][axis]))
                self.imu = dict(imu, received_at=now)
            elif line.startswith(("I2C SCANNER", "SCAN_BEGIN", "SCAN_SUMMARY")):
                self.message.set("Firmware SCANNER terdeteksi: hanya memeriksa alamat. Flash I2C_SCANNER_TEST=OFF dan FDC2214_TEST=ON untuk grafik raw.")
            elif line.startswith(("IMU_ERROR", "IMU_ABSENT", "IMU_INIT")):
                self.imu = None
            elif line.split()[:2] in (["FDC_MODE", "isolated=0"], ["FDC_MODE", "isolated=1"]):
                isolated = line.split()[1] == "isolated=1"
                if isolated != self.isolated_mode:
                    self.baseline.reset()
                    self.isolated_mode = isolated
                    if self.data.compensator:
                        self.data.compensator.reset()
                    for key, points in self.data.compensated.items():
                        points.clear()
                        self.data.comp_filters[key].reset()
                self.phase_button.configure(state="disabled" if isolated or not self.data.compensator else "normal")
        if len(self.pending) > 8192:
            self.pending.clear()
            self.message.set("Baris serial rusak/terlalu panjang. Menunggu baris lengkap berikutnya.")

    def draw(self, now):
        self.draw_imu(now)
        end = self.data.end_time(now)
        start = max(0., end - WINDOW_SECONDS)
        end = max(start + WINDOW_SECONDS, end)
        for (address, channel), canvas in self.canvases.items():
            canvas.delete("all")
            width, height = canvas.winfo_width(), canvas.winfo_height()
            if width < 200 or height < 100:
                continue
            sample = self.data.latest.get(address)
            value = sample["channels"][channel] if sample else None
            stale = sample is not None and now - sample["received_at"] > STALE_SECONDS
            live = self.device is not None and sample is not None and not stale
            label = (value["label"] if live else "Data berhenti / riwayat" if sample else "Menunggu nilai raw")
            color = WARNING if not live or label != "OK" else INK
            canvas.create_text(12, 15, text=f"FDC {address}  /  CH{channel}", anchor="w", font=("Segoe UI", 11, "bold"), fill=INK)
            current = f"{value['raw']:,} counts" if live and value["raw"] is not None else "Tidak ada data live"
            canvas.create_text(width - 12, 15, text=current, anchor="e", font=("Segoe UI", 10), fill=INK)
            canvas.create_text(12, 36, text=label, anchor="w", font=("Segoe UI", 9), fill=color)
            filtered_value = self.data.filtered[address, channel][-1][1] if self.data.filtered[address, channel] else None
            compensated = self.data.compensated[address, channel]
            comp_value = compensated[-1][1] if compensated else None
            if self.filter_enabled.get():
                text = f"Filter {filtered_value:,.0f} counts" if live and filtered_value is not None else "Filter: menunggu sampel valid"
                if live and comp_value is not None:
                    text = f"Kompensasi {comp_value:,.0f} counts"
                canvas.create_text(width - 12, 36, text=text, anchor="e", font=("Segoe UI", 9), fill="#277342" if comp_value is not None else LINE)
            left, top, right, bottom = 88, 55, width - 16, height - 29
            segments, (low, high) = visible_segments(self.data.history[address, channel], start, end)
            filtered_segments, filtered_bounds = visible_segments(self.data.filtered[address, channel], start, end)
            comp_segments, comp_bounds = visible_segments(compensated, start, end)
            if self.filter_enabled.get() and filtered_segments:
                low, high = min(low, filtered_bounds[0]), max(high, filtered_bounds[1])
            if self.filter_enabled.get() and comp_segments:
                low, high = min(low, comp_bounds[0]), max(high, comp_bounds[1])
            percent_mode = self.normalized.get()
            if percent_mode:
                def convert(curves):
                    if (address, channel) not in self.baseline.values:
                        return []
                    return [[(t, self.baseline.percent((address, channel), v)) for t, v in curve] for curve in curves]
                segments, filtered_segments = convert(segments), convert(filtered_segments)
                comp_segments = []  # A baseline belongs to measured raw, not an old noise template.
                values = [v for curves in (segments, filtered_segments if self.filter_enabled.get() else []) for curve in curves for _, v in curve]
                low, high = min([0.] + values), max([0.] + values)
                pad = max((high-low)*.12, .01)
                low, high = low-pad, high+pad
            for fraction in (0., .5, 1.):
                y = bottom - fraction * (bottom - top)
                canvas.create_line(left, y, right, y, fill=GRID)
                if segments:
                    axis_value = low + fraction * (high - low)
                    canvas.create_text(left - 7, y, text=f"{axis_value:.3f}%" if percent_mode else f"{axis_value:,.0f}", anchor="e", font=("Segoe UI", 8), fill=MUTED)
                x = left + fraction * (right - left)
                canvas.create_text(x, bottom + 15, text=f"{start + fraction * WINDOW_SECONDS:.1f} s", font=("Segoe UI", 8), fill=MUTED)
            curves = [(segments, RAW_LINE if self.filter_enabled.get() else LINE, "raw")]
            if self.filter_enabled.get():
                curves.append((filtered_segments, LINE, "filtered"))
                curves.append((comp_segments, "#277342", "compensated"))
            for curve, curve_color, tag in curves:
                for segment in curve:
                    xy = [coordinate for timestamp, raw in segment for coordinate in (
                        left + (timestamp - start) / WINDOW_SECONDS * (right - left),
                        bottom - (raw - low) / (high - low) * (bottom - top))]
                    if len(xy) >= 4:
                        canvas.create_line(*xy, fill=curve_color if live else MUTED, width=1.6, tags=(tag,))
                    elif xy:
                        x, y = xy
                        canvas.create_oval(x - 2, y - 2, x + 2, y + 2, fill=curve_color, outline=curve_color, tags=(tag,))
            if not segments:
                canvas.create_text((left + right) / 2, (top + bottom) / 2, text="Ambil baseline untuk melihat persen" if percent_mode and not self.baseline.values else "Belum ada sampel di rentang ini", font=("Segoe UI", 10), fill=MUTED)
        if self.imu and self.device is not None and now - self.imu["received_at"] <= STALE_SECONDS:
            self.imu_text.set(f"IMU {self.imu['address']} (raw): Accel XYZ {self.imu['accel']}    Gyro XYZ {self.imu['gyro']}")
        else:
            self.imu_text.set("IMU: tidak ada data live")
        self.comp_text.set("FDC bergantian: semua kanal. Profil fase lama nonaktif. Laju aktual mengikuti firmware; UI bukan laju sampling."
                           if self.isolated_mode else self.data.compensator.status if self.data.compensator else
                           f"Profil kompensasi tidak tersedia: {self.profile_error}")
        self.legend.set("FDC bergantian  |  Abu-abu: raw  |  Biru: median 3 + EMA 0.10 s  |  Skala Y otomatis per kanal"
                        if self.isolated_mode else "Abu-abu: raw  |  Biru: median + EMA  |  Hijau: kompensasi periodik (uji)  |  Skala Y per kanal")

    def tick(self):
        now = time.monotonic()
        self.read_serial(now)
        if self.log_file:
            self.log_file.flush()
        self.baseline.finish(now)
        self.baseline_text.set(self.baseline.status)
        if not self.paused and now >= self.next_draw:
            self.draw(now)
            self.next_draw = now + .1
        self.root.after(50, self.tick)

    def add_mark(self):
        text = " ".join(self.mark_text.get().split())
        if not self.log_file or not text:
            return
        self.log_file.write(f"{time.time():.6f}\t# MARK {text}\n")
        self.log_file.flush()
        self.log_text.set(f"Penanda '{text}' dicatat ({time.strftime('%H:%M:%S')}) -> {self.log_path}")

    def close(self):
        if self.log_file:
            self.log_file.write(f"{time.time():.6f}\t# REKAM_SELESAI\n")
            self.log_file.close()
            self.log_file = None
        self.disconnect()
        self.root.destroy()


def self_test():
    from unittest.mock import Mock

    def fixture(sequence=1, uptime=1., address="0x2A"):
        line = f"No {sequence} | Waktu {uptime:.1f} s | FDC {address}" + "".join(
            f" | CH{c} Raw {28000000+c} 4.500 MHz [OK] status=0x{1 << (3-c):04X} flags=0x0000" for c in range(4))
        return parse_line(line)
    data = PlotData()
    assert not data.add(fixture(), 10.)
    data.add(fixture(), 10.1)
    assert len(data.history["0x2A", 0]) == 1
    data.add(fixture(3, 1.2), 10.2)
    segments, bounds = visible_segments(data.history["0x2A", 0], 0., 30.)
    assert len(segments) == 2 and bounds[0] < 28000000 < bounds[1]
    data.add(fixture(1, 1.3, "0x2B"), 10.3)
    assert data.add(fixture(0, 0.), 11.) and not data.history["0x2B", 0]
    missing = fixture(1, .1)
    missing["channels"][0]["raw"] = None
    data.add(missing, 11.1)
    assert data.history["0x2A", 0][-1][1] is None
    for seq in range(2, 500):
        data.add(fixture(seq, seq / 10.), 11. + seq / 10.)
    assert len(data.history["0x2A", 0]) <= 302
    assert all(math.isfinite(v) for v in visible_segments(data.history["0x2A", 0], 20., 50.)[1])
    assert visible_segments([], 0., 30.) == ([], (0., 1.))
    assert len(deque(range(MAX_POINTS + 10), maxlen=MAX_POINTS)) == MAX_POINTS
    root = tk.Tk()
    root.withdraw()
    app = SensorPlots(root, "TEST ONLY")
    root.update_idletasks()
    app.data.add(fixture(), time.monotonic())
    for canvas in app.canvases.values():
        canvas.winfo_width = lambda: 600
        canvas.winfo_height = lambda: 170
    app.draw(time.monotonic())
    assert len(app.canvases) == 8
    assert all(canvas.find_all() for canvas in app.canvases.values())
    app.baseline.values = {key: 28000000. for key in app.canvases}
    app.normalized.set(True)
    app.draw(time.monotonic())
    canvas = app.canvases['0x2A', 0]
    assert any('%' in canvas.itemcget(i, 'text') for i in canvas.find_all() if canvas.type(i) == 'text')
    app.normalized.set(False)
    app.toggle_pause()
    assert app.paused
    app.clear()
    assert not app.paused and not app.data.latest
    assert not app.baseline.values
    device = Mock(in_waiting=100)
    device.read.return_value = b"SCAN_SUMMARY ACK=3 FDC=2 BMI160=1\n"
    app.device = device
    app.read_serial(time.monotonic())
    assert "SCANNER" in app.message.get() and not app.data.latest
    row = "No 1 | Waktu 1.0 s | FDC 0x2A" + "".join(
        f" | CH{c} Raw {28000000+c} 4.500 MHz [OK]" for c in range(4))
    device.read.return_value = row[:30].encode()
    app.read_serial(time.monotonic())
    assert not app.data.latest
    device.read.return_value = (row[30:] + "\n").encode()
    app.read_serial(time.monotonic())
    assert app.data.latest["0x2A"]["channels"][0]["raw"] == 28000000
    device.read.return_value = b"IMU_RAW No 1 | Waktu 1.0 s | IMU 0x69 | Acc 1,2,16384 | Gyro -1,0,3\nIMU_RAW No 2 | Waktu 1.1 s | IMU 0x69 | Acc 2,3,16385 | Gyro 0,1,4\n"
    app.read_serial(time.monotonic())
    assert app.imu_history["accel", 2][-1] == (1.1, 16385)
    app.show_imu()
    for canvas in app.imu_canvases.values():
        canvas.winfo_width = lambda: 480
        canvas.winfo_height = lambda: 200
    app.draw_imu(time.monotonic())
    assert len(app.imu_canvases) == 6
    assert all(any(c.type(i) == "line" for i in c.find_all()) for c in app.imu_canvases.values())
    for seq in (2, 3, 4):
        app.data.add(fixture(seq, 1. + seq / 10.), time.monotonic())
    app.draw(time.monotonic())
    assert app.canvases["0x2A", 0].find_withtag("raw")
    assert app.canvases["0x2A", 0].find_withtag("filtered")
    app.data.compensated["0x2A", 0].append((1.5, 28000000.))
    app.draw(time.monotonic())
    assert app.canvases["0x2A", 0].find_withtag("compensated")
    app.filter_enabled.set(False)
    app.draw(time.monotonic())
    assert not app.canvases["0x2A", 0].find_withtag("filtered")
    assert not app.canvases["0x2A", 0].find_withtag("compensated")
    app.filter_enabled.set(True)
    device.read.return_value = b"FDC_MODE isolated=1 rcount=2048 settle=2048 period_ms=25\n"
    app.read_serial(time.monotonic())
    assert app.isolated_mode and app.phase_button.instate(["disabled"])
    app.begin_phase()
    assert "bergantian" in app.message.get()
    device.read.return_value = b"FDC_MODE isolated=0\n"
    app.read_serial(time.monotonic())
    assert not app.isolated_mode
    app.draw(time.monotonic() + STALE_SECONDS + 1.)
    assert "Data berhenti / riwayat" in [app.canvases["0x2A", 0].itemcget(i, "text")
                                        for i in app.canvases["0x2A", 0].find_all()
                                        if app.canvases["0x2A", 0].type(i) == "text"]
    device.read.side_effect = serial.SerialException("TEST disconnect")
    app.read_serial(time.monotonic())
    assert app.device is None and device.close.called and "terputus" in app.message.get()
    app.close()
    print("Self-test passed: eight plots, raw/filter toggle, gaps, reset, bounded history, partial serial lines, scanner, stale data and disconnect.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM3")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--log", default=None, help="Simpan semua baris serial + penanda ke file ini")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    root = tk.Tk()
    app = SensorPlots(root, args.port, args.baud, args.log)
    root.after(100, app.toggle_connection)
    try:
        root.mainloop()
    except KeyboardInterrupt:
        app.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

