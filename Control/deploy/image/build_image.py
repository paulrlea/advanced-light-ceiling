"""Create a preinstalled Le Potato image using a portable Linux VM on Windows."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import hashlib, json, lzma, queue, re, secrets, shutil, subprocess, sys, tarfile, threading, time, urllib.request

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]
BUILD, DOWNLOADS, OUTPUT = ROOT / "build", ROOT / "build/downloads", ROOT / "output"
SHARE = BUILD / "share"
IMAGE = OUTPUT / "lightceiling-lepotato-2026-10-13.img"
COMPRESSED = IMAGE.with_suffix(".img.xz")

def log(message):
    print(message, flush=True)

def checksum(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()

def get_base_image():
    expected, name = (DOWNLOADS / "armbian-lepotato.img.xz.sha").read_text().split()
    name = name.lstrip("*")
    assert re.fullmatch(r"Armbian_[A-Za-z0-9_.-]+\.img\.xz", name)
    target = DOWNLOADS / "armbian-custom-base.img.xz"
    for candidate in (DOWNLOADS / "armbian-lepotato.img.xz", target):
        if candidate.exists() and checksum(candidate) == expected:
            return candidate, expected, name
    url = (BUILD / "fast-mirror.txt").read_text().strip()
    with urllib.request.urlopen(urllib.request.Request(url, headers={"Range":"bytes=0-0"}), timeout=90) as response:
        size = int(response.headers["Content-Range"].rsplit("/", 1)[1])
        response.read()
    def fetch(index):
        start, end = size * index // 4, size * (index + 1) // 4 - 1
        part = DOWNLOADS / f"base-image.part{index}"
        request = urllib.request.Request(url, headers={"Range":f"bytes={start}-{end}"})
        with urllib.request.urlopen(request, timeout=90) as response, part.open("wb") as output:
            assert response.status == 206
            assert response.headers["Content-Range"].startswith(f"bytes {start}-{end}/")
            shutil.copyfileobj(response, output, 1024 * 1024)
        assert part.stat().st_size == end - start + 1
        log(f"Base image download: section {index + 1}/4 ready")
        return part
    log("Downloading the Armbian base from the nearby official mirror")
    with ThreadPoolExecutor(max_workers=4) as pool:
        parts = list(pool.map(fetch, range(4)))
    with target.open("wb") as output:
        for part in parts:
            with part.open("rb") as source:
                shutil.copyfileobj(source, output, 16 * 1024 * 1024)
    assert checksum(target) == expected, "Armbian checksum mismatch"
    log("PASS: Armbian base SHA-256 verified")
    return target, expected, name

def prepare_share():
    SHARE.mkdir(exist_ok=True)
    for name in ("provision.sh", "guest-build.sh", "lightceiling-panel.service", "lightceiling-launch", "lightceiling-firstboot", "lightceiling-firstboot.service", "99-lightceiling.rules"):
        shutil.copyfile(ROOT / name, SHARE / name)
    for name in ("modloop-virt", "qemu-aarch64-static"):
        shutil.copyfile(DOWNLOADS / (name + "-arm64" if name == "modloop-virt" else name), SHARE / name)
    password_file = BUILD / "operator-password.txt"
    if not password_file.exists():
        password_file.write_text(secrets.token_urlsafe(18) + "\n")
    # Bytes, not text: text mode on Windows wrote CRLF, and the CR ended up in roof's password.
    (SHARE / "lightceiling-password").write_bytes(password_file.read_text().strip().encode() + b"\n")
    sources = list((REPO / "Control/panel").glob("*"))
    sources += [REPO / "Control/effect_catalog.json", REPO / "Control/fixtures/mpk_relative_knobs.log", REPO / "Control/deploy/README.md", REPO / "README.md"]
    for pattern in ("*.sh", "*.service", "*.timer", "bin/*.sh"):
        sources += list((REPO / "Control/deploy").glob(pattern))
    with tarfile.open(SHARE / "lightceiling-app.tar.gz", "w:gz") as archive:
        for path in sorted(sources):
            if path.is_file():
                info = archive.gettarinfo(str(path), path.relative_to(REPO).as_posix())
                info.mode = 0o755 if path.suffix == ".sh" else 0o644
                info.uid = info.gid = 0
                info.uname = info.gname = "root"
                with path.open("rb") as stream:
                    archive.addfile(info, stream)
    return password_file

class Files(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(SHARE), **kwargs)
    def log_message(self, *_args):
        pass
    def do_POST(self):
        size = int(self.headers.get("Content-Length", "0"))
        if self.path != "/verification.png" or not 0 < size < 8 * 1024 * 1024:
            self.send_error(400)
            return
        data = self.rfile.read(size)
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            self.send_error(400)
            return
        (OUTPUT / "panel-verification.png").write_bytes(data)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"saved\n")

def customize_image():
    (BUILD / "console-command.txt").unlink(missing_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 8766), Files)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    qemu = Path((BUILD / "qemu-path.txt").read_text().strip()).parent / "qemu-system-aarch64.exe"
    bios = next(qemu.parent.rglob("bios-256k.bin"))
    command = [str(qemu), "-machine", "virt", "-accel", "tcg,thread=multi", "-cpu", "cortex-a53", "-m", "3072", "-smp", "4", "-display", "none", "-monitor", "none", "-serial", "stdio", "-no-reboot", "-netdev", "user,id=net0", "-device", "virtio-net-device,netdev=net0", "-kernel", str(DOWNLOADS / "vmlinuz-virt-arm64"), "-initrd", str(DOWNLOADS / "initramfs-virt-arm64"), "-append", "console=ttyAMA0 ip=dhcp modules=loop,squashfs,virtio_blk,virtio_net alpine_repo=https://dl-cdn.alpinelinux.org/alpine/v3.22/main modloop=http://10.0.2.2:8766/modloop-virt", "-drive", f"file={IMAGE},format=raw,if=none,id=disk0", "-device", "virtio-blk-device,drive=disk0"]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0, creationflags=subprocess.CREATE_NO_WINDOW)
    (BUILD / "qemu.pid").write_text(str(process.pid))
    received = queue.Queue()
    def reader():
        while data := process.stdout.read(4096):
            received.put(data)
        received.put(None)
    threading.Thread(target=reader, daemon=True).start()
    tail = ""
    logged_in = launched = success = False
    started = progress = time.monotonic()
    def send_line(command):
        # Feed UART input at keyboard speed; a bulk pipe write can overflow its FIFO.
        for value in command.encode() + b"\n":
            process.stdin.write(bytes([value]))
            process.stdin.flush()
            time.sleep(0.02)
    try:
        with (BUILD / "build-console.log").open("wb") as transcript:
            while time.monotonic() - started < 14400:
                try:
                    data = received.get(timeout=1)
                except queue.Empty:
                    manual = BUILD / "console-command.txt"
                    if manual.exists():
                        command_text = manual.read_text().strip()
                        manual.unlink()
                        send_line(command_text)
                    if process.poll() is not None:
                        break
                    if time.monotonic() - progress > 45:
                        log("Image builder is working; details are in build/build-console.log")
                        progress = time.monotonic()
                    continue
                if data is None:
                    break
                transcript.write(data)
                transcript.flush()
                text = data.decode("utf-8", errors="replace")
                tail = (tail + text)[-16000:]
                for line in text.splitlines():
                    if any(marker in line for marker in ("IMAGE STAGE:", "IMAGE PROVISIONING VERIFIED", "LIGHTCEILING_IMAGE_SUCCESS", "PASS:", "FAIL:", "ERROR:", "Error:", "Traceback")):
                        log(line.strip())
                if not logged_in and re.search(r"login:\s*$", tail):
                    log("Portable Linux VM booted")
                    send_line("root")
                    logged_in = True
                elif logged_in and not launched and "localhost:~#" in tail:
                    log("Starting image customization and ARM64 checks")
                    send_line("wget -q -O /tmp/lightceiling-build.sh http://10.0.2.2:8766/guest-build.sh && sh /tmp/lightceiling-build.sh")
                    launched = True
                if "LIGHTCEILING_IMAGE_SUCCESS" in tail:
                    success = True
            process.wait(timeout=15)
        if not success:
            raise RuntimeError("Image customization failed; see build/build-console.log")
        assert (OUTPUT / "panel-verification.png").exists()
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=15)
        server.shutdown()
        server.server_close()

def main():
    OUTPUT.mkdir(exist_ok=True)
    if COMPRESSED.exists():
        raise RuntimeError("Output already exists; choose a new image name before rebuilding")
    base, base_hash, base_name = get_base_image()
    password_file = prepare_share()
    resume = "--resume" in sys.argv
    if resume:
        assert IMAGE.stat().st_size == 4 * 1024**3
        log("Resuming the existing image after interrupted provisioning")
    else:
        log("Expanding the base image into a 4 GiB working image")
        with lzma.open(base, "rb") as source, IMAGE.open("wb") as output:
            shutil.copyfileobj(source, output, 16 * 1024 * 1024)
        assert IMAGE.stat().st_size < 4 * 1024**3
    with IMAGE.open("r+b") as image:
        header = image.read(512)
        assert header[510:512] == b"\x55\xaa"
        partitions = [header[446 + i * 16:462 + i * 16] for i in range(4)]
        active = [p for p in partitions if p[4] != 0]
        assert len(active) == 1 and active[0][4] == 0x83, "Unexpected partition layout"
        image.truncate(4 * 1024**3)
    customize_image()
    log("Compressing the finished flashable image")
    archive_tool = (BUILD / "7zip-path.txt").read_text().strip()
    subprocess.run([archive_tool, "a", "-txz", "-mx=3", "-mmt=2", str(COMPRESSED), str(IMAGE), "-bso0", "-bsp0"], check=True)
    image_hash = checksum(COMPRESSED)
    (OUTPUT / "SHA256SUMS.txt").write_text(f"{image_hash}  {COMPRESSED.name}\n")
    revision = subprocess.check_output(["git", "-C", str(REPO), "rev-parse", "HEAD"], text=True).strip()
    manifest = dict(board="Original Libre Computer AML-S905X-CC (Le Potato)", storage="16 GB or larger", base_image=base_name, base_sha256=base_hash, application_commit=revision, startup_link="teensy", image_sha256=image_hash, raw_bytes=IMAGE.stat().st_size, compressed_bytes=COMPRESSED.stat().st_size, physical_board_tested=False, verification=["ARM64 panel model checks", "ARM64 keyboard fallback checks", "ARM64 offscreen UI", "linuxfb plugin present", "systemd unit validation", "ext4 filesystem check"])
    (OUTPUT / "build-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    password = password_file.read_text().strip()
    (OUTPUT / "LOGIN.txt").write_text("LightCeiling maintenance account\nHost: lightceiling.local (Ethernet DHCP)\nUser: roof\nPassword: " + password + "\nChange the password after login with: passwd\nRoot login is disabled. Use sudo for maintenance.\n")
    instructions = f"""# LightCeiling Le Potato image

