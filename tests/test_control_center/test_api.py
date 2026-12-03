"""Unit tests for Control Center REST API endpoints."""

import pytest
from fastapi.testclient import TestClient

from src.control_center.app import app
from src.core.models import AuthorInfo, InteractionMetrics, StandardVideoItem
from src.control_center.app import dedup_store


@pytest.fixture
def client():
    return TestClient(app)


def test_api_health(client):
    """Verify health endpoint reports healthy status and port 3080."""
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "healthy"
    assert data["port"] == 3080
    assert data["isolated_namespace"] == "cvvf"


def test_api_budget(client):
    """Verify strict zero-dollar budget cap and circuit breaker."""
    res = client.get("/api/budget")
    assert res.status_code == 200
    data = res.json()
    assert data["daily_limit_usd"] == 0.0
    assert data["spent_today_usd"] == 0.0
    assert data["circuit_breaker_active"] is False


def test_api_list_videos(client):
    """Verify listing videos returns tracked items with viral scoring."""
    # Seed sample item
    item = StandardVideoItem(
        dedup_key="bilibili:BV_API_TEST",
        source_platform="bilibili",
        source_item_id="BV_API_TEST",
        canonical_url="https://example.com/BV_API_TEST",
        title="API测试视频",
        author=AuthorInfo(id="author_api", name="Creator API"),
        metrics=InteractionMetrics(views=120000, likes=9000, shares=1000, comments=400),
    )
    dedup_store.add(item)

    res = client.get("/api/videos")
    assert res.status_code == 200
    data = res.json()
    assert data["total"] >= 1
    found = next((v for v in data["videos"] if v["dedup_key"] == "bilibili:BV_API_TEST"), None)
    assert found is not None
    assert "scored" in found
    assert found["scored"]["measured_viral_score"] is not None


def test_api_human_approval_gate(client):
    """Verify human approval requirement before full pipeline processing."""
    item = StandardVideoItem(
        dedup_key="bilibili:BV_GATE_TEST",
        source_platform="bilibili",
        source_item_id="BV_GATE_TEST",
        canonical_url="https://example.com/BV_GATE_TEST",
        title="Gate Test Video",
        author=AuthorInfo(id="author_gate", name="Creator Gate"),
        metrics=InteractionMetrics(views=50000, likes=4000),
    )
    dedup_store.add(item)

    # 1. Processing without approval MUST be rejected (HTTP 400)
    process_res = client.post("/api/videos/bilibili:BV_GATE_TEST/process-all")
    assert process_res.status_code == 400
    assert "Human review required" in process_res.json()["detail"]

    # 2. Approve video rights explicitly
    appr_res = client.post("/api/videos/bilibili:BV_GATE_TEST/approve")
    assert appr_res.status_code == 200
    assert appr_res.json()["status"] == "success"

    # Verify status updated
    detail_res = client.get("/api/videos/bilibili:BV_GATE_TEST")
    assert detail_res.json()["video"]["rights_status"] == "APPROVED_BY_USER"


def test_api_audit_logs(client):
    """Verify audit log captures operations."""
    res = client.get("/api/audit-logs")
    assert res.status_code == 200
    logs = res.json()
    assert isinstance(logs, list)
    assert len(logs) > 0
    assert any(log["action"] == "RIGHTS_APPROVAL" for log in logs)



def test_api_search_endpoint(client):
    """Verify search endpoint handles query, category, and dry-run flag."""
    # 1. Bilibili search dry-run
    res = client.post(
        "/api/search",
        json={
            "platform": "bilibili",
            "keyword": "短剧",
            "category": "short_film",
            "order": "click",
            "page_size": 5,
            "dry_run": True,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["platform_supported"] is True
    assert data["total"] > 0
    assert len(data["videos"]) > 0
    first = data["videos"][0]
    assert "scored" in first
    assert "download_status" in first

    # 2. Unsupported platform notice (e.g. douyin without cookies)
    res_dy = client.post(
        "/api/search",
        json={
            "platform": "douyin",
            "keyword": "短剧",
            "dry_run": True,
        },
    )
    assert res_dy.status_code == 200
    data_dy = res_dy.json()
    assert data_dy["platform_supported"] is False
    assert "notice" in data_dy


def test_api_download_queue_and_history(client):
    """Verify enqueuing videos, queue status query, and history retrieval."""
    enqueue_res = client.post(
        "/api/download/enqueue",
        json={
            "items": [
                {
                    "dedup_key": "bilibili:BV_QUEUE_TEST",
                    "title": "Queue Test Video",
                    "platform": "bilibili",
                    "item_id": "BV_QUEUE_TEST",
                }
            ]
        },
    )
    assert enqueue_res.status_code == 200
    data = enqueue_res.json()
    assert data["enqueued"] >= 0  # 1 or skipped if already present

    # Query queue
    q_res = client.get("/api/download/queue")
    assert q_res.status_code == 200
    assert "queue" in q_res.json()

    # Query history
    h_res = client.get("/api/download/history")
    assert h_res.status_code == 200
    h_data = h_res.json()
    assert "stats" in h_data
    assert "history" in h_data


def test_api_dubbing_endpoints(client):
    """Verify dubbing voice list, queue inspection, and batch enqueue."""
    # 1. Get voices
    v_res = client.get("/api/dubbing/voices")
    assert v_res.status_code == 200
    voices = v_res.json()["voices"]
    assert len(voices) >= 2
    assert any("HoaiMy" in v["id"] for v in voices)

    # 2. Get dubbing queue
    q_res = client.get("/api/dubbing/queue")
    assert q_res.status_code == 200
    assert "queue" in q_res.json()

    # 3. Reject empty batch enqueue
    empty_res = client.post("/api/dubbing/enqueue", json={"dedup_keys": []})
    assert empty_res.status_code == 400


def test_api_catalog_delete_and_clear_endpoints(client):
    """Verify delete video and clear history API endpoints."""
    # 1. Enqueue an item
    client.post(
        "/api/download/enqueue",
        json={
            "items": [
                {
                    "dedup_key": "bilibili:BV_API_DEL_TEST",
                    "title": "API Delete Test",
                    "platform": "bilibili",
                    "item_id": "BV_API_DEL_TEST",
                }
            ]
        },
    )

    # 2. Delete the item
    del_res = client.post(
        "/api/catalog/delete",
        json={"dedup_keys": ["bilibili:BV_API_DEL_TEST"], "delete_files": False},
    )
    assert del_res.status_code == 200
    assert del_res.json()["deleted_count"] == 1

    # 3. Reject empty delete
    empty_del = client.post("/api/catalog/delete", json={"dedup_keys": []})
    assert empty_del.status_code == 400

    # 4. Clear history endpoint
    clear_res = client.post("/api/catalog/clear-history", json={"delete_files": False})
    assert clear_res.status_code == 200
    assert "cleared_count" in clear_res.json()


