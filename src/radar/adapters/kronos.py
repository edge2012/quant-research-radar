"""使用本地 Kronos 源码和冻结权重预测日线收盘价。"""

import os
import sys
from pathlib import Path
from threading import Lock

import pandas as pd

from radar.data import OHLC

from .base import BaseAdapter
from .registry import register

MAX_CONTEXT = 512


@register("kronos")
class KronosAdapter(BaseAdapter):
    """将交易日历史转换成 Kronos 的输入并返回收盘价路径。"""

    # Torch 的采样种子由进程共享，避免 Kronos 请求之间交错设种和采样。
    _sampling_lock = Lock()

    def __init__(self, *, horizon: int = 6, seed: int = 42, lookback: int = 128, sample_count: int = 1):
        super().__init__(horizon=horizon, seed=seed)
        if not 1 <= horizon <= MAX_CONTEXT:
            raise ValueError(f"Kronos 的 horizon 必须在 1 到 {MAX_CONTEXT} 之间")
        self.lookback = lookback
        self.sample_count = sample_count

    def load(self, weights_dir: str, device: str) -> None:
        """从本地快照加载模型和分词器，仅在此处导入 Torch。"""
        project = Path(os.environ.get("RADAR_PROJECT_ROOT", Path(__file__).resolve().parents[3]))
        vendor = (project / "vendor/kronos").resolve()
        if not (vendor / "model/__init__.py").is_file():
            raise FileNotFoundError(f"找不到 Kronos 源码 {vendor}，请先运行 bash scripts/macbook_setup.sh")
        model_path = Path(weights_dir) / "Kronos-small"
        tokenizer_path = Path(weights_dir) / "Kronos-Tokenizer-base"
        for snapshot in (model_path, tokenizer_path):
            if not all((snapshot / filename).is_file() for filename in ("config.json", "model.safetensors")):
                raise FileNotFoundError(f"Kronos 本地快照不完整：{snapshot}，请运行 bash scripts/macbook_setup.sh")

        if str(vendor) not in sys.path:
            sys.path.insert(0, str(vendor))
        import torch
        from model import Kronos, KronosPredictor, KronosTokenizer

        self._seed_sampling = torch.manual_seed
        tokenizer = KronosTokenizer.from_pretrained(str(tokenizer_path), local_files_only=True).eval()
        model = Kronos.from_pretrained(str(model_path), local_files_only=True).eval()

        if device == "auto":
            device = "mps" if torch.backends.mps.is_available() else "cpu"

        def make_predictor(target: str):
            return KronosPredictor(model, tokenizer, device=target, max_context=MAX_CONTEXT)

        self._make_predictor = make_predictor
        try:
            self._predictor = make_predictor(device)
        except RuntimeError as exc:
            if device != "mps":
                raise
            self._fallback_to_cpu(exc)

    def _fallback_to_cpu(self, error: RuntimeError) -> None:
        """整个预测器切换到 CPU，后续调用沿用该设备。"""
        self._predictor = self._make_predictor("cpu")
        reason = str(error).splitlines()
        detail = reason[0] if reason else type(error).__name__
        print(f"警告：Kronos MPS 运行失败，已切换到 CPU。{detail}", file=sys.stderr)

    def _sample(self, context: pd.DataFrame, future: pd.DatetimeIndex) -> pd.Series:
        self._seed_sampling(self.seed)
        prediction = self._predictor.predict(
            df=context,
            x_timestamp=context.index.to_series(),
            y_timestamp=future.to_series(),
            pred_len=self.horizon,
            sample_count=self.sample_count,
            verbose=False,
        )
        return prediction["close"].set_axis(future)

    def predict(self, df: pd.DataFrame) -> pd.Series:
        """用最后 lookback 行预测未来工作日的收盘价。"""
        if not isinstance(df.index, pd.DatetimeIndex) or df.empty or df.index.hasnans:
            raise ValueError("Kronos 需要非空且以有效时间戳索引的历史行情")
        if not df.index.is_monotonic_increasing or not df.index.is_unique:
            raise ValueError("Kronos 历史时间戳必须唯一且递增")

        columns = OHLC + [column for column in ("volume", "amount") if column in df]
        context = df.loc[:, columns].tail(self.lookback).copy()
        # 上游在 volume 缺失时会覆盖 amount，显式补零保留已有的成交额。
        context["volume"] = context["volume"].fillna(0.0) if "volume" in context else 0.0
        if "amount" in context:
            context["amount"] = context["amount"].fillna(0.0)
        future = pd.bdate_range(context.index[-1] + pd.offsets.BDay(), periods=self.horizon, normalize=False)

        with self._sampling_lock:
            try:
                return self._sample(context, future)
            except RuntimeError as exc:
                if self._predictor.device != "mps":
                    raise
                self._fallback_to_cpu(exc)
            return self._sample(context, future)