Flash {COMPRESSED.name} with balenaEtcher or Armbian Imager to a 16 GB or larger microSD card. The raw .img file is also available.

Target: original Libre Computer AML-S905X-CC, not Le Potato V2.
Application revision: {revision[:7]}. Base: {base_name}.

Connect HDMI, the MPK mini, and the Teensy running this project's LED firmware by USB, then power the Le Potato. The panel starts automatically, waits for absent USB devices, and reconnects when they appear. It needs no internet connection to start; packages and the catalog are preinstalled. Armbian's first-boot filesystem expansion is retained.

For maintenance, connect Ethernet and use LOGIN.txt with: ssh roof@lightceiling.local
A console is available on tty2 (Ctrl+Alt+F2). Change the initial password using: passwd

Useful commands:
- sudo systemctl restart lightceiling-panel
- sudo systemctl stop lightceiling-panel
- journalctl -u lightceiling-panel -b
- cat /run/lightceiling/panel.log
- sudo poweroff

Startup options are in /home/roof/.config/lightceiling/panel.env.
Presets persist in /home/roof/LightCeiling/Control/presets/.
The watchdog checks every 30 seconds. Logs use RAM; root and presets remain writable.

Validation: ARM64 application checks and offscreen rendering under emulation, Linux framebuffer plugin installed, startup units validated, and final ext4 filesystem check. Physical board boot, HDMI, MIDI, and USB serial still need verification on the Le Potato.

Sources: [Armbian Le Potato](https://armbian.com/boards/lepotato), [Armbian first boot](https://docs.armbian.com/user-guide/autoconfig/), [QEMU](https://www.qemu.org/download/).
"""
    (OUTPUT / "FLASHING.md").write_text(instructions)
    log(f"FINISHED: {COMPRESSED}")
    log(f"Compressed size: {COMPRESSED.stat().st_size / 1024**2:.1f} MB")
    log(f"SHA-256: {image_hash}")

if __name__ == "__main__":
    main()
