from fastapi.testclient import TestClient
from recon_agent.agent.app import app


def test_health_endpoint():
    client = TestClient(app)
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_ws_invalid_json_returns_error_without_disconnect():
    """非 JSON 输入应返回 error 消息,不断开连接。"""
    client = TestClient(app)
    with client.websocket_connect("/ws") as ws:
        ws.send_text("plain text not json")
        msg = ws.receive_json()
        assert msg["type"] == "error"
        assert "JSON" in msg["message"]
        # 连接仍然可用,可以继续发消息
        ws.send_text("still not json")
        msg2 = ws.receive_json()
        assert msg2["type"] == "error"


def test_ws_missing_type_field_returns_error():
    """缺少 type 字段的 JSON 应返回 error。"""
    client = TestClient(app)
    with client.websocket_connect("/ws") as ws:
        ws.send_text('{"foo": "bar"}')
        msg = ws.receive_json()
        assert msg["type"] == "error"
        assert "type" in msg["message"]


def test_ws_unknown_message_type_returns_error():
    """未知 type 应返回 error,告知具体类型。"""
    client = TestClient(app)
    with client.websocket_connect("/ws") as ws:
        ws.send_text('{"type": "totally_unknown_type"}')
        msg = ws.receive_json()
        assert msg["type"] == "error"
        assert "totally_unknown_type" in msg["message"]
