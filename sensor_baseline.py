"""Session-only unloaded baseline. Relative raw change is not physical pressure."""
from statistics import median

KEYS = [(a, c) for a in ("0x2A", "0x2B") for c in range(4)]
# Amplitude warnings are accepted for this comparison baseline, but a warned raw
# is not a validated measurement. Structural failures still reject the capture.
UNUSABLE_REASONS = ("timeout", "rentang", "bukan data baru")


class Baseline:
    def __init__(self):
        self.reset()

    def reset(self):
        self.values = {}
        self.started = None
        self.samples = {k: [] for k in KEYS}
        self.previous = {}
        self.warned = set()
        self.status = "Baseline belum diambil."

    def begin(self, now):
        self.reset()
        self.started = now
        self.status = "Baseline 10 detik: semua sensor harus tanpa tekanan."

    def observe(self, sample, now):
        if self.started is None:
            return
        address = sample['address']
        previous = self.previous.get(address)
        if previous and (sample['sequence'] != previous[0] + 1 or now - previous[1] > 1):
            self.reset()
            self.status = "Baseline gagal: data terputus / urutan berubah. Ulangi."
            return
        self.previous[address] = (sample['sequence'], now)
        for c, v in enumerate(sample['channels']):
            if v['raw'] is None or not 0 < v['raw'] < 0x0fffffff or \
                    any(reason in v['label'] for reason in UNUSABLE_REASONS):
                self.reset()
                self.status = f"Baseline gagal: {address} CH{c} tidak dapat dipakai ({v['label']})."
                return
            if 'amplitudo' in v['label']:
                self.warned.add((address, c))
            if len(self.samples[address, c]) < 2000:
                self.samples[address, c].append(v['raw'])

    def finish(self, now):
        if self.started is None:
            return
        elapsed = now - self.started
        if elapsed < 10:
            self.status = f"Baseline {elapsed:.0f}/10 detik: jangan tekan sensor."
            return
        values = {}
        for key, samples in self.samples.items():
            if len(samples) < 25 or now - self.previous.get(key[0], (0, -1e9))[1] > 1:
                self.reset()
                self.status = "Baseline gagal: sampel kurang / stream berhenti."
                return
            base = median(samples)
            # Diagnostic stability screen, not a measured pressure tolerance.
            if (max(samples) - min(samples)) / base > .005:
                self.reset()
                self.status = f"Baseline gagal: {key[0]} CH{key[1]} berubah >0.5%. Ulangi saat diam."
                return
            values[key] = base
        self.values = values
        self.started = None
        warned = f"; {len(self.warned)} kanal berwarning amplitudo (raw tidak tervalidasi)" if self.warned else ""
        self.status = f"Baseline aktif (sesi ini){warned}. Positif = raw turun; persen bukan persen beban."

    def percent(self, key, raw):
        base = self.values.get(key)
        return None if base is None or raw is None else 100 * (base - raw) / base
