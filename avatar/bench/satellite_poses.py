"""Build the Whisplay pose strips from the same renderer used by Flight Deck."""
import importlib.util
from pathlib import Path
import threading
import zipfile

import cv2
import numpy as np

root = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("avatar", root / "avatar/douglas-avatar.py")
avatar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(avatar)
robot = avatar.Robot(str(root / "avatar/assets/douglas-canonical.jpeg"), 512)


def rgb565(frame):
    rgb = cv2.resize(frame, (240, 234), interpolation=cv2.INTER_AREA).astype(np.uint16)
    return ((rgb[:,:,0] >> 3) << 11 | (rgb[:,:,1] >> 2) << 5 | rgb[:,:,2] >> 3).astype(">u2")


def at(state, seconds):
    return next(robot.frames(np.zeros(640,np.float32), threading.Event(),
                             {0: {"robot_state": state, "phase": seconds}}))


with zipfile.ZipFile(root/"dougvoice/douglas-poses.zip","w",zipfile.ZIP_DEFLATED) as archive:
    def store(name, data):
        info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
        archive.writestr(info, data.tobytes(), compress_type=zipfile.ZIP_DEFLATED)

    for level in range(9):
        frame = robot.still.copy()
        robot.open_jaw(frame,level/8)
        store(f"jaw-{level}",rgb565(frame)[148:186])
    for i in range(36):
        store(f"thinking-{i}",rgb565(at("thinking",i/6)))
    for i in range(48):
        t = (18 if i < 24 else 25.7) + (i%24)/6
        store(f"idle-{i}",rgb565(at("idle",t)))

    for state in ("listening","error","completed","sleeping","approval"):
        for i in range(12):
            store(f"{state}-{i}",rgb565(at(state,i/6)))
    for i in range(4):
        store(f"blink-{i}",rgb565(at("idle",3+i/12)))

    for i in range(8):
        store(f"sway-{i}",rgb565(at("idle",3.65+i/6)))
