#!/usr/bin/env python3
"""Run inside the Kokoro virtualenv to audition Douglas's voices on CPU."""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import socket
import threading
import time
import wave


LINES = (
    "Batteries, cables, lamps. A thrilling use of the equipment.",
    "Frank, the test run finished. The phone checks passed, and I have put the results in order.",
    "I would go with the quieter option. It leaves room for the important parts, which are usually the ones nobody mentions.",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="directory for WAV samples and timings.json")
    parser.add_argument("--reference", default="bm_lewis")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    os.environ["ONNX_PROVIDER"] = "CPUExecutionProvider"
    os.environ["DOUGLAS_VOICE_PRESET_FILE"] = str(args.output / ".audition-no-live-settings")
    spec = importlib.util.spec_from_file_location(
        "douglas_tts", Path(__file__).resolve().parents[1] / "douglas" / "douglas-tts.py")
    tts = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tts)
    began = time.perf_counter()
    engine = tts.Kokoro(tts.MODEL, tts.VOICES)
    providers = engine.model.sess.get_providers()
    if providers != ["CPUExecutionProvider"]:
        raise RuntimeError(f"Expected CPU-only inference, got {providers}")
    load_ms = round((time.perf_counter() - began) * 1000, 1)
    if tts.PRESET not in engine.names or args.reference not in engine.names:
        raise RuntimeError("The requested preset or reference voice is unavailable")
    rows = []
    with tts.Server(("127.0.0.1", 0), engine, default=args.reference) as server:
        def measured_say(*args):
            started = time.perf_counter()
            pcm = original(*args)
            synth_ms.append(round((time.perf_counter() - started) * 1000, 1))
            return pcm

        original = engine.say
        synth_ms = []
        engine.say = measured_say
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for i, line in enumerate(LINES, 1):
                for voice in (args.reference, tts.PRESET):
                    began = time.perf_counter()
                    with socket.create_connection(server.server_address, timeout=30) as sock, sock.makefile("rwb") as stream:
                        tts.write_event(stream, "synthesize", {"text": line, "voice": {"name": voice}})
                        audio = bytearray()
                        first = None
                        while (event := tts.read_event(stream)) is not None:
                            kind, data, payload = event
                            if kind == "audio-start":
                                rate = data["rate"]
                            elif kind == "audio-chunk" and payload:
                                if first is None:
                                    first = time.perf_counter()
                                audio.extend(payload)
                            elif kind == "audio-stop":
                                break
                            elif kind == "error":
                                raise RuntimeError(data)
                    if first is None or kind != "audio-stop":
                        raise RuntimeError(f"Incomplete audio for {voice}")
                    total = time.perf_counter() - began
                    name = f"{i}-{voice}.wav"
                    with wave.open(str(args.output / name), "wb") as wav:
                        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                        wav.writeframes(audio)
                    rows.append({"file": name, "text": line, "synthesis_ms": synth_ms[-1],
                                 "first_audio_ms": round((first - began) * 1000, 1),
                                 "total_ms": round(total * 1000, 1), "audio_seconds": len(audio) / (2 * rate)})
        finally:
            server.shutdown()
            thread.join()
    report = {"execution_providers": providers, "model_load_ms": load_ms, "samples": rows}
    (args.output / "timings.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
