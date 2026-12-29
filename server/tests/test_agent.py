from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from padstack_server import agent as agent_module
from padstack_server.agent import AgentBadRequest, AgentRuntime, AgentUnavailable
from padstack_server.config import Settings
from padstack_server.main import create_app
from padstack_server.store import ProjectStore


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "data_dir": tmp_path / "data",
        "web_dist": tmp_path / "missing-web",
        "llm_url": "http://127.0.0.1:1/v1",
        "llm_timeout_s": 5,
    }
    values.update(overrides)
    return Settings(**values)


def _tool_call(name: str, args: dict[str, Any], call_id: str = "call_1") -> dict[str, Any]:
    return {
        "content": None,
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": __import__("json").dumps(args)},
            }
        ],
    }


def _install_script(monkeypatch: pytest.MonkeyPatch, responses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def fake_completion(settings: Settings, payload: dict[str, Any]) -> dict[str, Any]:
        calls.append(payload)
        index = min(len(calls) - 1, len(responses) - 1)
        return responses[index]

    monkeypatch.setattr(agent_module, "_request_completion", fake_completion)
    return calls


def _store(tmp_path: Path) -> tuple[ProjectStore, dict[str, Any]]:
    store = ProjectStore(tmp_path / "data")
    project = store.create_project(template="blink-uno")
    return store, project


def test_agent_highlights_and_persists_chat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, project = _store(tmp_path)
    runtime = AgentRuntime(_settings(tmp_path))
    calls = _install_script(
        monkeypatch,
        [
            _tool_call("highlight", {"target": "anchor", "id": "e14", "label": "Start here"}),
            {"content": "Place the resistor leads in e14 and e18."},
        ],
    )
    outcome = runtime.chat(store, project_id=project["id"], message="Where does the resistor go?")
    assert outcome.reply == "Place the resistor leads in e14 and e18."
    assert outcome.frame_request is False
    assert outcome.actions == [
        {"type": "highlight", "target": "anchor", "id": "e14", "label": "Start here"}
    ]
    assert len(calls) == 2
    assert calls[0]["model"] == "agent"
    second_messages = calls[1]["messages"]
    assert second_messages[-1]["role"] == "tool"
    assert "highlighted" in second_messages[-1]["content"]
    saved = store.get_chat(project["id"])
    assert [message["role"] for message in saved] == ["user", "assistant"]
    assert saved[0]["content"] == "Where does the resistor go?"
    assert saved[1]["content"] == outcome.reply
    assert store.get_project(project["id"])["revision"] == project["revision"]


def test_agent_check_circuit_tool_result_is_passed_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, project = _store(tmp_path)
    runtime = AgentRuntime(_settings(tmp_path))
    calls = _install_script(
        monkeypatch,
        [
            _tool_call("check_circuit", {}),
            {"content": "The bench power is off and the LED current is 0 mA."},
        ],
    )
    outcome = runtime.chat(store, project_id=project["id"], message="Check my circuit")
    assert "0 mA" in outcome.reply
    tool_message = calls[1]["messages"][-1]
    assert tool_message["role"] == "tool"
    assert '"status"' in tool_message["content"]
    assert '"lesson"' in tool_message["content"]


def test_agent_propose_patch_is_not_applied(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, project = _store(tmp_path)
    runtime = AgentRuntime(_settings(tmp_path))
    _install_script(
        monkeypatch,
        [
            _tool_call(
                "propose_patch",
                {
                    "summary": "Power the bench",
                    "ops": [{"op": "set_power", "on": True}],
                },
            ),
            {"content": "Press Apply to turn the bench power on."},
        ],
    )
    outcome = runtime.chat(store, project_id=project["id"], message="Turn power on")
    assert outcome.actions[0]["type"] == "propose_patch"
    assert outcome.actions[0]["ops"] == [{"op": "set_power", "on": True}]
    stored = store.get_project(project["id"])
    assert stored["bench"]["power"] is False
    assert stored["revision"] == project["revision"]


def test_agent_rejects_invalid_highlight(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, project = _store(tmp_path)
    runtime = AgentRuntime(_settings(tmp_path))
    calls = _install_script(
        monkeypatch,
        [
            _tool_call("highlight", {"target": "anchor", "id": "zz99"}),
            {"content": "I could not find that point."},
        ],
    )
    outcome = runtime.chat(store, project_id=project["id"], message="Point at zz99")
    assert outcome.actions == []
    assert "not found" in calls[1]["messages"][-1]["content"]


def test_agent_requests_frame_then_resumes_with_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, project = _store(tmp_path)
    runtime = AgentRuntime(_settings(tmp_path, vision_model="vision"))
    image = "data:image/png;base64," + base64.b64encode(b"fake-png").decode()
    calls = _install_script(
        monkeypatch,
        [
            _tool_call("request_camera_frame", {"reason": "Show me the LED wiring."}, "call_frame"),
            {"content": "I see the LED cathode on row f, column 20."},
        ],
    )
    first = runtime.chat(store, project_id=project["id"], message="Look at my LED", session_id="s1")
    assert first.frame_request is True
    assert first.reply == "Show me the LED wiring."
    assert first.actions == []
    assert [m["role"] for m in store.get_chat(project["id"])] == ["user", "assistant"]

    second = runtime.chat(
        store,
        project_id=project["id"],
        session_id="s1",
        image=image,
        resume_frame=True,
    )
    assert second.frame_request is False
    assert second.reply == "I see the LED cathode on row f, column 20."
    assert second.model == "vision"
    assert [m["role"] for m in store.get_chat(project["id"])] == [
        "user",
        "assistant",
        "assistant",
    ]
    resume_messages = calls[1]["messages"]
    tool_messages = [m for m in resume_messages if m.get("role") == "tool"]
    assert any(m.get("tool_call_id") == "call_frame" for m in tool_messages)
    image_message = resume_messages[-1]
    assert image_message["role"] == "user"
    assert isinstance(image_message["content"], list)
    assert image_message["content"][1]["image_url"]["url"] == image


def test_agent_frame_tool_does_not_stop_when_image_attached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, project = _store(tmp_path)
    runtime = AgentRuntime(_settings(tmp_path))
    image = "data:image/jpeg;base64," + base64.b64encode(b"fake-jpg").decode()
    calls = _install_script(
        monkeypatch,
        [
            _tool_call("request_camera_frame", {}),
            {"content": "The attached frame shows an empty board."},
        ],
    )
    outcome = runtime.chat(store, project_id=project["id"], message="Look", image=image)
    assert outcome.frame_request is False
    assert outcome.model == "vision"
    assert calls[0]["model"] == "vision"
    assert "already attached" in calls[1]["messages"][-1]["content"]


def test_agent_annotates_uploaded_photo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, project = _store(tmp_path)
    attachment, project = store.add_attachment(project["id"], "bench.png", b"png-bytes")
    runtime = AgentRuntime(_settings(tmp_path))
    _install_script(
        monkeypatch,
        [
            _tool_call(
                "annotate_photo",
                {
                    "attachment_id": attachment["id"],
                    "annotations": [
                        {"kind": "pin", "x": 0.25, "y": 0.3, "label": "3V3", "certainty": "inferred"},
                        {"kind": "text", "x": 0.1, "y": 0.1, "label": "Chip", "certainty": "observed"},
                    ],
                },
            ),
            {"content": "I marked the likely 3V3 pin and the chip."},
        ],
    )
    outcome = runtime.chat(
        store,
        project_id=project["id"],
        message="Mark the regulator",
        attachment_id=attachment["id"],
    )
    assert outcome.actions[0]["type"] == "annotate_photo"
    assert outcome.actions[0]["attachment_id"] == attachment["id"]
    marks = outcome.actions[0]["annotations"]
    assert len(marks) == 2
    assert marks[0]["source"] == "agent"
    assert marks[0]["certainty"] == "inferred"
    stored = store.get_project(project["id"])
    assert stored["attachments"][0]["annotations"] == []


def test_agent_handles_bad_tool_args_and_unknown_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, project = _store(tmp_path)
    runtime = AgentRuntime(_settings(tmp_path))
    first = {
        "content": None,
        "tool_calls": [
            {
                "id": "bad1",
                "type": "function",
                "function": {"name": "highlight", "arguments": "{not-json"},
            },
            {
                "id": "bad2",
                "type": "function",
                "function": {"name": "launch_rocket", "arguments": "{}"},
            },
        ],
    }
    calls = _install_script(monkeypatch, [first, {"content": "Could not run those tools."}])
    outcome = runtime.chat(store, project_id=project["id"], message="Try tools")
    assert outcome.reply == "Could not run those tools."
    assert outcome.actions == []
    tool_results = [m for m in calls[1]["messages"] if m.get("role") == "tool"]
    assert len(tool_results) == 2
    assert "not valid JSON" in tool_results[0]["content"]
    assert "Unknown tool" in tool_results[1]["content"]


def test_agent_requires_message_or_image(tmp_path: Path) -> None:
    store, project = _store(tmp_path)
    runtime = AgentRuntime(_settings(tmp_path))
    with pytest.raises(AgentBadRequest):
        runtime.chat(store, project_id=project["id"], message="   ")
    with pytest.raises(AgentBadRequest):
        runtime.chat(store, project_id=project["id"], message="hi", image="not-a-data-url")
    with pytest.raises(AgentBadRequest):
        runtime.chat(store, project_id=project["id"], resume_frame=True, image=None)


def test_agent_unavailable_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, project = _store(tmp_path)
    runtime = AgentRuntime(_settings(tmp_path))

    def fail(settings: Settings, payload: dict[str, Any]) -> dict[str, Any]:
        raise AgentUnavailable("Local model endpoint is unreachable.")

    monkeypatch.setattr(agent_module, "_request_completion", fail)
    with pytest.raises(AgentUnavailable):
        runtime.chat(store, project_id=project["id"], message="Hello")


def test_agent_api_shapes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    created = client.post("/api/projects", json={"template": "blink-uno"}).json()
    project_id = created["id"]

    _install_script(monkeypatch, [{"content": "Place the LED next."}])
    response = client.post(
        "/api/agent/chat", json={"project_id": project_id, "message": "What next?"}
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) >= {"reply", "actions", "frame_request", "messages", "model"}
    assert body["reply"] == "Place the LED next."
    assert body["frame_request"] is False
    assert [m["role"] for m in body["messages"]] == ["user", "assistant"]

    missing_project = client.post(
        "/api/agent/chat", json={"project_id": "missing", "message": "Hi"}
    )
    assert missing_project.status_code == 404
    assert missing_project.json()["error"] == "not_found"

    bad_body = client.post("/api/agent/chat", json={"project_id": project_id})
    assert bad_body.status_code == 400
    assert bad_body.json()["error"] == "bad_request"

    def fail(settings: Settings, payload: dict[str, Any]) -> dict[str, Any]:
        raise AgentUnavailable("Local model endpoint is unreachable.")

    monkeypatch.setattr(agent_module, "_request_completion", fail)
    unavailable = client.post(
        "/api/agent/chat", json={"project_id": project_id, "message": "Hello"}
    )
    assert unavailable.status_code == 503
    assert unavailable.json()["error"] == "agent_unavailable"
    assert "unreachable" in unavailable.json()["message"]
