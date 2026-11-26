"""试点下发 HTTP 接口。

为兼容不同调用习惯，同一组领域操作暴露 pilot-deploy / pilot_deploy /
pilot / deploy_policy 下的多组路径；业务规则只在 PilotDeployService 中。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException

from app.services.pilot_deploy import pilot_deploy_service

router = APIRouter(prefix="/api", tags=["试点下发"])

CREATE_PATHS = (
    "/pilot-deploy/releases",
    "/pilot_deploy/releases",
    "/pilot/releases",
    "/pilot/release",
    "/pilot/create",
    "/pilot-deploy/create",
    "/pilot_deploy/create",
    "/pilot-release",
    "/pilot-releases",
    "/deploy_policy/pilot-releases",
    "/deploy_policy/pilot_releases",
    "/deploy_policy/pilot-release",
    "/deploy_policy/pilot_release",
    "/deploy_policy/pilot",
    "/deploy_policy/pilot/create",
)
LIST_PATHS = (
    "/pilot-deploy/releases/list",
    "/pilot_deploy/releases/list",
    "/pilot/releases/list",
    "/deploy_policy/pilot-releases/list",
)
DETAIL_PATHS = (
    "/pilot-deploy/releases/{release_id}",
    "/pilot_deploy/releases/{release_id}",
    "/pilot/releases/{release_id}",
    "/pilot-release/{release_id}",
    "/deploy_policy/pilot-releases/{release_id}",
    "/deploy_policy/pilot_releases/{release_id}",
    "/deploy_policy/pilot-release/{release_id}",
    "/deploy_policy/pilot_release/{release_id}",
    "/deploy_policy/pilot/{release_id}",
)
CONFIRM_PATHS = (
    "/pilot-deploy/releases/{release_id}/confirm",
    "/pilot-deploy/releases/{release_id}/confirm-node",
    "/pilot_deploy/releases/{release_id}/confirm",
    "/pilot/releases/{release_id}/confirm",
    "/deploy_policy/pilot-releases/{release_id}/confirm",
    "/deploy_policy/pilot_releases/{release_id}/confirm",
    "/deploy_policy/pilot-release/{release_id}/confirm",
    "/deploy_policy/pilot_release/{release_id}/confirm",
    "/deploy_policy/pilot/{release_id}/confirm",
    "/pilot-deploy/confirm",
    "/pilot_deploy/confirm",
    "/pilot/confirm",
    "/deploy_policy/pilot/confirm",
)
CONFIRM_NODE_PATHS = (
    "/pilot-deploy/releases/{release_id}/nodes/{node}/confirm",
    "/pilot_deploy/releases/{release_id}/node/{node}/confirm",
    "/pilot-deploy/confirm/{release_id}/{node}",
    "/pilot_deploy/confirm/{release_id}/{node}",
    "/pilot/releases/{release_id}/nodes/{node}/confirm",
    "/pilot/confirm/{release_id}/{node}",
    "/deploy_policy/pilot/{release_id}/nodes/{node}/confirm",
)
EXPAND_PATHS = (
    "/pilot-deploy/releases/{release_id}/expand",
    "/pilot-deploy/releases/{release_id}/extension",
    "/pilot-deploy/releases/{release_id}/expand-extension",
    "/pilot_deploy/releases/{release_id}/submit-extension",
    "/pilot/releases/{release_id}/expand",
    "/deploy_policy/pilot-releases/{release_id}/expand",
    "/deploy_policy/pilot_releases/{release_id}/expand",
    "/deploy_policy/pilot-release/{release_id}/expand",
    "/deploy_policy/pilot_release/{release_id}/expand",
    "/deploy_policy/pilot/{release_id}/expand",
    "/pilot-deploy/expand/{release_id}",
    "/pilot_deploy/expand/{release_id}",
    "/pilot-deploy/expand",
    "/pilot_deploy/expand",
    "/pilot/expand",
    "/deploy_policy/pilot/expand",
)
RETRY_PATHS = (
    "/pilot-deploy/releases/{release_id}/retry",
    "/pilot-deploy/releases/{release_id}/retry-failed",
    "/pilot/releases/{release_id}/retry",
    "/deploy_policy/pilot-releases/{release_id}/retry",
    "/deploy_policy/pilot_releases/{release_id}/retry",
    "/deploy_policy/pilot-release/{release_id}/retry",
    "/deploy_policy/pilot_release/{release_id}/retry",
    "/deploy_policy/pilot/{release_id}/retry",
    "/pilot-deploy/retry/{release_id}",
    "/pilot_deploy/retry/{release_id}",
    "/pilot-deploy/retry",
    "/pilot_deploy/retry",
    "/pilot/retry",
    "/deploy_policy/pilot/retry",
)
ELIGIBILITY_PATHS = (
    "/pilot-deploy/releases/{release_id}/eligibility",
    "/pilot-deploy/releases/{release_id}/extension/eligibility",
    "/pilot/releases/{release_id}/eligibility",
    "/deploy_policy/pilot/{release_id}/eligibility",
)


def _body(payload: dict[str, Any] | None) -> dict[str, Any]:
    return payload if isinstance(payload, dict) else {}


@router.post("/pilot-deploy/validate")
@router.post("/pilot_deploy/validate")
@router.post("/pilot/validate")
@router.post("/deploy_policy/pilot/validate")
def validate_configs(payload: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
    data = _body(payload)
    return pilot_deploy_service.validate_encryption_configs(payload=data)


for _path in CREATE_PATHS:
    @router.post(_path, name=f"create_pilot_{_path}")
    def create_release(payload: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
        return pilot_deploy_service.create_release(_body(payload))


for _path in LIST_PATHS:
    @router.get(_path, name=f"list_pilot_{_path}")
    def list_releases() -> dict[str, Any]:
        items = pilot_deploy_service.list_releases()
        return {"ok": True, "items": items, "total": len(items), "releases": items}


@router.get("/pilot-deploy/releases")
@router.get("/pilot_deploy/releases")
@router.get("/pilot/releases")
def list_release_root() -> dict[str, Any]:
    items = pilot_deploy_service.list_releases()
    return {"ok": True, "items": items, "total": len(items), "releases": items}


for _path in DETAIL_PATHS:
    @router.get(_path, name=f"detail_pilot_{_path}")
    def get_release(release_id: str) -> dict[str, Any]:
        release = pilot_deploy_service.get_release(release_id)
        if release is None:
            raise HTTPException(status_code=404, detail=f"试点放行单 {release_id} 不存在")
        return {"ok": True, "release": release, "entry": release, **release}


for _path in CONFIRM_PATHS:
    @router.post(_path, name=f"confirm_pilot_{_path}")
    def confirm_release(
        release_id: str | None = None,
        payload: dict[str, Any] | None = Body(default=None),
    ) -> dict[str, Any]:
        data = _body(payload)
        rid = release_id or data.get("release_id") or data.get("id") or data.get("release_no")
        return pilot_deploy_service.confirm_node(rid, payload=data)


for _path in CONFIRM_NODE_PATHS:
    @router.post(_path, name=f"confirm_pilot_node_{_path}")
    def confirm_named_node(
        release_id: str,
        node: str,
        payload: dict[str, Any] | None = Body(default=None),
    ) -> dict[str, Any]:
        return pilot_deploy_service.confirm_node(release_id, node, payload=_body(payload))


for _path in EXPAND_PATHS:
    @router.post(_path, name=f"expand_pilot_{_path}")
    def expand_release(
        release_id: str | None = None,
        payload: dict[str, Any] | None = Body(default=None),
    ) -> dict[str, Any]:
        data = _body(payload)
        rid = release_id or data.get("release_id") or data.get("id") or data.get("release_no")
        return pilot_deploy_service.expand(rid, payload=data)


for _path in RETRY_PATHS:
    @router.post(_path, name=f"retry_pilot_{_path}")
    def retry_release(
        release_id: str | None = None,
        payload: dict[str, Any] | None = Body(default=None),
    ) -> dict[str, Any]:
        data = _body(payload)
        rid = release_id or data.get("release_id") or data.get("id") or data.get("release_no")
        return pilot_deploy_service.retry(rid, payload=data)


for _path in ELIGIBILITY_PATHS:
    @router.get(_path, name=f"eligibility_pilot_{_path}")
    def eligibility_release(release_id: str) -> dict[str, Any]:
        return pilot_deploy_service.eligibility(release_id)


# ----------------------------------------------------------------------
# 节点配置与梯度加密页回写入口
# ----------------------------------------------------------------------
@router.post("/pilot-deploy/reset")
@router.post("/pilot_deploy/reset")
@router.post("/pilot/reset")
def reset_pilot_state() -> dict[str, Any]:
    pilot_deploy_service.reset()
    return {"ok": True, "message": "试点演示数据已重置"}


@router.get("/pilot-deploy/nodes")
@router.get("/pilot_deploy/nodes")
@router.get("/pilot/nodes")
def list_node_configs() -> dict[str, Any]:
    items = pilot_deploy_service.list_node_configs()
    return {"ok": True, "items": items, "nodes": items, "total": len(items)}


@router.post("/pilot-deploy/nodes/config")
@router.post("/pilot_deploy/nodes/config")
@router.post("/pilot/nodes/config")
def upsert_node_config(payload: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
    return pilot_deploy_service.upsert_node_config(_body(payload))


@router.post("/gradient_encrypt/confirm")
@router.post("/gradient-encrypt/confirm")
def confirm_gradient_actual_version_alias(payload: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
    return pilot_deploy_service.confirm_gradient_version(_body(payload))


@router.post("/gradient_encrypt/confirm-version")
@router.post("/gradient-encrypt/confirm-version")
@router.post("/gradient_encrypt/confirm_actual_version")
def confirm_gradient_version(payload: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
    return pilot_deploy_service.confirm_gradient_version(_body(payload))


@router.post("/gradient_encrypt/{config_id}/confirm-version")
@router.post("/gradient_encrypt/{config_id}/confirm_version")
def confirm_gradient_config_version(
    config_id: str,
    payload: dict[str, Any] | None = Body(default=None),
) -> dict[str, Any]:
    data = _body(payload)
    data.setdefault("config_id", config_id)
    return pilot_deploy_service.confirm_gradient_version(data)


@router.post("/gradient_encrypt/{config_id}/disable")
def disable_gradient_config(
    config_id: str,
    payload: dict[str, Any] | None = Body(default=None),
) -> dict[str, Any]:
    return pilot_deploy_service.disable_config(config_id, _body(payload).get("reason", ""))


@router.post("/gradient_encrypt/{config_id}/enable")
def enable_gradient_config(config_id: str) -> dict[str, Any]:
    return pilot_deploy_service.enable_config(config_id)
