"""Live serial dashboard for the existing dual-FDC diagnostic firmware."""
import argparse
import math
import os
import re
import sys
import time

import serial


HEADER = re.compile(r"No\s+(\d+)\s*\|\s*Waktu\s+([\d.]+) s\s*\|\s*FDC 0x(2[AB])")
CHANNEL = re.compile(
    r"CH([0-3]) Raw\s+(\d+)\s+([\d.]+) MHz \[([^\]]+)\]"
    r"(?: status=0x([0-9A-Fa-f]{4}) flags=0x([0-9A-Fa-f]{4}))?"
)
MISSING = re.compile(r"CH([0-3]): (BELUM ADA DATA|BELUM DIBACA|I2C GAGAL \([A-Z0-9_]+\))")
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
IMU = re.compile(r"IMU_RAW No (\d+) \| Waktu ([\d.]+) s \| IMU (0x6[89]) \| Acc (-?\d+),(-?\d+),(-?\d+) \| Gyro (-?\d+),(-?\d+),(-?\d+)")
STALE_SECONDS = 2.0


def clean_line(line):
    return "".join(c for c in ANSI.sub("", line) if c.isprintable()).strip()


def parse_line(line):
    line = clean_line(line)
    if line.startswith('F1,'):
        fields = line.split(',')
        if len(fields) != 20 or fields[3] not in ('2A', '2B'):
            return None
        try:
            seq, timestamp = int(fields[1]), int(fields[2])
            if not 0 <= seq <= 0xffffffff or not 0 <= timestamp <= 0x7fffffffffffffff:
                return None
            decoded = f'No {seq} | Waktu {timestamp / 1000000:.6f} s | FDC 0x{fields[3]}'
            for ch in range(4):
                raw, status, flags, error = fields[4+4*ch:8+4*ch]
                raw, status, flags, error = int(raw), int(status,16), int(flags,16), int(error)
                if not 0 <= raw <= 0xfffffff or not 0 <= status <= 65535 or not 0 <= flags <= 65535:
                    return None
                if error:
                    decoded += f' | CH{ch}: I2C GAGAL (ESP_ERR_READ)'
                elif not status & (1 << (3-ch)):
                    decoded += f' | CH{ch}: BELUM ADA DATA'
                else:
                    decoded += f' | CH{ch} Raw {raw} {raw*43.4/268435456:.6f} MHz [OK] status=0x{status:04X} flags=0x{flags:04X}'
            line = decoded
        except (ValueError, OverflowError):
            return None
    parts = clean_line(line).split("|")
    if len(parts) != 7:
        return None
    header = HEADER.fullmatch("|".join(parts[:3]).strip())
    if header is None:
        return None
    try:
        uptime = float(header[2])
        if not math.isfinite(uptime) or uptime < 0:
            return None
        channels = []
        for expected, text in enumerate(parts[3:]):
            text = text.strip()
            entry = CHANNEL.fullmatch(text)
            missing = MISSING.fullmatch(text)
            if entry and int(entry[1]) == expected:
                raw, mhz = int(entry[2]), float(entry[3])
                if not 0 <= raw <= 0x0FFFFFFF or not math.isfinite(mhz) or mhz < 0:
                    return None
                quality = entry[4]
                status = int(entry[5], 16) if entry[5] else None
                flags = int(entry[6], 16) if entry[6] else None
                errors = status & 0x0E00 if status is not None and status >> 14 == expected else 0
                reasons = []
                if "amplitudo" in quality or (flags or 0) & 0x1000 or errors & 0x0600:
                    reasons.append("WARN amplitudo")
                if "timeout sensor" in quality or (flags or 0) & 0x2000 or errors & 0x0800:
                    reasons.append("WARN osilasi timeout")
                if raw in (0, 0x0FFFFFFF):
                    reasons.append("WARN rentang")
                if status is not None and not status & (1 << (3 - expected)):
                    reasons.append("WARN bukan data baru")
                label = "; ".join(reasons) or ("OK" if quality == "OK" else "PERLU DICEK")
                channels.append(dict(raw=raw, mhz=mhz, label=label))
            elif missing and int(missing[1]) == expected:
                channels.append(dict(raw=None, mhz=None, label=missing[2]))
            else:
                return None
        return dict(address="0x" + header[3], sequence=int(header[1]), uptime=uptime, channels=channels)
    except (ValueError, OverflowError):
        return None


