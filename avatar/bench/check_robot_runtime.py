"""Check a staged robot release using the target machine's Python and codecs."""
import importlib.util
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import threading
import wave

import cv2
import numpy as np

from service_bench import turn


def main():
    avatar_dir = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="douglas-robot-check-") as cache:
        os.environ.update(AVATAR_RENDERER="robot", AVATAR_CACHE=cache, AVATAR_SIZE="512",
                          AVATAR_TOKEN="", AVATAR_BIND="127.0.0.1", PYTHONIOENCODING="utf-8")
        # Check the canonical art, jaw aperture, fidgets and the interruption
        # protocol using the same interpreter as the staged renderer.
        test_env = dict(os.environ, TMPDIR=cache, TEMP=cache, TMP=cache)
        for name in ("test_robot.py", "test_douglas_avatar.py"):
            subprocess.run([sys.executable, "-B", str(avatar_dir / name)], env=test_env, check=True)

        spec = importlib.util.spec_from_file_location("douglas_avatar", avatar_dir / "douglas-avatar.py")
        avatar = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(avatar)
        # Finish the real service's startup and loop encoding in the private
        # cache before measuring speech. No installed listener is involved.
        avatar.STAGE._load()
        health = avatar.STAGE.health()
        if not (health["ok"] and health["renderer"] == "robot" and health["backend"] == "cpu"
                and set(health["loops"]) == set(avatar.STATES)):
            raise RuntimeError(f"Robot startup or loop encoding failed: {health}")
        for path in Path(cache).glob("loop-*.mp4"):
            video = cv2.VideoCapture(str(path))
            try:
                ok, frame = video.read()
                if not ok or frame.shape[:2] != (500, 512):
                    raise RuntimeError(f"Cannot decode the 512 px clip {path.name}")
            finally:
                video.release()

        audio = io.BytesIO()
        with wave.open(audio, "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            tone = np.sin(np.arange(16000) * (2 * np.pi * 200 / 16000))
            wav.writeframes((tone * 8500).astype("<i2").tobytes())
        with avatar.ThreadingHTTPServer(("127.0.0.1", 0), avatar.Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}"
                sample = turn(url, "", audio.getvalue(), "release-check")
            finally:
                server.shutdown()
                thread.join()
        if sample.get("frames") != 25:
            raise RuntimeError(f"Expected 25 robot frames for one second of audio: {sample}")
        print(json.dumps({"platform": platform.platform(), "renderer": health["renderer"],
                          "backend": health["backend"], "look": health["look"],
                          "clips": health["loops"], "loopback_speech": sample}, indent=2))


if __name__ == "__main__":
    main()
