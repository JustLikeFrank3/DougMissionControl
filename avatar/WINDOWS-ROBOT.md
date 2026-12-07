# Windows robot avatar handoff

Use the existing 64-bit Douglas Python environment on the Windows workstation. Extract this release to a new directory under your Windows account. Run the following from the extracted directory containing the `avatar` folder.

```powershell
$python = 'C:\DougAvatar\env-ditto\Scripts\python.exe'
& $python -B .\avatar\bench\check_robot_runtime.py
```

The check uses NumPy, OpenCV, imageio and the local FFmpeg encoder. It verifies the canonical portrait and jaw movement, exercises playback interruption, encodes and decodes all seven expression clips, and sends one second of synthetic audio to the real CPU renderer on a temporary loopback port. The final JSON records the OS, renderer, clip names and first-frame timing. A nonzero exit indicates which check failed. If a component fails to load under Windows Application Control, retain the error for diagnosis and keep clients on their current configuration.

## Activating a validated release

1. Locate the existing Windows avatar directory containing `avatar.env` and `run-avatar.ps1`. While the voice pipeline is idle, close the previous renderer if it is running. Back up the existing `douglas-avatar.py`, `avatar.env` and any previous `assets\douglas-canonical.jpeg` together on the workstation.
2. Copy `avatar\douglas-avatar.py` and `avatar\assets\douglas-canonical.jpeg` into their corresponding locations under that installation. Set `AVATAR_RENDERER=robot` in its existing `avatar.env`. Preserve the site token, bind address, port, cache path and legacy portrait setting. Start the installed renderer with its normal launcher.
3. From an existing authorized client, confirm that the Windows service reports `robot`, `cpu` and seven clips. Test a spoken turn and interrupt playback. Then add `http://dougwindows:9112` alongside `http://linuxmachine:9112` in node1's and Douglas's existing `AVATAR_URL` settings and verify discovery from both clients.
4. For rollback, close the robot process, restore the backed-up Windows files and client URL settings, and return the launcher to its previous operating state.
