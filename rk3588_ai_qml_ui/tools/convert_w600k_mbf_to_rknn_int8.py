#!/usr/bin/env python3
"""Convert ArcFace MobileFace ONNX to INT8 RKNN for RK3588.

This script is for the PC/Linux conversion environment with rknn-toolkit2.
Do not run it on the RK3588 board unless that board also has rknn-toolkit2.

The Qt vision pipeline sends ArcFace input as FLOAT32 NCHW:
    RGB, shape 1x3x112x112, value range [-1, 1].

For INT8 calibration, this script can generate `.npy` calibration tensors from
a folder of face images. Use real face samples if possible; calibration quality
directly affects recognition accuracy.

Example:
    python3 tools/convert_w600k_mbf_to_rknn_int8.py \
        --onnx ~/weights/w600k_mbf.onnx \
        --output ~/weights/w600k_mbf_int8.rknn \
        --calib-dir ~/home_ai_assistant/data/faces

If you already have an RKNN dataset text file, pass it directly:
    python3 tools/convert_w600k_mbf_to_rknn_int8.py \
        --onnx ~/weights/w600k_mbf.onnx \
        --output ~/weights/w600k_mbf_int8.rknn \
        --dataset /path/to/dataset.txt
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

try:
    from rknn.api import RKNN
except ModuleNotFoundError as exc:
    raise SystemExit(
        "Cannot import rknn.api. INT8 conversion requires rknn-toolkit2 on your "
        "PC/Linux conversion environment. The RK3588 board usually only has "
        "librknnrt runtime and cannot convert ONNX to RKNN."
    ) from exc


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def image_paths(root: Path) -> list[Path]:
    if not root.exists():
        raise FileNotFoundError(f"Calibration image directory not found: {root}")
    paths = [
        path
        for path in root.rglob("*")
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    ]
    return sorted(paths)


def generate_arcface_npy_dataset(calib_dir: Path, work_dir: Path, max_samples: int) -> Path:
    try:
        import cv2
        import numpy as np
    except ModuleNotFoundError as exc:
        raise SystemExit(
            "Generating calibration .npy tensors requires opencv-python and numpy. "
            "Install them in your rknn-toolkit2 environment, or pass --dataset to "
            "use an existing RKNN dataset text file."
        ) from exc

    paths = image_paths(calib_dir)
    if max_samples > 0:
        paths = paths[:max_samples]
    if not paths:
        raise RuntimeError(f"No calibration images found in: {calib_dir}")

    if work_dir.exists():
        shutil.rmtree(work_dir)
    npy_dir = work_dir / "npy"
    npy_dir.mkdir(parents=True, exist_ok=True)

    dataset_path = work_dir / "dataset.txt"
    written: list[Path] = []
    for index, image_path in enumerate(paths):
        image = cv2.imread(str(image_path))
        if image is None:
            print(f"[dataset] skip unreadable image: {image_path}")
            continue

        resized = cv2.resize(image, (112, 112), interpolation=cv2.INTER_LINEAR)
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype("float32")
        normalized = (rgb - 127.5) / 127.5
        nchw = normalized.transpose(2, 0, 1)[None, :, :, :]

        npy_path = npy_dir / f"arcface_calib_{index:05d}.npy"
        np.save(str(npy_path), nchw)
        written.append(npy_path)

    if not written:
        raise RuntimeError(f"No valid calibration images could be read from: {calib_dir}")

    dataset_path.write_text(
        "\n".join(str(path.resolve()) for path in written) + "\n",
        encoding="utf-8",
    )
    print(f"[dataset] generated {len(written)} NCHW npy samples")
    print(f"[dataset] dataset file: {dataset_path}")
    return dataset_path


def rknn_config(rknn: RKNN, target: str, quantized_dtype: str) -> None:
    kwargs = {"target_platform": target}
    if quantized_dtype:
        kwargs["quantized_dtype"] = quantized_dtype

    print(f"[convert] config: {kwargs}")
    try:
        ret = rknn.config(**kwargs)
    except TypeError:
        # Some older rknn-toolkit2 versions do not accept quantized_dtype.
        print("[convert] current rknn-toolkit2 does not accept quantized_dtype; fallback to target_platform only")
        ret = rknn.config(target_platform=target)

    if ret != 0:
        raise RuntimeError(f"rknn.config failed: {ret}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--onnx", required=True, help="Path to w600k_mbf.onnx")
    parser.add_argument("--output", required=True, help="Output path for INT8 w600k_mbf RKNN")
    parser.add_argument("--target", default="rk3588", help="RKNN target platform")
    parser.add_argument("--dataset", default="", help="Existing RKNN calibration dataset.txt")
    parser.add_argument("--calib-dir", default="", help="Folder containing face images for calibration")
    parser.add_argument("--work-dir", default="", help="Temporary folder for generated calibration npy files")
    parser.add_argument("--max-samples", type=int, default=200, help="Max calibration images to use; <=0 means all")
    parser.add_argument("--quantized-dtype", default="asymmetric_quantized-8", help="RKNN quantized dtype")
    args = parser.parse_args()

    onnx_path = Path(args.onnx).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if not onnx_path.exists():
        raise FileNotFoundError(f"ONNX model not found: {onnx_path}")

    if args.dataset:
        dataset_path = Path(args.dataset).expanduser().resolve()
        if not dataset_path.exists():
            raise FileNotFoundError(f"Calibration dataset file not found: {dataset_path}")
    else:
        if not args.calib_dir:
            raise SystemExit(
                "INT8 conversion needs calibration data. Pass --calib-dir with real face images "
                "or pass --dataset with an existing RKNN dataset text file."
            )
        calib_dir = Path(args.calib_dir).expanduser().resolve()
        work_dir = Path(args.work_dir).expanduser().resolve() if args.work_dir else output_path.parent / "w600k_mbf_int8_calib"
        dataset_path = generate_arcface_npy_dataset(calib_dir, work_dir, args.max_samples)

    rknn = RKNN(verbose=True)
    try:
        rknn_config(rknn, args.target, args.quantized_dtype)

        print(f"[convert] load onnx: {onnx_path}")
        ret = rknn.load_onnx(model=str(onnx_path))
        if ret != 0:
            raise RuntimeError(f"rknn.load_onnx failed: {ret}")

        print(f"[convert] build INT8 rknn, dataset={dataset_path}")
        ret = rknn.build(do_quantization=True, dataset=str(dataset_path))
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
