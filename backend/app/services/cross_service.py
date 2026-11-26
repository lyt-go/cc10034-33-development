"""跨模块数据流服务：提供业务Service之间的关联查询和联动操作。

不改变各Service已有的CRUD/状态流转能力，仅在需要跨模块消费时通过本模块完成。
"""
from __future__ import annotations

from typing import Any

from app.store import store


def find_rows(module: str, *, status: str | None = None) -> list[dict[str, Any]]:
    """读取指定模块的全部行，可按状态筛选。"""
    rows = store.rows(module)
    if status:
        return [r for r in rows if r.get("status") == status]
    return list(rows)


def find_by_field(module: str, field: str, value: str) -> list[dict[str, Any]]:
    """按字段值匹配模块行，用于跨模块关联。"""
    rows = store.rows(module)
    return [r for r in rows if str(r.get(field, "")).casefold() == value.casefold()]


# ——————————— 跨模块联动方法 ———————————


def mask_rules_for_classify(classify_tag_id: int) -> list[dict[str, Any]]:
    """给定一个分级标签，返回适用于该标签的生效脱敏规则。"""
    row = store.find("classify_tag", classify_tag_id)
    if not row:
        return []
    requirement = str(row.get("脱敏要求", "")).casefold()
    rules = store.rows("mask_rule")
    results: list[dict[str, Any]] = []
    for r in rules:
        if r.get("status") == "已生效":
            results.append(r)
    return results


def noise_engine_for_budget(privacy_budget_id: int) -> list[dict[str, Any]]:
    """给定一个隐私预算，返回匹配的已生效噪声配置。"""
    row = store.find("privacy_budget", privacy_budget_id)
    if not row:
        return []
    eps = row.get("总预算Epsilon", "")
    noises = store.rows("noise_engine")
    results: list[dict[str, Any]] = []
    for n in noises:
        if n.get("status") == "已生效":
            results.append(n)
    return results


def budget_for_differential_query(privacy_budget_id: int) -> dict[str, Any] | None:
    """给定差分查询关联的预算ID，返回剩余预算信息。"""
    row = store.find("privacy_budget", privacy_budget_id)
    if not row:
        return None
    return {
        "budget_id": row.get("id"),
        "total": row.get("总预算Epsilon"),
        "consumed": row.get("已消耗Epsilon"),
        "status": row.get("status"),
        "reset_time": row.get("重置时间"),
    }


def gradient_config_for_secure_agg(secure_agg_id: int) -> list[dict[str, Any]]:
    """给定安全聚合任务，返回已启用的梯度加密配置。"""
    row = store.find("secure_agg", secure_agg_id)
    if not row:
        return []
    configs = store.rows("gradient_encrypt")
    results: list[dict[str, Any]] = []
    for c in configs:
        if c.get("status") in ("已启用", "待验证"):
            results.append(c)
    return results


def anomaly_rules_for_audit(access_audit_id: int) -> list[dict[str, Any]]:
    """给定访问审计记录，返回匹配的异常检测规则。"""
    row = store.find("access_audit", access_audit_id)
    if not row:
        return []
    level = str(row.get("敏感等级", "")).casefold()
    rules = store.rows("anomaly_detect")
    results: list[dict[str, Any]] = []
    for r in rules:
        if r.get("status") in ("已启用", "待验证"):
            results.append(r)
    return results


def consent_for_grant(grant_approval_id: int) -> dict[str, Any] | None:
    """给定授权申请，检查关联的数据主体是否已有有效同意记录。"""
    row = store.find("grant_approval", grant_approval_id)
    if not row:
        return None
    applicant = str(row.get("申请人", ""))
    consents = store.rows("consent_registry")
    for c in consents:
        if str(c.get("数据主体", "")).casefold().find(applicant.casefold()) >= 0 and c.get("status") == "已同意":
            return c
    return None


def k_anonymity_for_pseudonym(pseudonym_id: int) -> list[dict[str, Any]]:
    """给定假名映射，返回相关的K匿名检查结果。"""
    row = store.find("pseudonym", pseudonym_id)
    if not row:
        return []
    checks = store.rows("k_anonymity")
    results: list[dict[str, Any]] = []
    for c in checks:
        if c.get("status") in ("已通过", "未通过"):
            results.append(c)
    return results


def risk_scan_for_watermark(watermark_id: int) -> list[dict[str, Any]]:
    """给定水印记录，返回关联的风险扫描结果。"""
    row = store.find("watermark", watermark_id)
    if not row:
        return []
    scans = store.rows("risk_scan")
    results: list[dict[str, Any]] = []
    for s in scans:
        if s.get("status") in ("已完成", "扫描中"):
            results.append(s)
    return results


def classify_tags_for_deploy(deploy_policy_id: int) -> list[dict[str, Any]]:
    """给定策略分发记录，返回适用的分级标签。"""
    row = store.find("deploy_policy", deploy_policy_id)
    if not row:
        return []
    tags = store.rows("classify_tag")
    results: list[dict[str, Any]] = []
    for t in tags:
        if t.get("status") in ("已分级", "需重审"):
            results.append(t)
    return results


def gradient_config_for_federated(federated_train_id: int) -> list[dict[str, Any]]:
    """给定联邦训练任务，返回关联的梯度加密配置。"""
    row = store.find("federated_train", federated_train_id)
    if not row:
        return []
    configs = store.rows("gradient_encrypt")
    results: list[dict[str, Any]] = []
    for c in configs:
        if c.get("status") in ("已启用", "待验证"):
            results.append(c)
    return results


# ——————————— 汇总快照 ———————————


def cross_module_summary() -> dict[str, Any]:
    """生成跨模块关联快照，用于容量展示。"""
    pairs = [
        ("mask_rule+classify_tag", len(mask_rules_for_classify(2))),
        ("privacy_budget+noise_engine", len(noise_engine_for_budget(1))),
        ("differential_sql+budget", bool(budget_for_differential_query(1))),
        ("secure_agg+gradient_encrypt", len(gradient_config_for_secure_agg(1))),
        ("access_audit+anomaly_detect", len(anomaly_rules_for_audit(2))),
        ("grant_approval+consent_registry", bool(consent_for_grant(2))),
        ("pseudonym+k_anonymity", len(k_anonymity_for_pseudonym(1))),
        ("watermark+risk_scan", len(risk_scan_for_watermark(2))),
        ("deploy_policy+classify_tag", len(classify_tags_for_deploy(2))),
        ("federated_train+gradient_encrypt", len(gradient_config_for_federated(2))),
    ]
    total = sum(1 for _, count in pairs if count)
    return {"pairs": [{"key": k, "linked": v} for k, v in pairs], "linked_count": total}

# ——————————— 试点下发跨模块流程兼容导出 ———————————
# 流程实现集中在 pilot_deploy 服务；这里保留 cross_service 入口，贴合既有跨模块调用习惯。
from app.services.pilot_deploy import (  # noqa: E402
    confirm_actual_version,
    confirm_pilot_node,
    create_pilot_release,
    expand_deployment,
    expand_pilot_release,
    generate_pilot_release,
    get_pilot_release,
    list_pilot_releases,
    pilot_deploy_service,
    retry_failed_nodes,
    validate_encryption_configs,
)


def confirm_gradient_version_for_pilot(payload: dict):
    return confirm_actual_version(payload)


def pilot_extension_eligibility(release_id):
    return pilot_deploy_service.eligibility(release_id)


def disable_gradient_config(identifier, reason: str = ""):
    return pilot_deploy_service.disable_config(identifier, reason)
