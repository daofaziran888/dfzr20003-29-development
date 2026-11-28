"""工具器械领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

批量器材交接（工具成组收领回执）的领域逻辑放在 tooling_handover.py，
本服务只负责单件器材登记，并为新登记器材初始化质量状态与占用情况。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService


class ToolingService(BaseModuleService):
    MODULE = "tooling"
    ENTITY = "工具"
    OPERATION_TERM = "登记工具"
    LIST_FIELDS = ["工具名称", "制作材质", "维护周期", "使用状态", "质量状态", "占用情况", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["工具名称", "制作材质", "维护周期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记工具": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if entry is not None:
            # 单件器材登记后默认合格、待领用，批量交接据此判断能否收领；
            # 基类会按 LIST_FIELDS 预置空值，这里把空值兜底为默认状态。
            if not entry.get("质量状态"):
                entry["质量状态"] = "合格"
            if not entry.get("占用情况"):
                entry["占用情况"] = "待领用"
        return entry, missing