def parse_imu(line):
    match = IMU.fullmatch(clean_line(line))
    if not match:
        return None
    try:
        uptime = float(match[2])
        values = [int(match[i]) for i in range(4, 10)]
        if not math.isfinite(uptime) or uptime < 0 or any(not -32768 <= v <= 32767 for v in values):
            return None
        return dict(sequence=int(match[1]), uptime=uptime, address=match[3], accel=values[:3], gyro=values[3:])
    except (ValueError, OverflowError):
        return None


def render(latest, now, port, message, imu=None):
    lines = [
        f"SMART INSOLE - LIVE FDC + IMU | {port} | Ctrl+C untuk berhenti",
        "Raw = counts; MHz = perkiraan. OK bukan bukti sensor utuh/tekanan terkalibrasi.",
        "FDC   Kanal  Raw (counts)    MHz   ESP (s)  Status",
        "-" * 76,
    ]
    for address in ("0x2A", "0x2B"):
        sample = latest.get(address)
        stale = sample is not None and now - sample["received_at"] > STALE_SECONDS
        for ch in range(4):
            value = sample["channels"][ch] if sample else None
            if not sample or stale:
                raw, mhz, uptime = "--", "--", "--"
                label = "DATA LAMA / TERPUTUS" if stale else "MENUNGGU DATA"
            else:
                raw = f"{value['raw']:,}" if value["raw"] is not None else "--"
                mhz = f"{value['mhz']:.3f}" if value["mhz"] is not None else "--"
                uptime, label = f"{sample['uptime']:.1f}", value["label"]
            lines.append(f"{address} CH{ch} {raw:>13} {mhz:>6} {uptime:>9}  {label}")
    lines.append("-" * 76)
    if imu and now - imu["received_at"] <= STALE_SECONDS:
        lines += [f"IMU {imu['address']} | {imu['uptime']:.1f} s | RAW COUNTS (belum kalibrasi)",
                  "Accel XYZ : " + ", ".join(str(v) for v in imu["accel"]),
                  "Gyro XYZ  : " + ", ".join(str(v) for v in imu["gyro"])]
    else:
        lines += ["IMU: DATA LAMA / TERPUTUS" if imu else "IMU: MENUNGGU DATA", "Accel XYZ : --", "Gyro XYZ  : --"]
    lines.append("Catatan: " + message[:150])
    return "\n".join(lines)


def enable_screen_refresh():
    if not sys.stdout.isatty():
        return False
    if os.name != "nt":
        return True
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetStdHandle.argtypes = [wintypes.DWORD]
    kernel.GetStdHandle.restype = wintypes.HANDLE
    kernel.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    handle, mode = kernel.GetStdHandle(-11), wintypes.DWORD()
    return bool(kernel.GetConsoleMode(handle, ctypes.byref(mode)) and
                kernel.SetConsoleMode(handle, mode.value | 0x0004))


