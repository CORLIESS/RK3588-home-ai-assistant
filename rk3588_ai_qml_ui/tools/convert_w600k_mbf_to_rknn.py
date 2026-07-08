#!/usr/bin/env python3
"""Convert ArcFace MobileFace ONNX to RKNN for RK3588.

Usage:
    python3 tools/convert_w600k_mbf_to_rknn.py \
        --onnx /path/to/w600k_mbf.onnx \
        --output /path/to/w600k_mbf.rknn

The Qt vision pipeline sends a normalized FLOAT32 NCHW tensor:
    RGB, shape 1x3x112x112, value range roughly [-1, 1].

So this conversion intentionally does not configure RKNN mean/std preprocessing.
"""

from __future__ import annotations

import argparse
from pathlib import Path

try:
    from rknn.api import RKNN
except ModuleNotFoundError as exc:
    raise SystemExit(
        "Cannot import rknn.api. ONNX -> RKNN conversion must run on a PC/Linux "
        "environment with rknn-toolkit2 installed, not on the RK3588 runtime board. "
        "Install rknn-toolkit2 in your dual-system Ubuntu and run this script there."
    ) from exc


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--onnx", required=True, help="Path to w600k_mbf.onnx")
    parser.add_argument("--output", required=True, help="Output path for w600k_mbf.rknn")
    parser.add_argument("--target", default="rk3588", help="RKNN target platform")
    args = parser.parse_args()

    onnx_path = Path(args.onnx).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if not onnx_path.exists():
        raise FileNotFoundError(f"ONNX model not found: {onnx_path}")

    rknn = RKNN(verbose=True)
    try:
        print(f"[convert] config target_platform={args.target}")
        ret = rknn.config(target_platform=args.target)
        if ret != 0:
            raise RuntimeError(f"rknn.config failed: {ret}")

        print(f"[convert] load onnx: {onnx_path}")
        ret = rknn.load_onnx(model=str(onnx_path))
        if ret != 0:
            raise RuntimeError(f"rknn.load_onnx failed: {ret}")

        print("[convert] build rknn, do_quantization=False")
        ret = rknn.build(do_quantization=False)
        if ret != 0:
            raise RuntimeError(f"rknn.build failed: {ret}")

        print(f"[convert] export rknn: {output_path}")
        ret = rknn.export_rknn(str(output_path))
        if ret != 0:
            raise RuntimeError(f"rknn.export_rknn failed: {ret}")

        print("[convert] done")
    finally:
        rknn.release()


if __name__ == "__main__":
    main()
