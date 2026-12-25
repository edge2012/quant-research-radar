"""Predict daily close prices using local Kronos source and frozen weights."""

import os
import sys
from pathlib import Path
from threading import Lock

import pandas as pd

from radar.data import OHLC

from .base import BaseAdapter
from .registry import register

MAX_CONTEXT = 512
SNAPSHOT_FILES = ("config.json", "model.safetensors")


def local_snapshots(weights_dir: str | Path, version: str) -> tuple[Path, Path]:
    """Resolve the versioned model and shared tokenizer snapshots."""
    model_path = Path(weights_dir) / f"Kronos-{version}"
    tokenizer_path = Path(weights_dir) / "Kronos-Tokenizer-base"
    for snapshot in (model_path, tokenizer_path):
        if not snapshot.is_dir():
            raise FileNotFoundError(
                f"Kronos weights directory not found: {snapshot}. Run bash scripts/macbook_setup.sh --model {version}"
            )
        if not all((snapshot / filename).is_file() for filename in SNAPSHOT_FILES):
            raise FileNotFoundError(
                f"Incomplete local Kronos snapshot at {snapshot}. Run bash scripts/macbook_setup.sh --model {version}"
            )
    return model_path, tokenizer_path


@register("kronos")
class KronosAdapter(BaseAdapter):
    """Convert trading-day history to Kronos inputs and return a close-price path."""

    # Torch shares its sampling seed across the process. Keep seeding and sampling together for each Kronos request.
    _sampling_lock = Lock()

    def __init__(
        self, *, horizon: int = 6, seed: int = 42, lookback: int = 128, sample_count: int = 1,
        version: str = "small",
    ):
        super().__init__(horizon=horizon, seed=seed)
        if not 1 <= horizon <= MAX_CONTEXT:
            raise ValueError(f"Kronos horizon must be between 1 and {MAX_CONTEXT}")
        self.lookback = lookback
        self.sample_count = sample_count
        self.version = version

    def load(self, weights_dir: str, device: str) -> None:
        """Load the model and tokenizer from local snapshots, importing Torch only here."""
        model_path, tokenizer_path = local_snapshots(weights_dir, self.version)
        project = Path(os.environ.get("RADAR_PROJECT_ROOT", Path(__file__).resolve().parents[3]))
        vendor = (project / "vendor/kronos").resolve()
        if not (vendor / "model/__init__.py").is_file():
            raise FileNotFoundError(
                f"Kronos source not found at {vendor}. Run bash scripts/macbook_setup.sh --model {self.version}"
            )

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
        """Move the entire predictor to CPU and keep using CPU for subsequent calls."""
        self._predictor = self._make_predictor("cpu")
        reason = str(error).splitlines()
        detail = reason[0] if reason else type(error).__name__
        print(f"Warning: Kronos failed on MPS and switched to CPU. {detail}", file=sys.stderr)

    def _sample(self, context: pd.DataFrame, future: pd.DatetimeIndex) -> pd.DataFrame:
        self._seed_sampling(self.seed)
        prediction = self._predictor.predict(
            df=context,
            x_timestamp=context.index.to_series(),
            y_timestamp=future.to_series(),
            pred_len=self.horizon,
            sample_count=self.sample_count,
            verbose=False,
        )
        return prediction.set_axis(future)

    def predict(self, df: pd.DataFrame) -> pd.Series:
        """Predict future weekday close prices from the last lookback rows."""
        return self.predict_ohlc(df)["close"]

    def predict_ohlc(self, df: pd.DataFrame, future: pd.DatetimeIndex | None = None) -> pd.DataFrame:
        """Keep the sampled channels together and use the supplied market calendar."""
        if not isinstance(df.index, pd.DatetimeIndex) or df.empty or df.index.hasnans:
            raise ValueError("Kronos requires nonempty market history indexed by valid timestamps")
        if not df.index.is_monotonic_increasing or not df.index.is_unique:
            raise ValueError("Kronos history timestamps must be unique and increasing")

        columns = OHLC + [column for column in ("volume", "amount") if column in df]
        context = df.loc[:, columns].tail(self.lookback).copy()
        # Fill missing volume with zero to keep upstream code from overwriting the existing amount.
        context["volume"] = context["volume"].fillna(0.0) if "volume" in context else 0.0
        if "amount" in context:
            context["amount"] = context["amount"].fillna(0.0)
        if future is None:
            future = pd.bdate_range(context.index[-1] + pd.offsets.BDay(), periods=self.horizon, normalize=False)

        with self._sampling_lock:
            try:
                return self._sample(context, future)
            except RuntimeError as exc:
                if self._predictor.device != "mps":
                    raise
                self._fallback_to_cpu(exc)
            return self._sample(context, future)
