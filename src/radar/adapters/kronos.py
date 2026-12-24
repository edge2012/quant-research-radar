"""Kronos 接入骨架，在 MacBook 上接入本地模型与分词器。"""

import pandas as pd

from .base import BaseAdapter
from .registry import register


@register("kronos")
class KronosAdapter(BaseAdapter):
    """预留从本地 Kronos 权重加载和生成开盘价路径的接口。"""

    def load(self, weights_dir: str, device: str) -> None:
        """在实际加载时引入模型依赖并预留本地权重、分词器接线。"""
        import torch
        from huggingface_hub import snapshot_download

        # 接入上游 Kronos 与分词器后，在这里从冻结的本地快照加载。
        # torch 用于设备选择。snapshot_download 可用于准备固定 revision 的快照。
        raise NotImplementedError("Kronos adapter 骨架待在 MacBook 上接入")

    def predict(self, df: pd.DataFrame) -> pd.Series:
        """预留生成未来开盘价及时间戳的接口。"""
        raise NotImplementedError("Kronos 预测待接入")
