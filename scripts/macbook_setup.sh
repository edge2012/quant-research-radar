#!/usr/bin/env bash
set -euo pipefail

usage() {
    cat <<'USAGE'
Usage: bash scripts/macbook_setup.sh [--model small|base|all]

  --model small        Download Kronos-small weights only (smaller, ~100 MB)
  --model base         Download Kronos-base weights only (~400 MB)
  --model all          Download both (default)
  --model small,base   Comma-separated lists are accepted too

The tokenizer is always downloaded. All revisions are pinned.
USAGE
}

MODELS="all"
while [[ $# -gt 0 ]]; do
    case "$1" in
        --model) MODELS="${2:-}"; shift 2 ;;
        --model=*) MODELS="${1#*=}"; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done
if [[ -z "$MODELS" ]]; then
    echo "--model requires a value: small, base, or all." >&2
    exit 2
fi
IFS=',' read -r -a requested_models <<< "$MODELS"
for name in "${requested_models[@]}"; do
    case "$name" in
        small|base|all) ;;
        *) echo "Invalid --model value: $MODELS (use small, base, all, or a comma-separated list)." >&2; exit 2 ;;
    esac
done

cd "$(dirname "${BASH_SOURCE[0]}")/.."

if ! command -v uv >/dev/null 2>&1; then
    echo "Install uv first with brew install uv." >&2
    exit 1
fi
for python in python3.11 python3; do
    if command -v "$python" >/dev/null 2>&1 &&
        "$python" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
        break
    fi
    python=""
done
if [[ -z "$python" ]]; then
    echo "Python 3.11 or later is required. Install it with brew install python@3.11." >&2
    exit 1
fi

if [[ ! -d vendor/kronos ]]; then
    mkdir -p vendor
    git clone https://github.com/shiyu-coder/Kronos vendor/kronos
    git -C vendor/kronos checkout --detach 67b630e67f6a18c9e9be918d9b4337c960db1e9a
fi
if [[ ! -f vendor/kronos/model/__init__.py ]]; then
    echo "Kronos model source is missing from vendor/kronos. Check the existing directory and rerun setup." >&2
    exit 1
fi

uv sync --extra model --python "$(command -v "$python")"

# Default the Hugging Face cache to the project to avoid writing to ~/.cache/huggingface.
export HF_HOME="${HF_HOME:-$PWD/.hf_home}"
export KRONOS_MODELS="$MODELS"
# huggingface-hub 1.x renamed huggingface-cli to hf. The Python API works across versions.
.venv/bin/python - <<'PY'
import os
import sys

from huggingface_hub import snapshot_download

requested = os.environ.get("KRONOS_MODELS", "all").strip().lower()
wanted = {"small", "base"} if requested == "all" else {part.strip() for part in requested.split(",") if part.strip()}
unknown = wanted - {"small", "base"}
if not wanted or unknown:
    print(f"Invalid --model value {requested!r}. Use small, base, all, or a comma-separated list.", file=sys.stderr)
    raise SystemExit(2)

catalog = {
    "small": ("NeoQuasar/Kronos-small", "901c26c1332695a2a8f243eb2f37243a37bea320", "weights/Kronos-small"),
    "base": ("NeoQuasar/Kronos-base", "2b554741eca47781b64468546e77fef3e85130e6", "weights/Kronos-base"),
    "tokenizer": ("NeoQuasar/Kronos-Tokenizer-base", "0e0117387f39004a9016484a186a908917e22426", "weights/Kronos-Tokenizer-base"),
}
jobs = [catalog["tokenizer"]] + [catalog[name] for name in ("small", "base") if name in wanted]

failed = False
for repo, revision, target in jobs:
    try:
        snapshot_download(
            repo,
            revision=revision,
            allow_patterns=["config.json", "model.safetensors"],
            local_dir=target,
        )
        print(f"Ready: {target}")
    except Exception as exc:
        print(f"Download failed for {repo}: {exc}", file=sys.stderr)
        failed = True
if failed:
    sys.exit(1)
PY

if [[ -f data/raw/csi300.parquet ]]; then
    echo "Found data/raw/csi300.parquet."
else
    echo "data/raw/csi300.parquet is missing. Export market data or run the sample data script."
    echo "  uv run python scripts/make_sample_data.py"
    echo "The sample is written to data/raw/csi300_sample.parquet. See docs/MACBOOK.md for the sample configuration."
fi

echo "Next steps:"
echo "Portfolio evaluation - all symbols, rebalances on schedule (minutes to ~1 hour on MPS):"
echo "  uv run radar eval --config configs/kronos-csi300.yaml"
echo "Single-stock perception - one symbol, three paths (seconds after each weight load):"
case ",$MODELS," in
    *",small,"*|*",all,"*) echo "  uv run radar forecast --config configs/forecast-600519-small.yaml" ;;
esac
case ",$MODELS," in
    *",base,"*|*",all,"*) echo "  uv run radar forecast --config configs/forecast-600519-base.yaml" ;;
esac
