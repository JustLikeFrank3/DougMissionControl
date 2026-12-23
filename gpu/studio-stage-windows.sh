#!/usr/bin/env bash
# gpu/studio-stage-windows.sh - make the folder that gpu/setup-windows.ps1
# -Studio takes, under Linux, from what gpu/studio-setup.sh was given here.
#
#     ./gpu/studio-stage-windows.sh FROM TO
#
#   FROM  the folder studio-setup.sh takes: venv/ (the Python the outliner
#         runs with here: Windows is given the same versions of what it
#         names) and weights/sam2.1_hiera_large.pt
#   TO    the folder to make: wheels/ (the packages, a requirements.txt that
#         lists each file's SHA-256, python.txt), sam2/ (SAM 2 itself, which
#         is Python files and settings), weights/ (SAM 2.1's and Mask R-CNN's)
#
#   STUDIO_DETECTOR        Mask R-CNN's weights, as for studio-setup.sh
#   STUDIO_WINDOWS_PYTHON  the Python Windows has (default 3.13)
#   STUDIO_WHEELS          a folder of packages fetched before, used as it is
#
# What it fetches, unless STUDIO_WHEELS is given: the outliner's packages as
# built for Windows, from pypi.org and download.pytorch.org (torch for the
# processor, no CUDA): about 165 MB. Nothing is sent anywhere.
#
# The model that fills is not put here: it is one of the picture models, and
# goes with them into the diffusion_models folder -ImageModels names.
set -euo pipefail

from="${1:?usage: studio-stage-windows.sh FROM TO}"
to="${2:?usage: studio-stage-windows.sh FROM TO}"
py="$from/venv/bin/python"
sam="$from/weights/sam2.1_hiera_large.pt"
detector="${STUDIO_DETECTOR:-$HOME/.cache/torch/hub/checkpoints/maskrcnn_resnet50_fpn_v2_coco-73cbd019.pth}"
win="${STUDIO_WINDOWS_PYTHON:-3.13}"
abi="cp${win/./}"
for f in "$py" "$sam" "$detector"; do
    [ -e "$f" ] || { echo "there is no $f"; exit 1; }
done
mkdir -p "$to/wheels" "$to/weights"

# The versions that ran here, for the packages asked for by name.
pins="$("$py" -I - <<'PY'
import importlib.metadata as m
for name in ("torch", "torchvision", "numpy", "pillow", "hydra-core", "omegaconf", "iopath", "tqdm", "PyYAML",
             "portalocker", "antlr4-python3-runtime"):
    print(f"{name}=={m.version(name)}")
PY
)"
pin() { printf '%s\n' "$pins" | grep -i "^$1=="; }

if [ -n "${STUDIO_WHEELS:-}" ]; then
    for w in "$STUDIO_WHEELS"/*.whl; do
        [ -e "$to/wheels/$(basename "$w")" ] || cp "$w" "$to/wheels/"
    done
else
    fetch=("$py" -m pip download -q -d "$to/wheels" --platform win_amd64 --python-version "$win"
           --implementation cp --abi "$abi" --only-binary=:all:)
    # torch and torchvision as built for the processor, and what they need.
    "${fetch[@]}" --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple \
        "$(pin torch)" "$(pin torchvision)" "$(pin numpy)" "$(pin pillow)"
    # What SAM 2 needs, named one by one: what a package needs only under
    # Windows (pywin32, colorama) is not worked out from here.
    "${fetch[@]}" --no-deps "$(pin hydra-core)" "$(pin omegaconf)" "$(pin tqdm)" "$(pin PyYAML)" "$(pin portalocker)" \
        pywin32 packaging colorama
    # These two come as source only: plain Python, built into a wheel here.
    "$py" -m pip wheel -q --no-deps -w "$to/wheels" "$(pin iopath)" "$(pin antlr4-python3-runtime)"
fi

# Every file, by name, version and SHA-256: Windows installs these and no others.
"$py" -I - "$to/wheels" "$win" <<'PY'
import hashlib, pathlib, sys
folder, win = pathlib.Path(sys.argv[1]), sys.argv[2]
lines = []
for w in sorted(folder.glob("*.whl")):
    name, version = w.name.split("-")[:2]
    lines.append(f"{name.replace('_', '-')}=={version} --hash=sha256:{hashlib.sha256(w.read_bytes()).hexdigest()}")
(folder / "requirements.txt").write_text("\n".join(lines) + "\n", encoding="ascii")
(folder / "python.txt").write_text(win + "\n", encoding="ascii")
print(f"wheels: {len(lines)} packages for Python {win} on Windows, each listed with its SHA-256")
PY

# SAM 2 itself: Python files and settings, no compiled part.
pkg="$("$py" -I -c 'import os, sam2; print(os.path.dirname(sam2.__file__))')"
if find "$pkg" -name '*.so' | grep -q .; then
    echo "SAM 2 has a compiled part here, which Windows cannot use: not staged"; exit 1
fi
rm -rf "$to/sam2"
mkdir "$to/sam2"
(cd "$pkg" && tar -c --exclude=__pycache__ .) | tar -x -C "$to/sam2"
[ -f "$to/sam2/build_sam.py" ] || { echo "SAM 2 was not copied"; exit 1; }

for w in "$sam" "$detector"; do
    [ -f "$to/weights/$(basename "$w")" ] && cmp -s "$w" "$to/weights/$(basename "$w")" || cp "$w" "$to/weights/"
done

echo "staged in $to: $(du -sh "$to" | cut -f1)"
echo "Under Windows, in an elevated PowerShell:  .\\gpu\\setup-windows.ps1 -ImageModels <models> -Studio <this folder>"
echo "(the model that fills, flux1-fill-dev-Q8_0.gguf, goes in <models>\\diffusion_models with the others)"
