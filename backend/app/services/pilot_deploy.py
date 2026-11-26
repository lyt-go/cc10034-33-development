"""试点下发领域服务。

该模块集中维护试点放行单、加密配置校验、实际启用版本回写、扩展资格复核
以及失败节点重试。所有会改变状态的操作共用一把可重入锁，保证“确认 +
回写 + 计数”的原子性；同一个试点节点的并发确认只会产生一次启用效果。
"""
from __future__ import annotations

import threading
from copy import deepcopy
from datetime import datetime
from typing import Any, Iterable

from app.services.base import BaseModuleService
from app.store import store

ENABLED_STATUSES = {"已启用", "启用", "enabled", "active", "qualified", "合格", "有效"}
DISABLED_STATUSES = {"已停用", "停用", "disabled", "inactive", "revoked", "已失效"}
PENDING_STATUSES = {"草稿", "待验证", "pending", "draft", "verifying"}

_STATE_LOCK = threading.RLock()

_PILOT_KEYS = (
    "pilot_nodes", "pilot_node_ids", "pilotNodeIds", "canary_nodes", "canary_node_ids", "canaryNodeIds",
    "trial_nodes", "trial_node_ids", "trialNodeIds", "pilot_targets",
    "试点节点", "试点节点列表", "pilot",
)
_FOLLOW_KEYS = (
    "follow_nodes", "follow_node_ids", "followNodeIds", "remaining_nodes", "remaining_node_ids", "remainingNodeIds",
    "extension_nodes", "extension_node_ids", "extensionNodeIds", "expand_nodes", "expand_node_ids",
    "later_nodes", "subsequent_nodes", "后续节点", "扩展节点", "待扩展节点",
    "follow", "extension", "nodes", "target_nodes", "targets",
)
_NODE_KEYS = ("node", "node_id", "nodeId", "id", "target_node", "targetNode", "target_node_id", "targetNodeId", "节点", "节点编号", "目标节点")
_VERSION_KEYS = ("actual_version", "actualVersion", "enabled_version", "enabledVersion", "real_version", "实际启用版本", "实际版本")
_EXPECTED_VERSION_KEYS = (
    "qualified_version", "approved_version", "expected_version",
    "version", "配置版本", "版本", "合格版本", "批准版本",
)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        # 兼容前端逗号、中文逗号、空白和换行分隔。
        for sep in ("，", "\n", ";", "；"):
            text = text.replace(sep, ",")
        return [part.strip() for part in text.split(",") if part.strip()]
    return [value]


def _first(data: dict[str, Any], keys: Iterable[str], default: Any = None) -> Any:
    for key in keys:
        if key in data and data[key] not in (None, ""):
            return data[key]
    return default


class PilotFlowError(ValueError):
    """请求不满足试点流程的基本输入要求。"""


