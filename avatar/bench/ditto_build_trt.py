#!/usr/bin/env python3
"""ditto_build_trt - Ditto's ONNX models as TensorRT engines for this GPU.

Upstream ships engines built with TensorRT 8.6 for Ampere-and-later cards and
a Linux-only plugin (libgrid_sample_3d_plugin.so) for the warp network. An
RTX 50-series card needs a newer TensorRT, which has neither problem: it
parses the plain-GridSample export (warp_network_ori.onnx) by itself.

TensorRT 11 has no FP16 builder flag: a network is as precise as its ONNX
says. --fp16 converts the named models' ONNX to half precision first (inputs
and outputs stay float32) and falls back to float32 if that build fails.

Writes the engines to --out and a config beside Ditto's own that names them:
    checkpoints/ditto_cfg/v0.4_hubert_cfg_trt_online_local.pkl

  python ditto_build_trt.py --ditto C:/DougAvatar/ditto-talkinghead [--fp16 warp_network decoder]
"""
import argparse
import os
import pickle
import sys
import time
import warnings

# model -> the ONNX it is built from, and (for dynamic inputs) min/opt/max shapes
MODELS = {
    "appearance_extractor": ("appearance_extractor.onnx", None),
    "blaze_face": ("blaze_face.onnx", None),
    "decoder": ("decoder.onnx", None),
    "face_mesh": ("face_mesh.onnx", {"input": [(1, 256, 256, 3)] * 3}),
    "hubert": ("hubert.onnx", {"input_values": [(1, 3240), (1, 6480), (1, 12960)]}),
    "insightface_det": ("insightface_det.onnx", None),
    "landmark106": ("landmark106.onnx", {"data": [(1, 3, 192, 192)] * 3}),
    "landmark203": ("landmark203.onnx", None),
    "lmdm_v0.4_hubert": ("lmdm_v0.4_hubert.onnx", None),
    "motion_extractor": ("motion_extractor.onnx", None),
    "stitch_network": ("stitch_network.onnx", None),
    "warp_network": ("warp_network_ori.onnx", None),
}


OPT_LEVEL = 3

# Converting a model to half precision says, once for each of its tiny
# weights, that 1e-9 is truncated to 1e-07: hundreds of lines of the same
# sentence, which hide the build's own. The truncation is what half
# precision is; the line says nothing more.
warnings.filterwarnings("ignore", message=r"the float32 number .* will be truncated", category=UserWarning)


def build(trt, logger, onnx_path: str, shapes, out: str) -> float:
    builder = trt.Builder(logger)
    network = builder.create_network(0)
    parser = trt.OnnxParser(network, logger)
    if not parser.parse_from_file(onnx_path):
        raise RuntimeError("; ".join(str(parser.get_error(i)) for i in range(parser.num_errors))[:500])
    config = builder.create_builder_config()
    config.builder_optimization_level = OPT_LEVEL
    if shapes:
        profile = builder.create_optimization_profile()
        for name, (lo, opt, hi) in shapes.items():
            profile.set_shape(name, lo, opt, hi)
        config.add_optimization_profile(profile)
    t0 = time.time()
    plan = builder.build_serialized_network(network, config)
    if plan is None:
        raise RuntimeError("the builder returned nothing")
    with open(out + ".part", "wb") as f:
        f.write(plan)
    os.replace(out + ".part", out)
    return time.time() - t0


def half(onnx_path: str, out: str) -> str:
    import onnx
    from onnxconverter_common import float16
    model = onnx.load(onnx_path)
    # GridSample stays float32, as upstream keeps it: half precision there
    # shows as shimmer in the warped features.
    block = list(float16.DEFAULT_OP_BLOCK_LIST) + ["GridSample"]
    model = float16.convert_float_to_float16(model, keep_io_types=True, op_block_list=block)
    onnx.save(model, out)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ditto", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--fp16", nargs="*", default=[])
    ap.add_argument("--only", nargs="*", default=[])
    ap.add_argument("--opt-level", type=int, default=3, help="TensorRT builder optimization level, 0-5")
    ap.add_argument("--rebuild", action="store_true", help="build even where an engine is already there")
    a = ap.parse_args()

    global OPT_LEVEL
    OPT_LEVEL = a.opt_level
    import tensorrt as trt
    ck = os.path.join(os.path.abspath(a.ditto), "checkpoints")
    onnx_dir = os.path.join(ck, "ditto_onnx")
    out_dir = a.out or os.path.join(ck, "ditto_trt_custom")
    os.makedirs(out_dir, exist_ok=True)
    logger = trt.Logger(trt.Logger.ERROR)
    print(f"tensorrt {trt.__version__} -> {out_dir}", flush=True)

    built = {}
    for name, (onnx_file, shapes) in MODELS.items():
        if a.only and name not in a.only:
            continue
        src = os.path.join(onnx_dir, onnx_file)
        tries = []
        if name in a.fp16:
            tries.append(("fp16", lambda s=src, n=name: half(s, os.path.join(out_dir, n + ".fp16.onnx"))))
        tries.append(("fp32", lambda s=src: s))
        for prec, source in tries:
            out = os.path.join(out_dir, f"{name}_{prec}.engine")
            if os.path.isfile(out) and not a.rebuild:
                print(f"{name}: {prec} already built", flush=True)
                built[name] = os.path.basename(out)
                break
            try:
                secs = build(trt, logger, source(), shapes, out)
                print(f"{name}: {prec} built in {secs:.0f} s, {os.path.getsize(out) / 2**20:.0f} MiB", flush=True)
                built[name] = os.path.basename(out)
                break
            except Exception as e:                 # noqa: BLE001 - try the next precision
                print(f"{name}: {prec} failed: {str(e)[:300]}", flush=True)
        else:
            print(f"{name}: NOT BUILT", flush=True)

    missing = [n for n in MODELS if not any(
        os.path.isfile(os.path.join(out_dir, f"{n}_{p}.engine")) for p in ("fp16", "fp32"))]
    if missing:                                  # a config naming engines that are not there helps nobody
        print("missing engines, config not written:", ", ".join(missing), flush=True)
        sys.exit(1)

    # Ditto's online config, with the engines that are actually here.
    src_cfg = os.path.join(ck, "ditto_cfg", "v0.4_hubert_cfg_trt_online.pkl")
    with open(src_cfg, "rb") as f:
        cfg = pickle.load(f)
    # What this run built or chose; for a model it was not asked about, the
    # float32 engine if there is one, else whatever precision is there.
    have = {}
    for n in MODELS:
        for prec in ("fp16", "fp32"):
            if os.path.isfile(os.path.join(out_dir, f"{n}_{prec}.engine")):
                have[n] = f"{n}_{prec}.engine"
    have.update(built)

    def point(section: dict) -> None:
        old = section.get("model_path", "")
        for n, f in have.items():
            if old.startswith(n + "_fp"):
                section["model_path"] = f
    for section in cfg["base_cfg"].values():
        if isinstance(section, dict):
            point(section)
            for k in ("blaze_face_model_path", "face_mesh_model_path"):
                v = section.get(k, "")
                for n, f in have.items():
                    if v and v.startswith(n + "_fp"):
                        section[k] = f
    point(cfg["audio2motion_cfg"])
    dst = os.path.join(ck, "ditto_cfg", "v0.4_hubert_cfg_trt_online_local.pkl")
    with open(dst, "wb") as f:
        pickle.dump(cfg, f)
    print("config:", dst, flush=True)


if __name__ == "__main__":
    main()
