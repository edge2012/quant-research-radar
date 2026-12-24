# Model adapter contract

[English](README.md) | [简体中文](README.zh-CN.md)

Each model implements an adapter that exposes two methods.

```python
class Adapter:
    def load(self, weights_dir: str, device: str) -> None:
        """Load the weights and tokenizer."""

    def predict(self, df: pd.DataFrame) -> pd.Series:
        """
        df: Timestamp-indexed data with at least open/high/low/close columns
        return: Predicted price path for the next N periods, indexed by future timestamps
        """
```

The evaluation layer calls only these two methods. Keep adapter changes out of `eval/`.

## Adding a model

1. Create `models/<model_name>/adapter.py` and implement the two methods.
2. Record the weights version, license, paper, download URL, and parameter count in `registry/`.
3. Run `tests/test_adapter_contract.py` to verify the contract.
4. Add a configuration in `configs/` and run `eval/run.py`.
