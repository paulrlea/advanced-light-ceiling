"""Record what this PC is playing (WASAPI loopback of the default output) to a FLAC file.

    python sim/record_loopback.py --minutes 18 --out calibration/audio/set_hard_dance.flac

For the calibration set (calibration/README.md): the audio stays local (calibration/audio/ is not
committed); `calibrate.py chunk` turns the recording into segments. Everything the PC plays is
captured, notification sounds included. Prints the level every 30 s so a silent capture shows early.
"""

import argparse
import pathlib
import queue
import sys
import time

import numpy as np


def find_loopback(pa, pyaudio):
    wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
    speakers = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
    if speakers.get("isLoopbackDevice"):
        return speakers
    for device in pa.get_loopback_device_info_generator():
        if speakers["name"] in device["name"]:
            return device
    raise RuntimeError(f"no loopback capture device for '{speakers['name']}'")


def find_pipewire_monitor():
    """Return (pw-record path, monitor id, monitor name, rate) for the default sink."""
    import shutil
    import subprocess

    pw_record = shutil.which("pw-record")
    pactl = shutil.which("pactl")
    if not pw_record:
        raise RuntimeError(
            "PipeWire recording requires 'pw-record'. On Fedora install pipewire-utils."
        )
    if not pactl:
        raise RuntimeError(
            "Could not find 'pactl'. On Fedora install pulseaudio-utils."
        )

    sink = subprocess.check_output(
        [pactl, "get-default-sink"], text=True, stderr=subprocess.STDOUT
    ).strip()
    sources = subprocess.check_output(
        [pactl, "list", "short", "sources"], text=True, stderr=subprocess.STDOUT
    )

    monitor_name = sink + ".monitor"
    monitor_id = None
    for line in sources.splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[1] == monitor_name:
            monitor_id = fields[0]
            break

    if monitor_id is None:
        for line in sources.splitlines():
            fields = line.split()
            if len(fields) >= 2 and fields[1].endswith(".monitor") and sink in fields[1]:
                monitor_id = fields[0]
                monitor_name = fields[1]
                break

    if monitor_id is None:
        raise RuntimeError(
            f"Could not find a PipeWire monitor for default sink '{sink}'. "
            "Run 'pactl list short sources' to inspect available monitor sources."
        )

    return pw_record, monitor_id, monitor_name, 48000

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--minutes", type=float, default=15.0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    import soundfile as sf

    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    if sys.platform.startswith("linux"):
        import subprocess

        pw_record, monitor_id, device_name, rate = find_pipewire_monitor()
        channels = 2
        print(
            f"recording '{device_name}' at {rate} Hz for {args.minutes:g} min -> {out}",
            flush=True,
        )
        process = subprocess.Popen(
            [
                pw_record, "--target", str(monitor_id),
                "--rate", str(rate), "--channels", "2", "--format", "f32", "-"
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
        )

        written = 0
        started = time.perf_counter()
        window = []
        last_report = started
        bytes_per_frame = channels * 4
        read_bytes = 4096 * bytes_per_frame

        try:
            with sf.SoundFile(str(out), "w", samplerate=rate, channels=2, subtype="PCM_16") as f:
                while time.perf_counter() - started < args.minutes * 60:
                    data = process.stdout.read(read_bytes)
                    if not data:
                        if process.poll() is not None:
                            err = process.stderr.read().decode(errors="replace").strip()
                            raise RuntimeError(
                                f"pw-record exited unexpectedly ({process.returncode}): {err}"
                            )
                        continue
                    usable = len(data) - (len(data) % bytes_per_frame)
                    if usable == 0:
                        continue
                    block = np.frombuffer(data[:usable], dtype="<f4").reshape(-1, 2)
                    f.write(block)
                    written += len(block)
                    window.append(float(np.sqrt(np.mean(block ** 2))) if len(block) else 0.0)

                    if time.perf_counter() - last_report >= 30:
                        rms = np.mean(window) if window else 0.0
                        level = 20 * np.log10(rms) if rms > 0 else -120
                        print(
                            f"{(time.perf_counter() - started) / 60:5.1f} min  "
                            f"{written / rate / 60:5.1f} min audio  level {level:6.1f} dBFS"
                            f"{'  (silent?)' if level < -60 else ''}",
                            flush=True,
                        )
                        window, last_report = [], time.perf_counter()
        finally:
            process.terminate()
            try:
                process.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                process.kill()

        print(f"done: {written / rate / 60:.1f} min of audio in {out}", flush=True)
        return 0

    # Windows: retain the original WASAPI loopback path.
    import pyaudio as pyaudio

    pa = pyaudio.PyAudio()
    device = find_loopback(pa, pyaudio)
    rate = int(device["defaultSampleRate"])
    channels = int(device["maxInputChannels"])
    chunks = queue.Queue()

    def callback(in_data, frame_count, time_info, status):
        chunks.put(np.frombuffer(in_data, np.float32).reshape(-1, channels)[:, :2].copy())
        return None, pyaudio.paContinue

    print(f"recording '{device['name']}' at {rate} Hz for {args.minutes:g} min -> {out}", flush=True)
    stream = pa.open(format=pyaudio.paFloat32, channels=channels, rate=rate, input=True,
                     input_device_index=device["index"], frames_per_buffer=1024, stream_callback=callback)
    started = time.perf_counter()
    written = 0
    window = []
    last_report = started
    try:
        with sf.SoundFile(str(out), "w", samplerate=rate, channels=2, subtype="PCM_16") as f:
            while time.perf_counter() - started < args.minutes * 60:
                try:
                    block = chunks.get(timeout=0.5)
                except queue.Empty:
                    continue
                if block.shape[1] == 1:
                    block = np.hstack([block, block])
                f.write(block)
                written += len(block)
                window.append(float(np.sqrt(np.mean(block ** 2))) if len(block) else 0.0)
                if time.perf_counter() - last_report >= 30:
                    rms = np.mean(window) if window else 0.0
                    level = 20 * np.log10(rms) if rms > 0 else -120
                    print(f"{(time.perf_counter() - started) / 60:5.1f} min  {written / rate / 60:5.1f} min audio  "
                          f"level {level:6.1f} dBFS{'  (silent?)' if level < -60 else ''}", flush=True)
                    window, last_report = [], time.perf_counter()
            while not chunks.empty():
                f.write(chunks.get())
    finally:
        stream.stop_stream()
        stream.close()
        pa.terminate()
    print(f"done: {written / rate / 60:.1f} min of audio in {out}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
