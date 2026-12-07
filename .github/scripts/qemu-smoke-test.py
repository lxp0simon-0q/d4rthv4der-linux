#!/usr/bin/env python3
"""
Boot the freshly built ISO in QEMU and fail unless the live session reaches
the niri desktop.

Why a screenshot and not a serial log: the live session is started by fish on
tty1, which execs `niri-session`; niri then spawns `waybar` and
`swaybg -c 1a0000`. swaybg paints the entire output solid #1a0000, so once the
desktop is actually up nearly every pixel on the emulated screen is that
colour. If the kernel panics, niri crashes, or the autostart never fires, the
screen stays black (or still shows console text). That difference is what this
script asserts, using the QEMU monitor's `screendump` command.

Nothing inside the ISO is modified or special-cased for the test, and the same
check runs for both boot modes: SeaBIOS (bios) and OVMF (uefi).

Exit codes: 0 = desktop rendered, 1 = boot/session failed, 2 = harness error.
"""

import argparse
import glob
import os
import socket
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

# Pixels within this distance of the wallpaper colour count as "desktop".
# swaybg paints #1a0000 = (26, 0, 0). Plain black (0, 0, 0) is 26 away, so a
# black screen - panic, or niri never starting - is never mistaken for it.
COLOR_TOLERANCE = 10


def log(message):
    print(message, flush=True)


def fail(message, code=1):
    log("")
    log(f"FAILED: {message}")
    sys.exit(code)


# ---------------------------------------------------------------------------
# QEMU command line
# ---------------------------------------------------------------------------
def find_qemu():
    for name in ("qemu-system-x86_64",):
        for directory in os.environ.get("PATH", "").split(os.pathsep):
            candidate = Path(directory) / name
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
    fail("qemu-system-x86_64 not found; install the 'qemu-system-x86' package", code=2)


def acceleration():
    # KVM is not available in GitHub Actions containers; TCG works everywhere.
    if Path("/dev/kvm").exists() and os.access("/dev/kvm", os.R_OK | os.W_OK):
        return ["-accel", "kvm"]
    return ["-accel", "tcg,thread=multi"]


def ovmf_firmware(outdir):
    """Return (code_path, vars_copy_path) for a writable OVMF setup."""
    candidates = [
        "/usr/share/edk2/x64/OVMF_CODE.4m.fd",
        "/usr/share/edk2/x64/OVMF_CODE.fd",
        "/usr/share/edk2-ovmf/x64/OVMF_CODE.fd",
        "/usr/share/ovmf/x86_64/OVMF_CODE.fd",
        "/usr/share/OVMF/OVMF_CODE.fd",
    ]
    code = next((c for c in candidates if Path(c).is_file()), None)
    if code is None:
        # Fall back to any non-SecureBoot OVMF build that is installed.
        found = sorted(
            p
            for p in glob.glob("/usr/share/*/*/OVMF_CODE*.fd") + glob.glob("/usr/share/*/*/*/OVMF_CODE*.fd")
            if "secboot" not in p.lower() and "ms" not in Path(p).stem.lower()
        )
        code = found[0] if found else None
    if code is None:
        fail("no OVMF firmware found; install the 'edk2-ovmf' package", code=2)

    # The variables store must be writable, so copy it next to our artifacts.
    vars_src = Path(code).with_name(Path(code).name.replace("CODE", "VARS"))
    if not vars_src.is_file():
        fail(f"OVMF variables store not found next to {code}", code=2)
    vars_copy = Path(outdir) / "OVMF_VARS.fd"
    vars_copy.write_bytes(vars_src.read_bytes())
    log(f"UEFI firmware: {code}")
    return code, str(vars_copy)


def build_command(args, iso, outdir):
    qemu = find_qemu()
    monitor = Path(outdir) / "monitor.sock"
    serial = Path(outdir) / "serial.log"
    for stale in (monitor,):
        if stale.exists():
            stale.unlink()

    # BIOS machines are i440fx-era, UEFI machines are q35-era: mirror that so
    # the two runs look like the hardware they represent.
    machine = "q35" if args.firmware == "uefi" else "pc"

    cmd = [
        qemu,
        "-name", f"d4rthv4der-{args.firmware}",
        "-machine", machine,
        *acceleration(),
        "-cpu", "max",
        "-smp", str(args.cpus),
        "-m", str(args.memory),
        "-display", "none",
        "-vga", "std",
        "-monitor", f"unix:{monitor},server=on,wait=off",
        "-serial", f"file:{serial}",
        "-cdrom", str(iso),
        "-boot", "order=d,menu=off",
        # Exit instead of rebooting on triple faults, so a panic is detected
        # quickly rather than looping until the timeout.
        "-no-reboot",
        "-nic", "user,model=e1000",
        "-rtc", "base=utc",
    ]

    if args.firmware == "uefi":
        code, vars_copy = ovmf_firmware(outdir)
        cmd += [
            "-drive", f"if=pflash,format=raw,readonly=on,file={code}",
            "-drive", f"if=pflash,format=raw,file={vars_copy}",
        ]
    return cmd


