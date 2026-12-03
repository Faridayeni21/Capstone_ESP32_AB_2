"""Experimental fixed periodic idle compensation. Never learns from loaded/live gait."""
import json
import math
from pathlib import Path


PROFILE_PATH = Path(__file__).parent / "dataset" / "fdc_idle_5min_20261026_analysis.json"
PHASE_CALIBRATION_SECONDS = 30.
PHASE_VALID_SECONDS = 120.
MAX_PHASE_RMS_RATIO = .35
REFERENCE = "0x2A/CH0"


class PeriodicCompensator:
    def __init__(self, profile):
        if profile.get("version") != 1 or profile.get("kind") != "fixed_periodic_idle_template":
            raise ValueError("Jenis profil idle tidak dikenal")
        self.period = float(profile["period_seconds"])
        self.harmonics = int(profile["harmonics"])
        if not math.isfinite(self.period) or not 10 <= self.period <= 120 or not 1 <= self.harmonics <= 8:
            raise ValueError("Periode / harmonik profil tidak valid")
        self.coefficients = {}
        for key, values in profile["channels"].items():
            if key not in {f"{a}/CH{c}" for a in ("0x2A", "0x2B") for c in range(4)}:
                raise ValueError("Kanal profil tidak dikenal")
            if len(values) != 1 + 2 * self.harmonics or any(not math.isfinite(v) or abs(v) > 0x0fffffff for v in values):
                raise ValueError("Koefisien profil tidak valid")
            self.coefficients[key] = list(values)
        if REFERENCE not in self.coefficients:
            raise ValueError("Profil tidak mempunyai kanal referensi")
        self.reset()

    @classmethod
    def load_default(cls):
        with PROFILE_PATH.open(encoding="utf-8-sig") as stream:
            return cls(json.load(stream)["profile"])

    def reset(self):
        self.phase = None
        self.valid_until = None
        self.samples = None
        self.status = "Belum aktif. Kalibrasi fase saat semua sensor tanpa tekanan."

    def begin(self):
        self.reset()
        self.samples = []
        self.status = "Kalibrasi fase: jangan tekan sensor / gerakkan kabel selama 30 s."

    def noise(self, key, timestamp, phase):
        values = self.coefficients[key]
        angle = 2 * math.pi * ((timestamp + phase) % self.period) / self.period
        return sum(values[2*h-1] * math.cos(h*angle) + values[2*h] * math.sin(h*angle)
                   for h in range(1, self.harmonics + 1))

    def observe(self, sample):
        if self.samples is None or sample["address"] != "0x2A":
            return
        value, timestamp = sample["channels"][0], sample["uptime"]
        if value["raw"] is None or value["label"] != "OK":
            self.samples = None
            self.status = "Kalibrasi gagal: referensi CH0 tidak valid / warning."
            return
        if self.samples:
            dt = timestamp - self.samples[-1][0]
            if dt == 0:
                return
            if not 0 < dt <= .5:
                self.samples = None
                self.status = "Kalibrasi gagal: ada gap / clock berubah."
                return
        self.samples.append((timestamp, value["raw"]))
        elapsed = timestamp - self.samples[0][0]
        self.status = f"Kalibrasi fase idle: {min(elapsed, 30):.0f}/30 s. Jangan tekan sensor."
        if elapsed < PHASE_CALIBRATION_SECONDS:
            return
        samples, self.samples = self.samples, None
        if len(samples) < 120:
            self.status = "Kalibrasi gagal: sampel terlalu sedikit."
            return
        raw = [v for _, v in samples]
        mean = sum(raw) / len(raw)
        centered = [v - mean for v in raw]
        energy = sum(v*v for v in centered) / len(centered)
        if energy < 1:
            self.status = "Kalibrasi ditolak: pola periodik tidak teramati."
            return
        best = (float("inf"), None)
        for step in range(288):
            phase = self.period * step / 288
            predicted = [self.noise(REFERENCE, t, phase) for t, _ in samples]
            mean_pred = sum(predicted) / len(predicted)
            error = sum((v - (p - mean_pred)) ** 2 for v, p in zip(centered, predicted)) / len(raw)
            if error < best[0]:
                best = error, phase
        ratio = math.sqrt(best[0] / energy)
        if ratio > MAX_PHASE_RMS_RATIO:
            self.status = "Kalibrasi ditolak: pola berubah / tidak cocok profil idle. Raw tetap tersedia."
            return
        self.phase = best[1]
        self.valid_until = timestamp + PHASE_VALID_SECONDS
        self.status = f"UJI: kompensasi 5 kanal aktif 120 s, galat fase relatif {ratio:.0%}. Warning tetap berlaku."

    def correct(self, key, timestamp, raw):
        if self.phase is None:
            return None
        if timestamp > self.valid_until or timestamp < self.valid_until - PHASE_VALID_SECONDS - .5:
            self.phase = None
            self.status = "Kompensasi habis / clock berubah. Kalibrasi ulang saat idle; raw + EMA tetap berjalan."
            return None
        if key not in self.coefficients or raw is None:
            return None
        # Subtract only a fixed time-based prediction, not other pressure-bearing channels.
        return raw - self.noise(key, timestamp, self.phase)
