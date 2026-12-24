#!/usr/bin/env bash
set -euo pipefail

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
# huggingface-hub 1.x renamed huggingface-cli to hf. The Python API works across versions.
.venv/bin/python - <<'PY'
from huggingface_hub import snapshot_download

for repo, revision, target in (
    ("NeoQuasar/Kronos-small", "901c26c1332695a2a8f243eb2f37243a37bea320", "weights/Kronos-small"),
    ("NeoQuasar/Kronos-Tokenizer-base", "0e0117387f39004a9016484a186a908917e22426", "weights/Kronos-Tokenizer-base"),
):
    snapshot_download(
        repo,
        revision=revision,
        allow_patterns=["config.json", "model.safetensors"],
        local_dir=target,
    )
PY

if [[ -f data/raw/csi300.parquet ]]; then
    echo "Found data/raw/csi300.parquet."
else
    echo "data/raw/csi300.parquet is missing. Export market data or run the sample data script."
    echo "  uv run python scripts/make_sample_data.py"
    echo "The sample is written to data/raw/csi300_sample.parquet. See docs/MACBOOK.md for the sample configuration."
fi
echo "Run the following once real market data is available."
echo "  uv run radar eval --config configs/kronos-small.yaml"