# ---------------------------------------------------------------------------
# QEMU monitor
# ---------------------------------------------------------------------------
class Monitor:
    def __init__(self, path, timeout=10.0, process=None):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        deadline = time.time() + 30
        while True:
            try:
                self.sock.connect(str(path))
                break
            except OSError:
                # Do not sit out the whole retry window when QEMU already died.
                if process is not None and process.poll() is not None:
                    raise RuntimeError(
                        f"QEMU exited with code {process.returncode} before opening its monitor"
                    )
                if time.time() > deadline:
                    raise RuntimeError(f"could not connect to QEMU monitor {path}")
                time.sleep(0.5)
        self.buffer = b""
        self._read_until_prompt()

    def _read_until_prompt(self):
        while not self.buffer.rstrip().endswith(b"(qemu)"):
            chunk = self.sock.recv(65536)
            if not chunk:
                raise RuntimeError("QEMU monitor closed the connection")
            self.buffer += chunk
        text = self.buffer.decode(errors="replace")
        self.buffer = b""
        return text

    def command(self, line):
        self.sock.sendall(line.encode() + b"\n")
        return self._read_until_prompt()

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# PPM screenshot parsing
# ---------------------------------------------------------------------------
def read_ppm(path):
    """Parse a binary P6 PPM into (width, height, bytes_per_pixel data)."""
    data = Path(path).read_bytes()
    if not data.startswith(b"P6"):
        raise ValueError("not a binary PPM (P6) file")

    index = 2
    fields = []
    while len(fields) < 3:
        while index < len(data) and data[index:index + 1] in b" \t\r\n":
            index += 1
        if data[index:index + 1] == b"#":
            while index < len(data) and data[index] != 0x0A:
                index += 1
            continue
        start = index
        while index < len(data) and data[index:index + 1] not in b" \t\r\n":
            index += 1
        if index == start:
            raise ValueError("truncated PPM header")
        fields.append(int(data[start:index]))

    index += 1  # exactly one whitespace byte before the raster
    width, height, maxval = fields
    if maxval > 255:
        raise ValueError(f"unsupported PPM maxval {maxval}")
    pixels = data[index:]
    expected = width * height * 3
    if len(pixels) < expected:
        raise ValueError(f"truncated PPM raster: {len(pixels)} of {expected} bytes")
    return width, height, pixels[:expected]


def desktop_coverage(width, height, pixels, target=(26, 0, 0), step=3):
    """Fraction of sampled pixels that match the swaybg wallpaper colour."""
    matched = 0
    total = 0
    for y in range(0, height, step):
        row = y * width * 3
        for x in range(0, width, step):
            offset = row + x * 3
            r, g, b = pixels[offset], pixels[offset + 1], pixels[offset + 2]
            if (
                abs(r - target[0]) <= COLOR_TOLERANCE
                and abs(g - target[1]) <= COLOR_TOLERANCE
                and abs(b - target[2]) <= COLOR_TOLERANCE
            ):
                matched += 1
            total += 1
    return matched / total if total else 0.0


def save_png(ppm_path, png_path):
    """Convert the last screenshot to PNG so it can be viewed in the browser."""
    try:
        width, height, pixels = read_ppm(ppm_path)
    except (OSError, ValueError):
        return None

    rows = bytearray()
    stride = width * 3
    for y in range(height):
        rows.append(0)  # PNG filter type 0 (None)
        rows += pixels[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(rows), 6))
    png += chunk(b"IEND", b"")
    Path(png_path).write_bytes(png)
    return png_path


