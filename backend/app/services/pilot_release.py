"""试点放行单服务的命名兼容入口。"""
from __future__ import annotations

from app.services.pilot_deploy import (
    PilotDeployService,
    PilotReleaseService,
    confirm_actual_version,
    confirm_pilot_node,
    create_pilot_release,
    expand_deployment,
    expand_pilot_release,
    generate_pilot_release,
    get_pilot_release,
    list_pilot_releases,
    pilot_release_service,
    retry_failed_nodes,
    validate_encryption_configs,
    validate_pilot_and_follow_configs,
)

__all__ = [
    "PilotDeployService",
    "PilotReleaseService",
    "pilot_release_service",
    "create_pilot_release",
    "generate_pilot_release",
    "confirm_pilot_node",
    "confirm_actual_version",
    "expand_pilot_release",
    "expand_deployment",
    "retry_failed_nodes",
    "get_pilot_release",
    "list_pilot_releases",
    "validate_encryption_configs",
    "validate_pilot_and_follow_configs",
]
