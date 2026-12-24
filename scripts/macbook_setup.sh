#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

if ! command -v uv >/dev/null 2>&1; then
    echo "请先安装 uv，可运行 brew install uv。" >&2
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
    echo "需要 Python 3.11 或更新版本，可运行 brew install python@3.11。" >&2
    exit 1
fi

if [[ ! -d vendor/kronos ]]; then
    mkdir -p vendor
    git clone https://github.com/shiyu-coder/Kronos vendor/kronos
    git -C vendor/kronos checkout --detach 67b630e67f6a18c9e9be918d9b4337c960db1e9a
fi
if [[ ! -f vendor/kronos/model/__init__.py ]]; then
    echo "vendor/kronos 缺少 Kronos 的 model 源码，请检查现有目录并重新运行 setup。" >&2
    exit 1
fi

uv sync --extra model --python "$(command -v "$python")"

# 把 HF 缓存限制在项目内，避免写 ~/.cache/huggingface
export HF_HOME="${HF_HOME:-$PWD/.hf_home}"
# huggingface-hub 1.x 已把 huggingface-cli 改名 hf，用 Python API 最稳（跨版本不变）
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
    echo "已找到 data/raw/csi300.parquet。"
else
    echo "未找到 data/raw/csi300.parquet。请导出真实行情，或先运行样例数据脚本。"
    echo "  uv run python scripts/make_sample_data.py"
    echo "样例写入 data/raw/csi300_sample.parquet，请按 docs/MACBOOK.md 使用样例配置。"
fi
echo "真实数据就位后运行："
echo "  uv run radar eval --config configs/kronos-small.yaml"
