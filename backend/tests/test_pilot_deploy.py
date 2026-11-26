"""试点放行、并发确认、停用冲突和重试边界测试。"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.services.pilot_deploy import PilotDeployService


@pytest.fixture(autouse=True)
def reset_pilot_global():
    PilotDeployService().reset()
    yield
    PilotDeployService().reset()


@pytest.fixture()
def pilot():
    service = PilotDeployService()
    service.reset()
    return service


def test_unqualified_node_is_not_counted_as_pilot_pass(pilot: PilotDeployService):
    result = pilot.create_release({
        "pilot_nodes": [
            {"node": "node-1"},
            {"node": "node-bad", "config": {"config_code": "BAD", "status": "草稿", "version": "v0"}},
        ],
        "follow_nodes": ["node-3"],
    })
    assert result["ok"] is True
    release = result["release"]
    assert release["pilot_validation"]["qualified_nodes"] == ["node-1"]
    assert release["pilot_validation"]["unqualified_nodes"] == ["node-bad"]

    failed = pilot.confirm_node(release["id"], "node-bad", "v0")
    assert failed["ok"] is False
    latest = pilot.get_release(release["id"])
    assert latest["pilot_passed_count"] == 0
    assert "node-bad" in latest["failed_nodes"]


def test_concurrent_confirmation_of_same_node_enables_once(pilot: PilotDeployService):
    created = pilot.create_release({"pilot_nodes": ["node-1"], "follow_nodes": []})
    rid = created["id"]
    barrier = threading.Barrier(16)

    def confirm():
        barrier.wait()
        return pilot.confirm_node(rid, "node-1", "v2.4.1")

    with ThreadPoolExecutor(max_workers=16) as pool:
        responses = list(pool.map(lambda _: confirm(), range(16)))

    assert sum(1 for item in responses if item.get("ok")) == 16
    assert sum(1 for item in responses if item.get("applied")) == 1
    assert sum(1 for item in responses if item.get("idempotent")) == 15
    target = pilot.get_release(rid)["targets"][0]
    assert target["confirmed"] is True
    assert target["enable_count"] == 1
    assert target["actual_version"] == "v2.4.1"


def test_two_pilots_one_extension_with_interleaved_disable_and_retry(pilot: PilotDeployService):
    created = pilot.create_release({
        "pilot_nodes": ["node-1", "node-2"],
        "follow_nodes": ["node-3"],
    })
    rid = created["id"]

    first = pilot.confirm_node(rid, "node-1", "v2.4.1")
    assert first["ok"] is True and first["applied"] is True

    # 第二个试点确认前，其配置被停用：确认必须失败，不能计入通过。
    disabled = pilot.disable_config("GRAD-NODE-0002")
    assert disabled["ok"] is True
    second = pilot.confirm_node(rid, "node-2", "v2.4.1")
    assert second["ok"] is False

    blocked_expand = pilot.expand(rid)
    release = blocked_expand["release"]
    assert release["pilot_gate_passed"] is False
    assert "node-2" in release["failed_nodes"]
    assert "node-3" in release["ineligible_nodes"]
    node3 = release["eligibility_map"]["node-3"]
    assert node3["qualified"] is True
    assert node3["eligible"] is False  # 试点闸门未通过

    # 恢复配置后重试 node-2；这是它第一次成功启用。
    assert pilot.enable_config("GRAD-NODE-0002")["ok"]
    retry_pilot = pilot.retry(rid, ["node-2"])
    assert "node-2" in retry_pilot["recovered_nodes"]
    assert retry_pilot["release"]["eligibility_map"]["node-2"]["passed"] is True

    expanded = pilot.expand(rid)
    assert "node-3" in expanded["dispatched_now"]
    assert expanded["release"]["eligible_nodes"] == ["node-3"]

    # 显式重试全部节点时，已确认的两个试点只能被复核，不能再次启用。
    retry_all = pilot.retry(rid, ["node-1", "node-2", "node-3"])
    assert set(retry_all["skipped_confirmed_nodes"]) == {"node-1", "node-2"}
    latest = pilot.get_release(rid)
    versions = {item["node"]: item["enable_count"] for item in latest["targets"]}
    assert versions["node-1"] == 1
    assert versions["node-2"] == 1


def test_disable_after_pilot_confirmation_blocks_extension_and_reports_actual_version(pilot: PilotDeployService):
    created = pilot.create_release({
        "pilot_nodes": ["node-1", "node-2"],
        "follow_nodes": ["node-3"],
    })
    rid = created["id"]
    pilot.confirm_node(rid, "node-1", "v2.4.1")
    pilot.confirm_node(rid, "node-2", "v2.4.1")
    pilot.disable_config("GRAD-NODE-0003")

    expanded = pilot.expand(rid)
    latest = expanded["release"]
    assert expanded["ok"] is False
    assert latest["eligible_nodes"] == []
    assert latest["failed_nodes"] == ["node-3"]
    assert latest["retryable_nodes"] == ["node-3"]
    node3 = latest["eligibility_map"]["node-3"]
    assert node3["qualified"] is False
    assert node3["actual_version"] == ""
    # 已确认试点的实际版本仍必须可查明。
    assert latest["actual_versions"]["node-1"] == "v2.4.1"
    assert latest["actual_versions"]["node-2"] == "v2.4.1"

    retried_blocked = pilot.retry(rid)
    assert retried_blocked["still_failed_nodes"] == ["node-3"]
    assert pilot.enable_config("GRAD-NODE-0003")["ok"]
    retried = pilot.retry(rid)
    assert retried["recovered_nodes"] == ["node-3"]
    assert retried["release"]["dispatched_nodes"] == ["node-3"]