def color_report(width, height, pixels, target=(26, 0, 0)):
    counts = {}
    for y in range(0, height, 16):
        row = y * width * 3
        for x in range(0, width, 16):
            offset = row + x * 3
            key = (pixels[offset], pixels[offset + 1], pixels[offset + 2])
            counts[key] = counts.get(key, 0) + 1
    top = sorted(counts.items(), key=lambda item: item[1], reverse=True)[:5]
    lines = [f"  size: {width}x{height}"]
    for color, count in top:
        distance = max(abs(color[0] - target[0]), abs(color[1] - target[1]), abs(color[2] - target[2]))
        note = " <- wallpaper colour" if distance <= COLOR_TOLERANCE else ""
        lines.append(f"  #{color[0]:02x}{color[1]:02x}{color[2]:02x}  {count} samples{note}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def parse_args():
    parser = argparse.ArgumentParser(description="Boot a d4rthv4der ISO in QEMU and check for the niri desktop.")
    parser.add_argument("--iso", required=True, help="path to the .iso to boot")
    parser.add_argument("--firmware", required=True, choices=("bios", "uefi"))
    parser.add_argument("--timeout", type=int, default=900, help="seconds to wait for the desktop (default: 900)")
    parser.add_argument("--outdir", default="boot-test", help="directory for screenshots and logs")
    parser.add_argument("--memory", type=int, default=3072, help="guest RAM in MiB (default: 3072)")
    parser.add_argument("--cpus", type=int, default=4)
    parser.add_argument("--min-coverage", type=float, default=0.5,
                        help="fraction of the screen that must show the wallpaper (default: 0.5)")
    return parser.parse_args()


def main():
    args = parse_args()

    iso = Path(args.iso).resolve()
    if not iso.is_file():
        fail(f"ISO not found: {iso}", code=2)
    if iso.stat().st_size < 100 * 1024 * 1024:
        fail(f"{iso} is only {iso.stat().st_size} bytes - not a real ISO", code=2)

    outdir = Path(args.outdir).resolve()
    outdir.mkdir(parents=True, exist_ok=True)

    log(f"Booting {iso.name} ({iso.stat().st_size / 1024 / 1024:.0f} MiB) with {args.firmware.upper()} firmware")
    command = build_command(args, iso, outdir)
    log("QEMU: " + " ".join(command))

    qemu_log = open(outdir / "qemu.log", "wb")
    process = subprocess.Popen(command, stdout=qemu_log, stderr=subprocess.STDOUT)
    started = time.time()
    monitor = None
    screenshot = outdir / "screen.ppm"
    last_coverage = 0.0
    monitor_errors = 0

    try:
        # Give QEMU a moment to create the monitor socket.
        time.sleep(2)
        try:
            monitor = Monitor(outdir / "monitor.sock", process=process)
        except RuntimeError as exc:
            process.kill()
            fail(f"{exc}\nQEMU log:\n{tail(outdir / 'qemu.log')}")

        while True:
            elapsed = int(time.time() - started)
            if process.poll() is not None:
                fail(
                    f"QEMU exited after {elapsed}s with code {process.returncode} "
                    "(guest reset or emulator error - usually a boot failure)\n"
                    f"QEMU log:\n{tail(outdir / 'qemu.log')}\n"
                    f"Serial log:\n{tail(outdir / 'serial.log')}"
                )
            if elapsed > args.timeout:
                png = save_png(screenshot, outdir / "failure.png")
                prefix = f"last screen saved to {png}\n" if png else ""
                fail(
                    prefix
                    + f"timed out after {args.timeout}s waiting for the niri desktop; "
                    f"best screen coverage was {last_coverage * 100:.1f}%\n"
                    f"Last screen:\n{last_screen_report(screenshot)}\n"
                    f"Serial log:\n{tail(outdir / 'serial.log')}\n"
                    f"QEMU log:\n{tail(outdir / 'qemu.log')}"
                )

            if screenshot.exists():
                screenshot.unlink()
            try:
                monitor.command(f"screendump {screenshot}")
                monitor_errors = 0
            except (OSError, RuntimeError) as exc:
                monitor_errors += 1
                if monitor_errors > 5:
                    fail(f"lost the QEMU monitor: {exc}")
                time.sleep(5)
                continue

            try:
                width, height, pixels = wait_for_screenshot(screenshot)
            except (OSError, ValueError) as exc:
                log(f"t+{elapsed:>4}s  screenshot not readable yet ({exc})")
                time.sleep(10)
                continue

            coverage = desktop_coverage(width, height, pixels)
            last_coverage = max(last_coverage, coverage)
            log(f"t+{elapsed:>4}s  {width}x{height}  wallpaper coverage {coverage * 100:5.1f}%")

            if coverage >= args.min_coverage:
                log("")
                log(f"PASS: the live session reached niri {elapsed}s after boot "
                    f"({coverage * 100:.1f}% of the screen is the swaybg wallpaper).")
                log("Screen contents:\n" + color_report(width, height, pixels))
                screenshot.rename(outdir / "desktop.ppm")
                png = save_png(outdir / "desktop.ppm", outdir / "desktop.png")
                if png:
                    log(f"Screenshot saved to {png}")
                return 0

            time.sleep(10)
    finally:
        if monitor is not None:
            try:
                monitor.command("quit")
            except (OSError, RuntimeError):
                pass
            monitor.close()
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
        qemu_log.close()


def wait_for_screenshot(path, timeout=15.0):
    """Wait until QEMU has finished writing the PPM, then parse it."""
    deadline = time.time() + timeout
    previous = -1
    while time.time() < deadline:
        if path.exists():
            size = path.stat().st_size
            if size > 0 and size == previous:
                return read_ppm(path)
            previous = size
        time.sleep(0.3)
    raise ValueError("screendump did not appear")


def last_screen_report(path):
    try:
        width, height, pixels = read_ppm(path)
    except (OSError, ValueError):
        return "  (no screenshot captured)"
    return color_report(width, height, pixels)


def tail(path, lines=40):
    try:
        content = Path(path).read_text(errors="replace").splitlines()
    except OSError:
        return "  (no log)"
    return "\n".join("  " + line for line in content[-lines:]) or "  (empty)"


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