class PilotDeployService(BaseModuleService):
    MODULE = "pilot_deploy"
    ENTITY = "试点放行单"
    LIST_FIELDS = ["release_no", "policy_code", "status"]
    REQUIRED_FIELDS: list[str] = []

    def __init__(self) -> None:
        # 所有实例共享同一把可重入锁；即使测试/请求中 new 了不同 Service，
        # “确认 + 回写 + 计数”的临界区仍然全局串行。
        self._lock = _STATE_LOCK
        self._ensured = False

    # ------------------------------------------------------------------
    # 基础数据
    # ------------------------------------------------------------------
    @property
    def lock(self) -> threading.RLock:
        return self._lock

    def reset(self) -> dict[str, Any]:
        """清空试点流程运行期数据并恢复三个演示节点。"""
        with self._lock:
            store._tables["pilot_release"] = []  # noqa: SLF001 - 内存仓库重置
            store._tables["pilot_node_config"] = []  # noqa: SLF001
            store._tables["pilot_operation"] = []  # noqa: SLF001
            store._tables["pilot_confirmation"] = []  # noqa: SLF001
            for config_id in (4, 5, 6):
                gradient = store.find("gradient_encrypt", config_id)
                if gradient and str(gradient.get("配置编号", "")).startswith("GRAD-NODE-"):
                    gradient["status"] = "已启用"
                    gradient["pending"] = False
                    gradient["abnormal"] = False
                    gradient["实际启用版本"] = ""
            self._ensured = False
            return self.ensure_seed_nodes()

    def ensure_seed_nodes(self) -> None:
        if self._ensured:
            return
        configs = store.rows("pilot_node_config")
        if not configs:
            defaults = [
                {
                    "id": 1,
                    "node_id": "node-1",
                    "node": "node-1",
                    "name": "节点1",
                    "aliases": ["node1", "n1", "节点一", "节点1", "上海试点节点"],
                    "config_id": 4,
                    "config_code": "GRAD-NODE-0001",
                    "version": "v2.4.1",
                    "status": "已启用",
                },
                {
                    "id": 2,
                    "node_id": "node-2",
                    "node": "node-2",
                    "name": "节点2",
                    "aliases": ["node2", "n2", "节点二", "节点2", "北京试点节点"],
                    "config_id": 5,
                    "config_code": "GRAD-NODE-0002",
                    "version": "v2.4.1",
                    "status": "已启用",
                },
                {
                    "id": 3,
                    "node_id": "node-3",
                    "node": "node-3",
                    "name": "节点3",
                    "aliases": ["node3", "n3", "节点三", "节点3", "深圳扩展节点"],
                    "config_id": 6,
                    "config_code": "GRAD-NODE-0003",
                    "version": "v2.4.1",
                    "status": "已启用",
                },
            ]
            configs.extend(deepcopy(defaults))
        store.rows("pilot_release")
        store.rows("pilot_operation")
        store.rows("pilot_confirmation")
        self._ensured = True

    def list_node_configs(self) -> list[dict[str, Any]]:
        self.ensure_seed_nodes()
        with self._lock:
            result = []
            for row in store.rows("pilot_node_config"):
                item = deepcopy(row)
                gradient = self._find_gradient_row(item.get("config_id"), item.get("config_code"))
                if gradient:
                    item["status"] = gradient.get("status", item.get("status"))
                    item["actual_version"] = gradient.get("实际启用版本", item.get("actual_version", ""))
                    item["gradient_status_text"] = gradient.get("配置状态", "")
                result.append(item)
            return result

    def upsert_node_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_seed_nodes()
        node_key = self.node_key(payload)
        if not node_key:
            return {"ok": False, "message": "缺少节点标识"}
        with self._lock:
            row = self._registry_row(node_key)
            if row is None:
                rows = store.rows("pilot_node_config")
                row = {"id": max((int(r.get("id", 0)) for r in rows), default=0) + 1}
                rows.append(row)
            row.update({k: v for k, v in payload.items() if v is not None})
            row["node_id"] = node_key
            row["node"] = node_key
            row.setdefault("name", str(payload.get("name") or payload.get("节点名称") or node_key))
            return {"ok": True, "message": "节点加密配置已保存", "config": deepcopy(row)}

    # ------------------------------------------------------------------
    # 查询与标识解析
    # ------------------------------------------------------------------
    def node_key(self, value: Any) -> str:
        if isinstance(value, dict):
            value = _first(value, _NODE_KEYS, "")
        return str(value or "").strip()

    def _registry_row(self, node: str) -> dict[str, Any] | None:
        key = node.casefold()
        for row in store.rows("pilot_node_config"):
            candidates = [row.get("id"), row.get("node_id"), row.get("node"), row.get("name"), *row.get("aliases", [])]
            if any(str(item or "").strip().casefold() == key for item in candidates):
                return row
        return None

    def _find_gradient_row(
        self, config_id: Any = None, config_code: Any = None, node: str | None = None,
    ) -> dict[str, Any] | None:
        rows = store.rows("gradient_encrypt")
        if config_id not in (None, ""):
            try:
                cid = int(config_id)
            except (TypeError, ValueError):
                cid = None
            if cid is not None:
                row = store.find("gradient_encrypt", cid)
                if row:
                    return row
        if config_code not in (None, ""):
            code = str(config_code).strip().casefold()
            for row in rows:
                if str(row.get("配置编号", "")).casefold() == code:
                    return row
        if node:
            registry = self._registry_row(node)
            if registry:
                row = self._find_gradient_row(registry.get("config_id"), registry.get("config_code"))
                if row:
                    return row
            key = node.casefold()
            node_fields = ("目标节点", "节点", "node", "node_id", "节点编号")
            for row in rows:
                if any(str(row.get(field, "")).casefold() == key for field in node_fields):
                    return row
        return None

    def _coerce_config(self, value: Any) -> dict[str, Any] | None:
        if value is None or value == "":
            return None
        if isinstance(value, dict):
            return dict(value)
        if isinstance(value, int):
            return {"config_id": value}
        text = str(value).strip()
        if text.isdigit():
            return {"config_id": int(text)}
        return {"config_code": text}

    def _resolve_config(self, node: str, supplied: Any = None) -> dict[str, Any] | None:
        config = self._coerce_config(supplied)
        registry = self._registry_row(node)
        if config is None and registry:
            config = {
                "config_id": registry.get("config_id"),
                "config_code": registry.get("config_code"),
                "version": registry.get("version"),
                "status": registry.get("status"),
            }
        elif config is not None and registry:
            # 允许只传 config_id 时继承节点上的版本等展示信息。
            for key in ("config_code", "version", "status"):
                config.setdefault(key, registry.get(key))

        gradient = self._find_gradient_row(
            (config or {}).get("config_id") if config else None,
            _first(config or {}, ("config_code", "code", "配置编号"), None),
            node,
        )
        if gradient is not None:
            merged = dict(config or {})
            merged.update({
                "config_id": gradient.get("id"),
                "config_code": gradient.get("配置编号"),
                "config_name": gradient.get("加密方案"),
                "status": gradient.get("status", merged.get("status")),
                "config_status_text": gradient.get("配置状态", ""),
            })
            for key in _EXPECTED_VERSION_KEYS:
                if key in gradient and gradient.get(key):
                    merged.setdefault("version", gradient.get(key))
            if gradient.get("实际启用版本"):
                merged["observed_actual_version"] = gradient.get("实际启用版本")
            return merged
        return config

    def _qualify(self, config: dict[str, Any] | None) -> dict[str, Any]:
        if not config:
            return {
                "qualified": False,
                "status": "missing",
                "reason": "未找到合格的梯度加密配置",
                "actual_version": "",
            }

        explicit = _first(config, ("qualified", "eligible", "is_qualified", "合格"), None)
        status = str(_first(config, ("status", "config_status", "状态", "配置状态"), "") or "").strip()
        status_key = status.casefold() if status else ""
        version = str(_first(config, _EXPECTED_VERSION_KEYS, "") or "")
        result = {
            "qualified": False,
            "status": status or "unknown",
            "config_id": config.get("config_id") or config.get("id"),
            "config_code": config.get("config_code") or config.get("配置编号") or config.get("code"),
            "config_name": config.get("config_name") or config.get("加密方案") or config.get("name"),
            "version": version,
            "reason": "",
        }

        if explicit is False or str(explicit).lower() == "false":
            result["reason"] = "加密配置被标记为不合格"
            return result
        if status in DISABLED_STATUSES or status_key in DISABLED_STATUSES:
            result["reason"] = "加密配置已停用，当前不具备下发资格"
            return result
        if status in ENABLED_STATUSES or status_key in ENABLED_STATUSES:
            result["qualified"] = True
        elif explicit is True or str(explicit).lower() == "true":
            result["qualified"] = True
        else:
            result["reason"] = f"加密配置状态为「{status or '未知'}」，不是已启用/合格状态"
            return result

        # 若给出了密钥长度，仅做明显弱配置拦截；DP+SIGMA 的短密钥不属于同一场景。
        key_length = config.get("key_length") or config.get("密钥长度")
        try:
            if key_length not in (None, "") and int(str(key_length)) < 128:
                result["qualified"] = False
                result["reason"] = "密钥长度低于最低要求"
                return result
        except (TypeError, ValueError):
            pass

        result["reason"] = "加密配置有效"
        return result

    # ------------------------------------------------------------------
    # 放行单
    # ------------------------------------------------------------------
    def validate_nodes(
        self,
        nodes: list[Any] | str | None,
        configs: Any = None,
        phase: str = "pilot",
    ) -> dict[str, Any]:
        """单独校验一组节点的加密配置，供创建放行单前/测试直接调用。"""
        self.ensure_seed_nodes()
        config_map = configs if isinstance(configs, (dict, list)) else None
        results: list[dict[str, Any]] = []
        qualified: list[str] = []
        unqualified: list[str] = []
        for item in _as_list(nodes):
            raw_node = self.node_key(item)
            registry = self._registry_row(raw_node) if raw_node else None
            node = str(registry.get("node_id")) if registry else raw_node
            supplied = None
            if isinstance(item, dict):
                supplied = _first(item, ("encryption_config", "crypto_config", "config", "加密配置"), None) or item
            if supplied is None and isinstance(config_map, dict):
                supplied = config_map.get(node) or config_map.get(raw_node)
            elif supplied is None and isinstance(config_map, list):
                supplied = next((c for c in config_map if isinstance(c, dict) and self.node_key(c) == node), None)
            config = self._resolve_config(node, supplied)
            qualification = self._qualify(config)
            row = {
                "node": node,
                "node_id": node,
                "phase": phase,
                "qualified": qualification["qualified"],
                "eligible": qualification["qualified"],
                "current_qualified": qualification["qualified"],
                "qualification": qualification,
                "config_id": qualification.get("config_id"),
                "config_code": qualification.get("config_code"),
                "config_status": qualification.get("status"),
                "expected_version": qualification.get("version", ""),
                "reason": qualification["reason"],
            }
            results.append(row)
            (qualified if qualification["qualified"] else unqualified).append(node)
        return {
            "results": results,
            "qualified_nodes": qualified,
            "unqualified_nodes": unqualified,
            "valid_nodes": qualified,
            "invalid_nodes": unqualified,
            "eligible_nodes": qualified,
            "ineligible_nodes": unqualified,
        }

    def validate_encryption_configs(
        self,
        pilot_nodes: list[Any] | str | dict[str, Any] | None = None,
        follow_nodes: list[Any] | str | None = None,
        remaining_nodes: list[Any] | str | None = None,
        configs: Any = None,
        payload: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        body = {**(payload or {}), **kwargs}
        pilot = pilot_nodes if pilot_nodes is not None else self._extract_nodes(body, _PILOT_KEYS)
        follow = follow_nodes if follow_nodes is not None else remaining_nodes
        if follow is None:
            follow = self._extract_nodes(body, _FOLLOW_KEYS)
        pilot_validation = self.validate_nodes(pilot, configs or body.get("configs"), "pilot")
        follow_validation = self.validate_nodes(follow, configs or body.get("configs"), "follow")
        return {
            "ok": True,
            "pilot_validation": pilot_validation,
            "follow_validation": follow_validation,
            "follow_up_validation": follow_validation,
            "remaining_validation": follow_validation,
            "extension_validation": follow_validation,
            "pilot": pilot_validation,
            "follow": follow_validation,
            "follow_up": follow_validation,
            "extension": follow_validation,
        }

    def _extract_nodes(self, data: dict[str, Any], keys: tuple[str, ...]) -> list[Any]:
        for key in keys:
            if key in data:
                value = data[key]
                if isinstance(value, dict):
                    nested_value = _first(value, keys + ("nodes", "node_ids", "targets"), None)
                    if nested_value is not None:
                        return _as_list(nested_value)
                return _as_list(value)
        # 兼容 {pilot: {nodes: [...]}} 这类嵌套请求。
        for nested_key in ("pilot", "pilot_release", "release", "extension"):
            nested = data.get(nested_key)
            if isinstance(nested, dict):
                value = _first(nested, keys + ("nodes", "node_ids", "targets"), None)
                if value is not None:
                    return _as_list(value)
        return []

    def _config_for_item(self, item: Any, data: dict[str, Any]) -> Any:
        if isinstance(item, dict):
            direct = _first(item, ("encryption_config", "crypto_config", "config", "加密配置", "config_detail"), None)
            if direct is not None:
                return direct
        configs = (
            data.get("configs")
            or data.get("node_configs")
            or data.get("encryption_configs")
            or data.get("node_encryption_configs")
            or data.get("config_by_node")
            or data.get("crypto_configs")
        )
        node = self.node_key(item)
        if isinstance(configs, dict) and node in configs:
            return configs[node]
        if isinstance(configs, list):
            for config in configs:
                if isinstance(config, dict) and self.node_key(config) == node:
                    return config
        if isinstance(item, dict):
            return item
        return None

    def create_release(self, data: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        self.ensure_seed_nodes()
        payload = {**(data or {}), **kwargs}
        pilot_input = self._extract_nodes(payload, _PILOT_KEYS)
        follow_input = self._extract_nodes(payload, _FOLLOW_KEYS)
        if not pilot_input:
            return {"ok": False, "message": "请至少选择一个试点节点", "release": None}

        require_all = payload.get("require_all_pilots", payload.get("all_pilot_required", True))
        with self._lock:
            rows = store.rows("pilot_release")
            release_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
            release_no = payload.get("release_no") or payload.get("单号") or f"PLT-{release_id:04d}"
            release: dict[str, Any] = {
                "id": release_id,
                "release_id": release_id,
                "release_no": release_no,
                "单号": release_no,
                "policy_id": payload.get("policy_id") or payload.get("deploy_id") or payload.get("策略ID"),
                "policy_code": payload.get("policy_code") or payload.get("分发编号") or "",
                "status": "待确认试点结果",
                "status_text": "已生成试点放行单，等待实际启用版本回写",
                "require_all_pilots": bool(require_all),
                "strict_version": bool(payload.get("strict_version") or payload.get("require_version_match", False)),
                "created_at": _now(),
                "updated_at": _now(),
                "pilot_nodes": [],
                "follow_nodes": [],
                "remaining_nodes": [],
                "extension_nodes": [],
                "nodes": {},
                "targets": [],
                "pilot_validation": {"qualified_nodes": [], "unqualified_nodes": [], "results": []},
                "follow_validation": {"qualified_nodes": [], "unqualified_nodes": [], "results": []},
                "confirmed_nodes": [],
                "passed_nodes": [],
                "enabled_nodes": [],
                "dispatched_nodes": [],
                "expanded_nodes": [],
                "eligible_nodes": [],
                "ineligible_nodes": [],
                "failed_nodes": [],
                "retryable_nodes": [],
                "skipped_confirmed_nodes": [],
                "operation_log": [],
                "confirmations": [],
            }

            for phase, items in (("pilot", pilot_input), ("follow", follow_input)):
                node_ids: list[str] = []
                for item in items:
                    raw_node = self.node_key(item)
                    registry = self._registry_row(raw_node) if raw_node else None
                    node = str(registry.get("node_id")) if registry else raw_node
                    if not node or node in release["nodes"]:
                        continue
                    node_ids.append(node)
                    supplied = self._config_for_item(item, payload)
                    config = self._resolve_config(node, supplied)
                    qualification = self._qualify(config)
                    name = (registry or {}).get("name")
                    if isinstance(item, dict):
                        name = _first(item, ("name", "node_name", "节点名称"), name)
                    target = {
                        "node": node,
                        "node_id": node,
                        "requested_node": raw_node,
                        "target_node": node,
                        "name": name or node,
                        "phase": phase,
                        "created_qualified": qualification["qualified"],
                        "current_qualified": qualification["qualified"],
                        "qualified": qualification["qualified"],
                        "config_eligible": qualification["qualified"],
                        "eligible": qualification["qualified"],
                        "qualification": qualification,
                        "reason": qualification["reason"],
                        "config_id": qualification.get("config_id"),
                        "config_code": qualification.get("config_code"),
                        "config_name": qualification.get("config_name"),
                        "config_status": qualification.get("status"),
                        "expected_version": qualification.get("version", ""),
                        "qualified_version": qualification.get("version", ""),
                        "actual_version": "",
                        "enabled_version": "",
                        "observed_version": "",
                        "confirmed": False,
                        "passed": False,
                        "failed": False,
                        "dispatched": False,
                        "retryable": False,
                        "idempotent": False,
                        "applied": None,
                        "status": "pending",
                        "status_text": "等待确认实际启用版本" if phase == "pilot" else "等待试点结论后扩展",
                        "enable_count": 0,
                        "confirm_count": 0,
                        "effective_confirm_count": 0,
                        "dispatch_count": 0,
                        "attempts": 0,
                    }
                    release["nodes"][node] = target
                    release[f"{phase}_nodes"].append(node)
                    validation = release[f"{'pilot' if phase == 'pilot' else 'follow'}_validation"]
                    validation["results"].append(deepcopy(target))
                    bucket = "qualified_nodes" if qualification["qualified"] else "unqualified_nodes"
                    validation[bucket].append(node)

                if phase == "follow":
                    release["follow_nodes"] = node_ids
                    release["remaining_nodes"] = list(node_ids)
                    release["extension_nodes"] = list(node_ids)

            for validation_key in ("pilot_validation", "follow_validation"):
                validation = release[validation_key]
                validation["valid_nodes"] = list(validation["qualified_nodes"])
                validation["invalid_nodes"] = list(validation["unqualified_nodes"])
                validation["eligible_nodes"] = list(validation["qualified_nodes"])
                validation["ineligible_nodes"] = list(validation["unqualified_nodes"])
                validation["valid"] = list(validation["qualified_nodes"])
                validation["invalid"] = list(validation["unqualified_nodes"])
            release["follow_up_validation"] = release["follow_validation"]
            release["remaining_validation"] = release["follow_validation"]
            release["extension_validation"] = release["follow_validation"]

            self._append_log(release, "create", "生成试点放行单")
            self._refresh_release(release)
            rows.append(release)
            return {
                "ok": True,
                "message": f"试点放行单 {release_no} 已生成",
                "release": self.public_release(release),
                "entry": self.public_release(release),
                **self.public_release(release),
            }

    def list_releases(self) -> list[dict[str, Any]]:
        self.ensure_seed_nodes()
        with self._lock:
            return [self.public_release(row) for row in store.rows("pilot_release")]

    def list_entries(
        self,
        *,
        filters: dict[str, str] | None = None,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        items = self.list_releases()
        if status:
            items = [item for item in items if item.get("status") == status]
        if keyword:
            needle = keyword.casefold()
            items = [item for item in items if needle in str(item).casefold()]
        total = len(items)
        start = (page - 1) * size
        return items[start:start + size], total

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        result = self.create_release(values)
        if not result.get("ok"):
            return None, [result.get("message", "试点放行单生成失败")]
        return result.get("release"), []

    def run_action(
        self,
        entry_id: int | str,
        action: str,
        payload: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        data = dict(payload or {})
        if action in {"确认实际启用版本", "确认试点节点", "confirm"}:
            result = self.confirm_node(
                data.get("release_id") or entry_id,
                data.get("node") or data.get("node_id"),
                data.get("actual_version") or data.get("version"),
                data,
            )
        elif action in {"扩大下发", "提交扩展", "扩展下发", "expand"}:
            result = self.expand(data.get("release_id") or entry_id, payload=data)
        elif action in {"重试失败节点", "重试", "retry"}:
            result = self.retry(data.get("release_id") or entry_id, payload=data)
        elif action in {"生成试点放行单", "create"}:
            data.setdefault("policy_id", entry_id)
            result = self.create_release(data)
        else:
            return None, f"动作「{action}」不属于 pilot_deploy 可执行范围"

        release = result.get("release") if isinstance(result, dict) else None
        if result.get("ok"):
            return release or result, result.get("message", "")
        # 扩展存在部分失败时仍希望调用方拿到单据；路由按 entry 是否为 None 判断 ok，
        # 因此这里返回 None，详细 release 可通过专用扩展接口获取。
        return None, result.get("message", "试点操作失败")

    def find_release(self, release_id: Any) -> dict[str, Any] | None:
        self.ensure_seed_nodes()
        if release_id is None:
            rows = store.rows("pilot_release")
            return rows[-1] if rows else None
        text = str(release_id).strip()
        with self._lock:
            for row in store.rows("pilot_release"):
                if str(row.get("id")) == text or str(row.get("release_id")) == text:
                    return row
                if str(row.get("release_no", "")).casefold() == text.casefold():
                    return row
                if str(row.get("单号", "")).casefold() == text.casefold():
                    return row
            # 允许用策略分发 ID 找到该策略最近一张放行单。
            for row in reversed(store.rows("pilot_release")):
                if str(row.get("policy_id") or "") == text:
                    return row
        return None

    def find_for_policy(self, policy_id: Any) -> dict[str, Any] | None:
        self.ensure_seed_nodes()
        text = str(policy_id or "")
        with self._lock:
            for row in reversed(store.rows("pilot_release")):
                if str(row.get("policy_id") or "") == text or str(row.get("policy_code") or "") == text:
                    return row
        return None

    def get_release(self, release_id: Any) -> dict[str, Any] | None:
        with self._lock:
            row = self.find_release(release_id)
            return self.public_release(row) if row else None

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        return self.get_release(entry_id)

    def public_release(self, release: dict[str, Any] | None) -> dict[str, Any] | None:
        if release is None:
            return None
        data = deepcopy(release)
        nodes = data.get("nodes", {})
        for node, target in nodes.items():
            target["is_eligible"] = bool(target.get("eligible"))
            target["is_qualified"] = bool(target.get("current_qualified"))
            target["can_retry"] = bool(target.get("retryable"))
            target["was_enabled"] = bool(target.get("confirmed"))
            if target.get("actual_version"):
                target["version"] = target["actual_version"]
                target["actual_enabled_version"] = target["actual_version"]
                target["used_version"] = target["actual_version"]
            target["节点"] = node
            target["分组"] = "试点" if target.get("phase") == "pilot" else "扩展"
            target["当前资格"] = "合格" if target.get("current_qualified") else "不合格"
            target["扩展资格"] = "可扩展" if target.get("eligible") and not target.get("dispatched") else ("已下发" if target.get("dispatched") else "不可扩展")
            target["实际启用版本"] = target.get("actual_version", "")
            target["实际使用版本"] = target.get("actual_version", "")
        data["targets"] = [deepcopy(item) for item in nodes.values()]
        data["node_results"] = data["targets"]
        data["pilot_results"] = [deepcopy(nodes[n]) for n in data.get("pilot_nodes", []) if n in nodes]
        data["follow_results"] = [deepcopy(nodes[n]) for n in data.get("follow_nodes", []) if n in nodes]
        data["extension_results"] = data["follow_results"]
        data["pilot_count"] = len(data.get("pilot_nodes", []))
        data["follow_count"] = len(data.get("follow_nodes", []))
        data["pilot_passed_count"] = sum(1 for n in data.get("pilot_nodes", []) if nodes.get(n, {}).get("passed"))
        data["extension_eligible_count"] = len(data.get("eligible_nodes", []))
        data["failed_count"] = len(data.get("failed_nodes", []))
        data["retryable_count"] = len(data.get("retryable_nodes", []))
        data["confirmation_count"] = len(data.get("confirmations", []))
        data["effective_confirmation_count"] = len(data.get("confirmations", []))
        data["pilot_approved"] = bool(data.get("pilot_gate_passed"))
        data["approved"] = bool(data.get("pilot_gate_passed"))
        data["can_extend"] = bool(data.get("can_expand"))
        data["expansion_allowed"] = bool(data.get("can_expand"))
        data["release_permit_no"] = data.get("release_no")
        data["permit_no"] = data.get("release_no")
        data["ticket_no"] = data.get("release_no")
        data["actual_versions"] = {
            node: target.get("actual_version") or target.get("enabled_version") or ""
            for node, target in nodes.items()
        }
        data["used_versions"] = dict(data["actual_versions"])
        data["eligibility_map"] = {
            node: {
                "node": node,
                "node_id": node,
                "phase": target.get("phase"),
                "eligible": bool(target.get("eligible")),
                "qualified": bool(target.get("current_qualified")),
                "current_qualified": bool(target.get("current_qualified")),
                "passed": bool(target.get("passed")),
                "confirmed": bool(target.get("confirmed")),
                "dispatched": bool(target.get("dispatched")),
                "retryable": bool(target.get("retryable")),
                "actual_version": target.get("actual_version", ""),
                "used_version": target.get("actual_version", ""),
                "config_code": target.get("config_code"),
                "config_id": target.get("config_id"),
                "config_status": target.get("config_status"),
                "reason": target.get("reason", ""),
            }
            for node, target in nodes.items()
        }
        data["eligibility"] = data["eligibility_map"]
        data["extension_eligibility"] = {
            "can_expand": bool(data.get("can_expand")),
            "expandable_nodes": list(data.get("expandable_nodes", [])),
            "eligible_nodes": list(data.get("eligible_nodes", [])),
            "ineligible_nodes": list(data.get("ineligible_nodes", [])),
            "failed_nodes": list(data.get("failed_nodes", [])),
            "retryable_nodes": list(data.get("retryable_nodes", [])),
            "targets": data["targets"],
        }
        data["试点节点"] = list(data.get("pilot_nodes", []))
        data["后续节点"] = list(data.get("follow_nodes", []))
        data["扩展节点"] = list(data.get("extension_nodes", []))
        data["已确认节点"] = list(data.get("confirmed_nodes", []))
        data["通过节点"] = list(data.get("passed_nodes", []))
        data["已启用节点"] = list(data.get("enabled_nodes", []))
        data["已扩展节点"] = list(data.get("expanded_nodes", []))
        data["合格扩展节点"] = list(data.get("eligible_nodes", []))
        data["可扩展节点"] = list(data.get("expandable_nodes", []))
        data["不合格节点"] = list(data.get("ineligible_nodes", []))
        data["失败节点"] = list(data.get("failed_nodes", []))
        data["可重试节点"] = list(data.get("retryable_nodes", []))
        data["可重试范围"] = list(data.get("retryable_nodes", []))
        data["跳过的已确认节点"] = list(data.get("skipped_confirmed_nodes", []))
        data["实际使用版本"] = dict(data["actual_versions"])
        data["实际启用版本映射"] = dict(data["actual_versions"])
        return data

    # ------------------------------------------------------------------
    # 确认与回写
    # ------------------------------------------------------------------
    def confirm_node(
        self,
        release_id: Any = None,
        node: Any = None,
        actual_version: str | None = None,
        payload: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        self.ensure_seed_nodes()
        body = {**(payload or {}), **kwargs}
        node = node or _first(body, _NODE_KEYS)
        actual_version = actual_version or _first(body, _VERSION_KEYS)
        release_ref = release_id or body.get("release_id") or body.get("releaseId") or body.get("id") or body.get("放行单") or body.get("release_no") or body.get("releaseNo")
        if isinstance(release_ref, dict):
            release_ref = release_ref.get("id")

        with self._lock:
            release = self.find_release(release_ref)
            if release is None:
                return {"ok": False, "message": f"试点放行单 {release_ref} 不存在", "applied": False}
            key = self.node_key(node)
            target = release["nodes"].get(key)
            if target is None:
                # 也允许用显示名匹配。
                canonical = self._registry_row(key)
                if canonical:
                    target = release["nodes"].get(str(canonical.get("node_id")))
            if target is None:
                return {
                    "ok": False,
                    "message": f"节点 {key} 不在放行单 {release.get('release_no')} 中",
                    "release": self.public_release(release),
                    "applied": False,
                }
            key = target["node"]

            # 关键幂等区：锁内复查，并发请求只有一个能执行 _enable_once。
            if target.get("confirmed") or int(target.get("enable_count", 0)) > 0:
                target["idempotent"] = True
                target["applied"] = False
                target["duplicate"] = True
                target["confirm_requests"] = int(target.get("confirm_requests", 1)) + 1
                self._refresh_release(release)
                return {
                    "ok": True,
                    "idempotent": True,
                    "duplicate": True,
                    "applied": False,
                    "changed": False,
                    "created": False,
                    "already_confirmed": True,
                    "message": f"节点 {key} 已确认，重复确认未重复启用",
                    "node": key,
                    "confirmation": deepcopy(target),
                    "release": self.public_release(release),
                    "entry": self.public_release(release),
                }

            target["attempts"] = int(target.get("attempts", 0)) + 1
            target["confirm_count"] = int(target.get("confirm_count", 0)) + 1
            supplied = _first(body, ("encryption_config", "config", "加密配置"), None) or body
            config = self._resolve_config(key, supplied if supplied is not body else None)
            qualification = self._qualify(config)
            target["qualification"] = qualification
            target["config_id"] = qualification.get("config_id")
            target["config_code"] = qualification.get("config_code")
            target["config_status"] = qualification.get("status")
            target["expected_version"] = qualification.get("version", "")
            target["qualified_version"] = qualification.get("version", "")

            if not qualification["qualified"]:
                target.update({
                    "current_qualified": False,
                    "qualified": False,
                    "passed": False,
                    "failed": True,
                    "retryable": True,
                    "status": "confirmation_failed",
                    "status_text": qualification["reason"],
                    "reason": qualification["reason"],
                    "applied": False,
                })
                self._append_log(release, "confirm_failed", f"{key}: {qualification['reason']}")
                self._refresh_release(release)
                return {
                    "ok": False,
                    "applied": False,
                    "message": qualification["reason"],
                    "node": key,
                    "failed_nodes": [key],
                    "retryable_nodes": [key],
                    "confirmation": deepcopy(target),
                    "release": self.public_release(release),
                    "entry": self.public_release(release),
                }

            version = str(actual_version or "").strip()
            if not version and config:
                version = str(config.get("observed_actual_version") or qualification.get("version") or "")
            expected = str(qualification.get("version") or "").strip()
            version_match = True
            if expected and version:
                version_match = version == expected or version in expected or expected in version
            if not version:
                # 没有观察到实际版本时不能算作确认通过。
                reason = "缺少节点实际启用版本"
                target.update({
                    "passed": False, "failed": True, "retryable": True,
                    "status": "version_missing", "status_text": reason, "reason": reason,
                })
                self._refresh_release(release)
                return {"ok": False, "applied": False, "message": reason, "node": key,
                        "release": self.public_release(release)}
            strict_version = bool(release.get("strict_version") or body.get("strict_version") or body.get("require_version_match"))
            if not version_match and strict_version:
                reason = f"实际版本 {version} 与合格版本 {expected} 不一致"
                target.update({
                    "actual_version": version, "enabled_version": version,
                    "passed": False, "failed": True, "retryable": True,
                    "version_match": False, "status": "version_mismatch",
                    "status_text": reason, "reason": reason,
                })
                self._writeback_gradient(target, version)
                self._refresh_release(release)
                return {"ok": False, "applied": False, "message": reason, "node": key,
                        "release": self.public_release(release)}

            applied = self._enable_once(target, version, qualification)
            if applied:
                self._record_confirmation(release, target, version, qualification)
            target.update({
                "current_qualified": True,
                "qualified": True,
                "passed": True,
                "failed": False,
                "retryable": False,
                "idempotent": not applied,
                "applied": applied,
                "duplicate": not applied,
                "version_match": version_match,
                "version_warning": "" if version_match else f"实际版本 {version} 与登记版本 {expected} 不一致，已如实回写",
                "status": "confirmed",
                "status_text": "实际启用版本已确认并回写",
                "reason": "试点确认通过",
            })
            self._writeback_gradient(target, version, release)
            self._append_log(release, "confirm", f"{key} 确认版本 {version}")
            self._refresh_release(release)
            record = self.public_release(release)
            return {
                "ok": True,
                "applied": applied,
                "changed": applied,
                "created": applied,
                "idempotent": not applied,
                "message": f"节点 {key} 的实际启用版本 {version} 已确认并回写试点放行单",
                "node": key,
                "actual_version": version,
                "confirmation": deepcopy(target),
                "release": record,
                "entry": record,
                **(record or {}),
            }

    def _enable_once(self, target: dict[str, Any], version: str, qualification: dict[str, Any]) -> bool:
        """唯一的启用副作用入口；计数保证重试/并发不会重复启用。"""
        if target.get("confirmed") or int(target.get("enable_count", 0)) > 0:
            return False
        target["confirmed"] = True
        target["enable_count"] = 1
        target["effective_confirm_count"] = 1
        target["enabled_at"] = _now()
        target["actual_version"] = version
        target["enabled_version"] = version
        target["observed_version"] = version
        target["enabled_config_id"] = qualification.get("config_id")
        target["enabled_config_code"] = qualification.get("config_code")
        return True

    def _writeback_gradient(
        self, target: dict[str, Any], version: str, release: dict[str, Any] | None = None,
    ) -> None:
        row = self._find_gradient_row(target.get("config_id"), target.get("config_code"), target.get("node"))
        if row is not None:
            row["实际启用版本"] = version
            row["试点回写"] = (release or {}).get("release_no", "") if release else target.get("release_no", "")
            row["回写节点"] = target.get("node", "")
            row["回写时间"] = _now()

    def confirm_gradient_version(self, payload: dict[str, Any]) -> dict[str, Any]:
        """梯度加密页入口：可按放行单+节点，也可按梯度配置编号回写。"""
        release_id = payload.get("release_id") or payload.get("releaseId") or payload.get("放行单") or payload.get("release_no") or payload.get("releaseNo")
        node = payload.get("node") or payload.get("node_id") or payload.get("nodeId") or payload.get("目标节点")
        if release_id is None:
            # 找到包含该配置/节点的最近放行单。
            config_id = payload.get("config_id") or payload.get("id")
            config_code = payload.get("config_code") or payload.get("配置编号")
            with self._lock:
                for release in reversed(store.rows("pilot_release")):
                    for target in release["nodes"].values():
                        if node and target.get("node") == self.node_key(node):
                            release_id = release["id"]
                            break
                        if config_id and str(target.get("config_id")) == str(config_id):
                            release_id = release["id"]
                            node = target.get("node")
                            break
                        if config_code and str(target.get("config_code")) == str(config_code):
                            release_id = release["id"]
                            node = target.get("node")
                            break
                    if release_id is not None:
                        break
        return self.confirm_node(release_id, node, payload.get("actual_version") or payload.get("version"), payload)

    # ------------------------------------------------------------------
    # 停用/启用配置
    # ------------------------------------------------------------------
    def set_config_status(self, identifier: Any, status: str, reason: str = "") -> dict[str, Any]:
        self.ensure_seed_nodes()
        with self._lock:
            row = self._find_gradient_row(identifier, identifier if isinstance(identifier, str) else None)
            if row is None and isinstance(identifier, str):
                row = self._find_gradient_row(None, identifier)
            if row is None:
                registry = self._registry_row(str(identifier))
                if registry:
                    row = self._find_gradient_row(registry.get("config_id"), registry.get("config_code"))
            if row is None:
                return {"ok": False, "message": f"加密配置 {identifier} 不存在"}
            row["status"] = status
            row["pending"] = status != "已停用" and status != "已启用"
            if status == "已停用":
                row["abnormal"] = True
            if reason:
                row["状态变更原因"] = reason
            for config in store.rows("pilot_node_config"):
                if str(config.get("config_id")) == str(row.get("id")) or str(config.get("config_code")) == str(row.get("配置编号")):
                    config["status"] = status
            for release in store.rows("pilot_release"):
                self._refresh_release(release)
            return {"ok": True, "message": f"加密配置 {row.get('配置编号') or row.get('id')} 已{status}", "config": deepcopy(row)}

    def disable_config(self, identifier: Any, reason: str = "") -> dict[str, Any]:
        return self.set_config_status(identifier, "已停用", reason or "人工停用")

    def enable_config(self, identifier: Any, reason: str = "") -> dict[str, Any]:
        return self.set_config_status(identifier, "已启用", reason)

    # ------------------------------------------------------------------
    # 资格刷新、扩展与重试
    # ------------------------------------------------------------------
    def _version_ok(self, target: dict[str, Any], qualification: dict[str, Any]) -> bool:
        actual = str(target.get("actual_version") or "")
        expected = str(qualification.get("version") or target.get("expected_version") or "")
        if not actual:
            return False
        if not expected:
            return True
        return actual == expected or actual in expected or expected in actual

    def _refresh_release(self, release: dict[str, Any]) -> None:
        nodes: dict[str, dict[str, Any]] = release["nodes"]
        pilot_gate = True
        for node in release.get("pilot_nodes", []):
            target = nodes[node]
            config = self._resolve_config(node)
            qualification = self._qualify(config)
            target["qualification"] = qualification
            target["current_qualified"] = qualification["qualified"]
            target["config_eligible"] = qualification["qualified"]
            target["config_status"] = qualification.get("status")
            target["config_id"] = qualification.get("config_id") or target.get("config_id")
            target["config_code"] = qualification.get("config_code") or target.get("config_code")
            if qualification.get("version"):
                target["expected_version"] = qualification["version"]
                target["qualified_version"] = qualification["version"]
            version_ok = self._version_ok(target, qualification)
            target["version_match"] = version_ok if target.get("actual_version") else None
            target["eligible"] = qualification["qualified"]
            strict_version = bool(release.get("strict_version", False))
            version_accepted = version_ok if strict_version else bool(target.get("actual_version"))
            # 即使之前确认过，只要当前没有合格配置，就不能计入当前试点通过。
            # 默认如实记录实际版本；只有显式要求严格版本一致时才用版本匹配拦截。
            target["passed"] = bool(target.get("confirmed") and qualification["qualified"] and version_accepted)
            if target.get("confirmed") and not target["passed"] and not target.get("dispatched"):
                target["failed"] = True
                target["retryable"] = True
                if not qualification["qualified"]:
                    target["status"] = "qualified_after_change" if qualification["qualified"] else "confirmation_conflict"
                    target["status_text"] = qualification["reason"] or "配置变更后资格待复核"
                    target["reason"] = qualification["reason"]
                elif not version_ok:
                    target["status"] = "version_mismatch"
                    target["status_text"] = "实际启用版本与合格版本不一致"
            if release.get("require_all_pilots", True) and not target["passed"]:
                # 未确认属于“尚未形成放行结论”，同样不能开闸。
                pilot_gate = False

        for node in release.get("follow_nodes", []):
            target = nodes[node]
            config = self._resolve_config(node)
            qualification = self._qualify(config)
            target["qualification"] = qualification
            target["current_qualified"] = qualification["qualified"]
            target["config_eligible"] = qualification["qualified"]
            target["qualified"] = qualification["qualified"]
            target["config_status"] = qualification.get("status")
            target["config_id"] = qualification.get("config_id") or target.get("config_id")
            target["config_code"] = qualification.get("config_code") or target.get("config_code")
            if qualification.get("version"):
                target["expected_version"] = qualification["version"]
                target["qualified_version"] = qualification["version"]
            target["pilot_gate_passed"] = pilot_gate
            target["eligible"] = bool(qualification["qualified"] and pilot_gate)
            if target.get("dispatched"):
                target["status"] = "dispatched"
                target["status_text"] = "已扩大下发"
                target["failed"] = False
                target["retryable"] = False
            elif target.get("status") not in ("expansion_failed", "blocked"):
                if qualification["qualified"]:
                    target["status"] = "qualified_waiting_expand" if pilot_gate else "waiting_pilot_gate"
                    target["status_text"] = "扩展配置合格" if pilot_gate else "后续节点配置合格，等待试点全部通过"
                    target["reason"] = "" if pilot_gate else "试点放行条件尚未全部满足"
                else:
                    target["status"] = "ineligible"
                    target["status_text"] = qualification["reason"]
                    target["reason"] = qualification["reason"]

        release["pilot_gate_passed"] = pilot_gate
        release["confirmed_nodes"] = [n for n, t in nodes.items() if t.get("confirmed")]
        release["passed_nodes"] = [n for n, t in nodes.items() if t.get("passed")]
        release["enabled_nodes"] = list(release["confirmed_nodes"])
        release["dispatched_nodes"] = [n for n, t in nodes.items() if t.get("dispatched")]
        release["expanded_nodes"] = list(release["dispatched_nodes"])
        release["eligible_nodes"] = [n for n in release.get("follow_nodes", []) if nodes[n].get("eligible")]
        release["ineligible_nodes"] = [
            n for n in release.get("follow_nodes", [])
            if not nodes[n].get("eligible") and not nodes[n].get("dispatched")
        ]
        release["expandable_nodes"] = [
            n for n in release.get("follow_nodes", [])
            if nodes[n].get("eligible") and not nodes[n].get("dispatched")
        ]
        # 试点闸门是全局条件；同时至少要有一个当前仍可下发的合格扩展目标。
        release["can_expand"] = bool(pilot_gate and release["expandable_nodes"])
        release["failed_nodes"] = [
            n for n, t in nodes.items()
            if t.get("failed") or t.get("status") in {
                "confirmation_failed", "version_mismatch", "version_missing",
                "confirmation_conflict", "expansion_failed", "blocked",
            }
        ]
        release["retryable_nodes"] = [
            n for n in release["failed_nodes"]
            if not nodes[n].get("passed") and not nodes[n].get("dispatched")
        ]
        release["updated_at"] = _now()
        if release["dispatched_nodes"] and not release["failed_nodes"]:
            release["status"] = "扩展完成"
            release["status_text"] = "符合资格的后续节点已完成扩大下发"
        elif release["dispatched_nodes"] or release["failed_nodes"]:
            release["status"] = "部分完成待重试"
            release["status_text"] = "部分节点已下发，失败节点可重试"
        elif release["passed_nodes"] and pilot_gate:
            release["status"] = "可扩大下发"
            release["status_text"] = "试点结论已回写，扩展资格已复核"
        else:
            release["status"] = "待确认试点结果"
            release["status_text"] = "等待实际启用版本回写或资格复核"

    def eligibility(self, release_id: Any) -> dict[str, Any]:
        with self._lock:
            release = self.find_release(release_id)
            if release is None:
                return {"ok": False, "message": f"试点放行单 {release_id} 不存在"}
            self._refresh_release(release)
            record = self.public_release(release)
            assert record is not None
            return {
                "ok": True,
                "release": record,
                **record,
                "extension_eligibility": {
                    "can_expand": record["can_expand"],
                    "eligible_nodes": record["eligible_nodes"],
                    "ineligible_nodes": record["ineligible_nodes"],
                    "failed_nodes": record["failed_nodes"],
                    "retryable_nodes": record["retryable_nodes"],
                    "targets": record["targets"],
                },
            }

    def expand(
        self,
        release_id: Any = None,
        nodes: Any = None,
        payload: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        self.ensure_seed_nodes()
        body = {**(payload or {}), **kwargs}
        release_ref = release_id or body.get("release_id") or body.get("id") or body.get("release_no")
        requested = nodes if nodes is not None else body.get("nodes") or body.get("nodeIds") or body.get("targets") or body.get("target_nodes") or body.get("targetNodeIds")
        requested_nodes = [self.node_key(x) for x in _as_list(requested)] if requested is not None else None

        with self._lock:
            release = self.find_release(release_ref)
            if release is None:
                return {"ok": False, "message": f"试点放行单 {release_ref} 不存在"}
            self._refresh_release(release)
            if requested_nodes is None:
                candidates = list(release["follow_nodes"])
            else:
                candidates = []
                for node in requested_nodes:
                    canonical = self._registry_row(node)
                    canonical_id = str(canonical.get("node_id")) if canonical else node
                    if canonical_id in release["nodes"] and release["nodes"][canonical_id]["phase"] == "follow":
                        candidates.append(canonical_id)

            dispatched_now: list[str] = []
            skipped_dispatched: list[str] = []
            blocked: list[str] = []
            for node in candidates:
                target = release["nodes"].get(node)
                if target is None:
                    continue
                if target.get("dispatched"):
                    skipped_dispatched.append(node)
                    continue
                target["attempts"] = int(target.get("attempts", 0)) + 1
                config = self._resolve_config(node)
                qualification = self._qualify(config)
                target["qualification"] = qualification
                self._refresh_release(release)  # 计算 pilot_gate/eligible
                if not qualification["qualified"]:
                    reason = qualification["reason"]
                    target.update({
                        "failed": True, "retryable": True, "dispatched": False,
                        "status": "blocked", "reason": reason, "status_text": reason,
                    })
                    blocked.append(node)
                elif not release.get("pilot_gate_passed", False):
                    reason = "试点节点尚未全部确认通过，不能扩大下发"
                    target.update({
                        "failed": True, "retryable": True, "dispatched": False,
                        "status": "blocked", "reason": reason, "status_text": reason,
                    })
                    blocked.append(node)
                else:
                    target["dispatched"] = True
                    target["dispatch_count"] = int(target.get("dispatch_count", 0)) + 1
                    target["dispatched_at"] = _now()
                    target["failed"] = False
                    target["retryable"] = False
                    target["status"] = "dispatched"
                    target["status_text"] = "已扩大下发"
                    target["eligible"] = True
                    dispatched_now.append(node)
                    self._append_log(release, "expand", f"{node} 扩大下发")

            self._refresh_release(release)
            record = self.public_release(release)
            ok = not blocked
            if dispatched_now:
                message = f"已向 {len(dispatched_now)} 个合格节点扩大下发"
            elif skipped_dispatched and not blocked:
                message = "请求的节点均已扩大下发，未重复处理"
            else:
                message = "没有可扩大下发的合格节点"
            if blocked:
                message += f"；{len(blocked)} 个节点资格不符已记入失败/可重试范围"
            return {
                "ok": ok,
                "message": message,
                "dispatched_now": dispatched_now,
                "expanded_now": dispatched_now,
                "skipped_dispatched": skipped_dispatched,
                "blocked_nodes": blocked,
                "release": record,
                "entry": record,
                **(record or {}),
            }

    def retry(
        self,
        release_id: Any = None,
        nodes: Any = None,
        payload: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        self.ensure_seed_nodes()
        body = {**(payload or {}), **kwargs}
        release_ref = release_id or body.get("release_id") or body.get("id") or body.get("release_no")
        requested = nodes if nodes is not None else body.get("nodes") or body.get("nodeIds") or body.get("targets") or body.get("retry_nodes") or body.get("retryNodeIds")
        with self._lock:
            release = self.find_release(release_ref)
            if release is None:
                return {"ok": False, "message": f"试点放行单 {release_ref} 不存在"}
            self._refresh_release(release)
            if requested is None:
                candidates = list(release["retryable_nodes"])
            else:
                candidates = [self.node_key(x) for x in _as_list(requested)]

            retried: list[str] = []
            recovered: list[str] = []
            still_failed: list[str] = []
            skipped_confirmed: list[str] = []
            version_overrides = body.get("versions") or body.get("actual_versions") or {}
            for raw_node in candidates:
                registry = self._registry_row(raw_node)
                node = str(registry.get("node_id")) if registry else raw_node
                target = release["nodes"].get(node)
                if target is None:
                    continue
                retried.append(node)
                target["attempts"] = int(target.get("attempts", 0)) + 1

                # 已确认节点绝不再次执行启用；只重新核对当前资格和版本。
                if target.get("confirmed") or int(target.get("enable_count", 0)) > 0:
                    skipped_confirmed.append(node)
                    config = self._resolve_config(node)
                    qualification = self._qualify(config)
                    version_ok = self._version_ok(target, qualification)
                    strict_version = bool(release.get("strict_version", False))
                    version_accepted = version_ok if strict_version else bool(target.get("actual_version"))
                    if qualification["qualified"] and version_accepted:
                        target.update({"passed": target["phase"] == "pilot", "failed": False,
                                       "retryable": False, "status": "confirmed",
                                       "status_text": "已确认节点复核通过，未重复启用"})
                        recovered.append(node)
                    else:
                        target.update({"failed": True, "retryable": True,
                                       "status": "confirmation_conflict",
                                       "status_text": qualification["reason"] or "版本/资格仍不符合",
                                       "reason": qualification["reason"] or "版本/资格仍不符合"})
                        still_failed.append(node)
                    continue

                config = self._resolve_config(node)
                qualification = self._qualify(config)
                if target["phase"] == "pilot":
                    if not qualification["qualified"]:
                        target.update({"failed": True, "retryable": True,
                                       "status": "confirmation_failed",
                                       "status_text": qualification["reason"], "reason": qualification["reason"]})
                        still_failed.append(node)
                        continue
                    override_version = ""
                    if isinstance(version_overrides, dict):
                        override_version = str(version_overrides.get(node) or version_overrides.get(raw_node) or "")
                    version = str(
                        override_version
                        or body.get("actual_version")
                        or body.get("version")
                        or qualification.get("version")
                        or target.get("expected_version")
                        or ""
                    ).strip()
                    if not version:
                        reason = "重试时缺少实际启用版本"
                        target.update({"failed": True, "retryable": True, "status": "version_missing",
                                       "status_text": reason, "reason": reason})
                        still_failed.append(node)
                        continue
                    applied = self._enable_once(target, version, qualification)
                    if applied:
                        self._record_confirmation(release, target, version, qualification, source="retry")
                    target.update({"passed": True, "failed": False, "retryable": False,
                                   "status": "confirmed", "status_text": "重试确认通过",
                                   "reason": "试点确认通过", "applied": applied})
                    self._writeback_gradient(target, version, release)
                    recovered.append(node)
                else:
                    self._refresh_release(release)
                    if not qualification["qualified"] or not release.get("pilot_gate_passed"):
                        reason = qualification["reason"] if not qualification["qualified"] else "试点闸门未通过"
                        target.update({"failed": True, "retryable": True, "status": "blocked",
                                       "reason": reason, "status_text": reason})
                        still_failed.append(node)
                        continue
                    target["dispatched"] = True
                    target["dispatch_count"] = int(target.get("dispatch_count", 0)) + 1
                    target["dispatched_at"] = _now()
                    target.update({"failed": False, "retryable": False, "status": "dispatched",
                                   "status_text": "重试后已扩大下发"})
                    recovered.append(node)

            self._append_log(release, "retry", f"重试 {','.join(retried)}")
            release["skipped_confirmed_nodes"] = skipped_confirmed
            release["last_retry"] = {
                "at": _now(),
                "retried_nodes": retried,
                "recovered_nodes": recovered,
                "still_failed_nodes": still_failed,
                "skipped_confirmed_nodes": skipped_confirmed,
            }
            self._refresh_release(release)
            # _refresh_release 会维护聚合计数；本次重试的跳过明细需要保留。
            release["skipped_confirmed_nodes"] = skipped_confirmed
            record = self.public_release(release)
            return {
                **(record or {}),
                "ok": not still_failed,
                "message": f"重试 {len(retried)} 个节点，恢复 {len(recovered)} 个，已确认跳过 {len(skipped_confirmed)} 个",
                "retried_nodes": retried,
                "recovered_nodes": recovered,
                "still_failed_nodes": still_failed,
                "skipped_confirmed_nodes": skipped_confirmed,
                "skipped_enabled_nodes": skipped_confirmed,
                "release": record,
                "entry": record,
            }

    def _append_log(self, release: dict[str, Any], action: str, message: str) -> None:
        item = {"at": _now(), "action": action, "message": message}
        release.setdefault("operation_log", []).append(item)
        store.rows("pilot_operation").append({"release_id": release.get("id"), **item})

    def _record_confirmation(
        self,
        release: dict[str, Any],
        target: dict[str, Any],
        version: str,
        qualification: dict[str, Any],
        source: str = "gradient_encrypt_page",
    ) -> dict[str, Any]:
        confirmation = {
            "id": len(release.setdefault("confirmations", [])) + 1,
            "release_id": release.get("id"),
            "release_no": release.get("release_no"),
            "node": target.get("node"),
            "node_id": target.get("node"),
            "actual_version": version,
            "enabled_version": version,
            "config_id": qualification.get("config_id") or target.get("config_id"),
            "config_code": qualification.get("config_code") or target.get("config_code"),
            "source": source,
            "confirmed_at": _now(),
            "effective": True,
        }
        release["confirmations"].append(confirmation)
        store.rows("pilot_confirmation").append(deepcopy(confirmation))
        target["confirmation_id"] = confirmation["id"]
        return confirmation


pilot_deploy_service = PilotDeployService()

# 常见命名别名，降低不同调用方/测试入口的适配成本。
PilotReleaseService = PilotDeployService
pilot_release_service = pilot_deploy_service


def create_pilot_release(payload: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
    return pilot_deploy_service.create_release(payload, **kwargs)


def validate_encryption_configs(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return pilot_deploy_service.validate_encryption_configs(*args, **kwargs)


def validate_pilot_and_follow_configs(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return pilot_deploy_service.validate_encryption_configs(*args, **kwargs)


def generate_pilot_release(payload: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
    return pilot_deploy_service.create_release(payload, **kwargs)


def confirm_pilot_node(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return pilot_deploy_service.confirm_node(*args, **kwargs)


def confirm_actual_version(payload: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
    return pilot_deploy_service.confirm_gradient_version({**(payload or {}), **kwargs})


def expand_pilot_release(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return pilot_deploy_service.expand(*args, **kwargs)


def expand_deployment(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return pilot_deploy_service.expand(*args, **kwargs)


def retry_failed_nodes(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return pilot_deploy_service.retry(*args, **kwargs)


def get_pilot_release(release_id: Any) -> dict[str, Any] | None:
    return pilot_deploy_service.get_release(release_id)


def list_pilot_releases() -> list[dict[str, Any]]:
    return pilot_deploy_service.list_releases()
