"""梯度加密服务：通用配置流转之外，支持实际版本确认回写和停用冲突控制。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.pilot_deploy import pilot_deploy_service


class GradientEncryptService(BaseModuleService):
    MODULE = "gradient_encrypt"
    ENTITY = "加密配置"
    OPERATION_TERM = "关联"
    LIST_FIELDS = ["配置编号", "加密方案", "密钥长度", "同态层级", "计算开销", "通信开销", "关联任务", "配置状态"]
    REQUIRED_FIELDS = ["配置编号", "加密方案", "密钥长度"]
    STATUS_ORDER = ["草稿", "待验证", "已启用", "已停用"]
    ACTION_RULES = {"提交验证": "待验证", "启用配置": "已启用", "停用配置": "已停用"}
    NEGATIVE_ACTIONS = ["停用配置"]

    def run_action(
        self,
        entry_id: int,
        action: str,
        payload: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        data = dict(payload or {})

        if action == "确认实际启用版本":
            data.setdefault("config_id", entry_id)
            result = pilot_deploy_service.confirm_gradient_version(data)
            release = result.get("release")
            if result.get("ok"):
                row = self.get_entry(entry_id)
                return row or release, result["message"]
            return None, result["message"]

        if action in self.ACTION_RULES:
            # 与试点确认共用锁，保证“停用”和“确认回写”冲突时结果可串行解释。
            with pilot_deploy_service.lock:
                entry, message = super().run_action(entry_id, action, data)
                if entry is not None:
                    # 立即按最新配置状态重算放行单，使随后的扩展提交无法使用旧资格。
                    for release_summary in pilot_deploy_service.list_releases():
                        full = pilot_deploy_service.find_release(release_summary.get("id"))
                        if full is not None:
                            pilot_deploy_service._refresh_release(full)  # noqa: SLF001
                return entry, message

        return super().run_action(entry_id, action, data)


def confirm_actual_version(payload: dict[str, Any] | None = None, **kwargs: Any):
    from app.services.pilot_deploy import pilot_deploy_service
    return pilot_deploy_service.confirm_gradient_version({**(payload or {}), **kwargs})
