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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--minutes", type=float, default=15.0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    import pyaudiowpatch as pyaudio
    import soundfile as sf

    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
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
    # Loopback only delivers data while something plays, so audio time can be shorter than wall time.
    print(f"done: {written / rate / 60:.1f} min of audio in {out}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
