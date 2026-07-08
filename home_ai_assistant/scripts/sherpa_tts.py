from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL_DIR = PROJECT_ROOT / "models" / "tts" / "sherpa-onnx-vits-zh-ll"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Offline Chinese TTS with sherpa-onnx")
    parser.add_argument("--text", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--model-dir", default=os.getenv("SHERPA_TTS_MODEL_DIR", str(DEFAULT_MODEL_DIR)))
    parser.add_argument("--sid", type=int, default=int(os.getenv("SHERPA_TTS_SID", "2")))
    parser.add_argument("--speed", type=float, default=float(os.getenv("SHERPA_TTS_SPEED", "1.0")))
    parser.add_argument("--num-threads", type=int, default=int(os.getenv("SHERPA_TTS_THREADS", "4")))
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    model_dir = Path(args.model_dir)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)

    try:
        import sherpa_onnx
        import soundfile as sf
    except ImportError as exc:
        raise RuntimeError(
            "Missing local TTS dependency. Run: ./scripts/setup_sherpa_tts.sh"
        ) from exc

    model = model_dir / "model.onnx"
    lexicon = model_dir / "lexicon.txt"
    tokens = model_dir / "tokens.txt"
    rule_fsts = [
        model_dir / "phone.fst",
        model_dir / "date.fst",
        model_dir / "number.fst",
    ]

    missing = [p for p in [model, lexicon, tokens, *rule_fsts] if not p.exists()]
    if missing:
        raise FileNotFoundError(
            "Missing sherpa TTS model files: " + ", ".join(str(p) for p in missing)
        )

    config = sherpa_onnx.OfflineTtsConfig(
        model=sherpa_onnx.OfflineTtsModelConfig(
            vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                model=str(model),
                lexicon=str(lexicon),
                tokens=str(tokens),
            ),
            provider="cpu",
            debug=False,
            num_threads=args.num_threads,
        ),
        rule_fsts=",".join(str(p) for p in rule_fsts),
        max_num_sentences=1,
    )

    if not config.validate():
        raise ValueError("Invalid sherpa-onnx TTS config")

    tts = sherpa_onnx.OfflineTts(config)
    gen_config = sherpa_onnx.GenerationConfig()
    gen_config.sid = args.sid
    gen_config.speed = args.speed
    gen_config.silence_scale = 0.2

    start = time.time()
    audio = tts.generate(args.text, gen_config)
    elapsed = time.time() - start

    if len(audio.samples) == 0:
        raise RuntimeError("sherpa-onnx generated empty audio")

    sf.write(str(output), audio.samples, samplerate=audio.sample_rate, subtype="PCM_16")
    duration = len(audio.samples) / audio.sample_rate
    rtf = elapsed / duration if duration else 0
    print(f"Sherpa TTS saved: {output}")
    print(f"Audio duration: {duration:.2f}s, elapsed: {elapsed:.2f}s, RTF: {rtf:.2f}")


if __name__ == "__main__":
    main()
