"""策略下发服务：保留通用状态流转，并接入试点放行/扩展/重试规则。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.pilot_deploy import pilot_deploy_service


class DeployPolicyService(BaseModuleService):
    MODULE = "deploy_policy"
    ENTITY = "策略分发"
    OPERATION_TERM = "校验"
    LIST_FIELDS = ["分发编号", "策略内容", "目标节点", "下发状态", "生效时间", "冲突策略", "回滚版本", "操作时间"]
    REQUIRED_FIELDS = ["分发编号", "策略内容", "目标节点"]
    STATUS_ORDER = ["待下发", "已生效", "冲突待处理", "已回滚"]
    ACTION_RULES = {"下发策略": "已生效", "标记冲突": "冲突待处理", "回滚策略": "已回滚"}
    NEGATIVE_ACTIONS = ["回滚策略"]

    PILOT_CREATE_ACTIONS = {"生成试点放行单", "创建试点放行单", "试点下发", "设为试点"}
    PILOT_CONFIRM_ACTIONS = {"确认试点节点", "确认实际启用版本", "回写启用版本"}
    PILOT_EXPAND_ACTIONS = {"扩大下发", "提交扩展", "扩展下发", "扩展节点下发"}
    PILOT_RETRY_ACTIONS = {"重试失败节点", "重试扩展", "重试下发"}

    def run_action(
        self,
        entry_id: int,
        action: str,
        payload: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        data = dict(payload or {})
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        release_ref = data.get("release_id") or data.get("releaseId")
        if release_ref is None and action not in self.PILOT_CREATE_ACTIONS:
            existing_release = pilot_deploy_service.find_for_policy(entry_id)
            release_ref = existing_release.get("id") if existing_release else entry_id

        if action in self.PILOT_CREATE_ACTIONS:
            data.setdefault("policy_id", entry_id)
            data.setdefault("policy_code", entry.get("分发编号"))
            result = pilot_deploy_service.create_release(data)
            release = result.get("release")
            return (release, result["message"]) if result.get("ok") else (None, result["message"])

        if action in self.PILOT_CONFIRM_ACTIONS:
            result = pilot_deploy_service.confirm_node(
                release_ref,
                data.get("node") or data.get("node_id"),
                data.get("actual_version") or data.get("version"),
                data,
            )
            release = result.get("release")
            if result.get("ok"):
                return release, result["message"]
            return None, result["message"]

        if action in self.PILOT_EXPAND_ACTIONS:
            result = pilot_deploy_service.expand(release_ref, payload=data)
            release = result.get("release")
            if result.get("ok"):
                return release, result["message"]
            # 即使存在失败节点，也把放行单带回，便于页面展示资格和重试范围。
            return release, result["message"]

        if action in self.PILOT_RETRY_ACTIONS:
            result = pilot_deploy_service.retry(release_ref, payload=data)
            release = result.get("release")
            return release if result.get("ok") or release is not None else None, result["message"]

        return super().run_action(entry_id, action, data)

    # 显式领域方法别名，便于测试或其他后端服务直接调用。
    def create_pilot_release(self, payload: dict[str, Any] | None = None, **kwargs: Any):
        return pilot_deploy_service.create_release(payload, **kwargs)

    def generate_pilot_release(self, payload: dict[str, Any] | None = None, **kwargs: Any):
        return pilot_deploy_service.create_release(payload, **kwargs)

    def confirm_pilot_node(self, *args: Any, **kwargs: Any):
        return pilot_deploy_service.confirm_node(*args, **kwargs)

    def confirm_actual_version(self, payload: dict[str, Any] | None = None, **kwargs: Any):
        return pilot_deploy_service.confirm_gradient_version({**(payload or {}), **kwargs})

    def expand_pilot_release(self, *args: Any, **kwargs: Any):
        return pilot_deploy_service.expand(*args, **kwargs)

    def expand_deployment(self, *args: Any, **kwargs: Any):
        return pilot_deploy_service.expand(*args, **kwargs)

    def retry_failed_nodes(self, *args: Any, **kwargs: Any):
        return pilot_deploy_service.retry(*args, **kwargs)


def create_pilot_release(payload: dict[str, Any] | None = None, **kwargs: Any):
    return pilot_deploy_service.create_release(payload, **kwargs)


def generate_pilot_release(payload: dict[str, Any] | None = None, **kwargs: Any):
    return pilot_deploy_service.create_release(payload, **kwargs)


def confirm_pilot_node(*args: Any, **kwargs: Any):
    return pilot_deploy_service.confirm_node(*args, **kwargs)


def expand_pilot_release(*args: Any, **kwargs: Any):
    return pilot_deploy_service.expand(*args, **kwargs)


def retry_failed_nodes(*args: Any, **kwargs: Any):
    return pilot_deploy_service.retry(*args, **kwargs)
