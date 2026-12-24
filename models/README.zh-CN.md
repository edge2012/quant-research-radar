# 模型 adapter 契约

[English](README.md) | [简体中文](README.zh-CN.md)

每个模型实现一个 adapter，只暴露两个方法：

```python
class Adapter:
    def load(self, weights_dir: str, device: str) -> None:
        """加载权重与分词器。"""

    def predict(self, df: pd.DataFrame) -> pd.Series:
        """
        df: 至少含 open/high/low/close，index 为时间戳
        return: 未来 N 期预测（价格路径），index 为未来时间戳
        """
```

评测层只调用这两个方法。**Adapter 不许碰 `eval/`。**

## 新增模型的步骤

1. 在 `models/` 下建 `<model_name>/adapter.py`，实现上面两个方法
2. 在 `registry/` 登记：权重版本、许可、论文、下载地址、参数量
3. 跑 `tests/test_adapter_contract.py` 确认契约
4. 在 `configs/` 加一份配置，跑 `eval/run.py`