def self_test():
    compact = 'F1,9,1200000,2A' + ''.join(f',28000000,{1 << (3-c):04X},0000,0' for c in range(4))
    assert parse_line(compact)['sequence'] == 9
    assert parse_line(compact.replace(',0000,0', ',1000,0', 1))['channels'][0]['label'] == 'WARN amplitudo'
    assert parse_line(compact + ',extra') is None
    assert parse_line(compact.replace('28000000', '268435456')) is None
    assert parse_line(compact.replace(',0000,0', ',0000,1', 1))['channels'][0]['raw'] is None
    row = "No 9 | Waktu 1.2 s | FDC 0x2A" + "".join(
        f" | CH{ch} Raw {100+ch} 0.001 MHz [OK] status=0x{1 << (3-ch):04X} flags=0x0000"
        for ch in range(4))
    sample = parse_line(row)
    assert sample and sample["sequence"] == 9 and len(sample["channels"]) == 4
    assert all(v["label"] == "OK" for v in sample["channels"])
    assert parse_line(row.replace("flags=0x0000", "flags=0x1000", 1))["channels"][0]["label"] == "WARN amplitudo"
    assert parse_line(row.replace("CH1 Raw", "CH0 Raw")) is None
    assert parse_line(row.replace("Raw 100 ", "Raw 268435456 ")) is None
    assert parse_line(row.rsplit("|", 1)[0]) is None
    assert parse_line(row.replace("0.001 MHz", "NaN MHz")) is None
    assert parse_line("SCAN_SUMMARY ACK=0") is None
    offline = "No 1 | Waktu 0.1 s | FDC 0x2B" + "".join(f" | CH{ch}: BELUM DIBACA" for ch in range(4))
    assert all(v["raw"] is None for v in parse_line(offline)["channels"])
    failed = offline.replace("CH0: BELUM DIBACA", "CH0: I2C GAGAL (ESP_ERR_TIMEOUT)")
    assert parse_line(failed)["channels"][0]["raw"] is None
    assert "I2C GAGAL" in parse_line(failed)["channels"][0]["label"]
    sample["received_at"] = 1.0
    assert "DATA LAMA" in render({"0x2A": sample}, 4.0, "TEST", "")
    assert "100" not in render({"0x2A": sample}, 4.0, "TEST", "")
    assert "MENUNGGU DATA" in render({}, 1.0, "TEST", "")
    assert clean_line("\x1b[31mtest\x00\r\n") == "test"
    imu = parse_imu("IMU_RAW No 1 | Waktu 0.2 s | IMU 0x69 | Acc -32768,0,32767 | Gyro 1,-2,3")
    assert imu and imu["accel"] == [-32768, 0, 32767] and imu["gyro"] == [1, -2, 3]
    assert parse_imu("IMU_RAW No 1 | Waktu 0.2 s | IMU 0x69 | Acc 32768,0,1 | Gyro 1,2,3") is None
    imu["received_at"] = 1.0
    assert "-32768" in render({}, 1.5, "TEST", "", imu)
    assert "-32768" not in render({}, 4.0, "TEST", "", imu)
    print("Self-test passed: parser, warnings, missing channels, stale data, terminal text.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM3")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    latest, pending, latest_imu = {}, bytearray(), None
    message = "Menunggu firmware dual FDC; jika hanya scanner, flash FDC2214_TEST dahulu."
    refresh = enable_screen_refresh()
    device = serial.Serial(port=None, baudrate=115200, timeout=0.1)
    device.dtr = False
    device.rts = False
    device.port = args.port
    last_render = 0.0
    try:
        device.open()
        device.reset_input_buffer()
        if refresh:
            print("\x1b[2J\x1b[H\x1b[?25l", end="", flush=True)
        while True:
            pending.extend(device.read(512))
            while b"\n" in pending:
                line, _, remaining = pending.partition(b"\n")
                pending = bytearray(remaining)
                line = clean_line(line.decode("utf-8", errors="replace"))
                sample = parse_line(line)
                imu = parse_imu(line)
                if sample:
                    sample["received_at"] = time.monotonic()
                    previous = latest.get(sample["address"])
                    if previous and sample["sequence"] < previous["sequence"]:
                        latest.clear()  # A reboot must not leave the other board looking live.
                        latest_imu = None
                    latest[sample["address"]] = sample
                    if message.startswith("Menunggu firmware dual FDC;"):
                        message = "Data FDC diterima. Perhatikan warning; tidak ada normalisasi/kalibrasi otomatis."
                elif imu:
                    if latest_imu and imu["sequence"] < latest_imu["sequence"]:
                        latest.clear()
                    imu["received_at"] = time.monotonic()
                    latest_imu = imu
                elif line:
                    message = line
                    if line.startswith(("IMU_ERROR", "IMU_ABSENT", "IMU_INIT")):
                        latest_imu = None
            if len(pending) > 8192:
                pending.clear()
                message = "Baris serial terlalu panjang/rusak; menunggu baris lengkap berikutnya."
            now = time.monotonic()
            if now - last_render >= (0.25 if refresh else 1.0):
                screen = render(latest, now, args.port, message, latest_imu)
                print(("\x1b[H" + screen + "\x1b[J") if refresh else screen + "\n", flush=True)
                last_render = now
    except KeyboardInterrupt:
        print("\nMonitor dihentikan.")
        return 0
    except (serial.SerialException, OSError) as error:
        print(f"\nSerial gagal: {error}\nTutup monitor COM lain, cek USB/nomor COM, lalu jalankan lagi.", file=sys.stderr)
        return 1
    finally:
        device.close()
        if refresh:
            print("\x1b[?25h", end="", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
