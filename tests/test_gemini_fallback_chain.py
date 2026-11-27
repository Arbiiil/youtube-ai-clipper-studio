"""Tests for ordered Gemini multi-model fallback chain and Web API config adapter."""

from collections import deque
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
from types import ModuleType, SimpleNamespace

from google import genai
from google.genai import types
import httpx
import pytest

from web.api import config_adapter
from web.api.models import JobCreateRequest


ROOT = Path(__file__).resolve().parents[1]
CLIPS = [{"rank": 1, "start_time": 0.0, "end_time": 25.0}]


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def engine(monkeypatch):
    for name, symbol in (("yt_dlp", "YoutubeDL"), ("faster_whisper", "WhisperModel")):
        stub = ModuleType(name)
        setattr(stub, symbol, object)
        monkeypatch.setitem(sys.modules, name, stub)
    module = _load_module("_fallback_chain_engine", ROOT / "clipping" / "engine.py")
    monkeypatch.setattr(module, "get_analysis_prompt", lambda *args, **kwargs: "Test transcript")
    return module


@pytest.fixture
def gemini_http(monkeypatch):
    monkeypatch.setattr(os, "environ", {"PYTHON_DOTENV_DISABLED": "1"})

    def network_forbidden(*args, **kwargs):
        pytest.fail("Tests must not open network connections")

    monkeypatch.setattr(socket.socket, "connect", network_forbidden)
    monkeypatch.setattr(socket, "create_connection", network_forbidden)
    state = SimpleNamespace(responses=deque(), requests=[], clients=[])

    def respond(request):
        state.requests.append(request)
        assert state.responses, "Unexpected extra Gemini request"
        status, payload = state.responses.popleft()
        return httpx.Response(status, json=payload)

    original_client = genai.Client

    def offline_client(*args, **kwargs):
        options = kwargs.get("http_options") or types.HttpOptions()
        options.httpx_client = httpx.Client(
            transport=httpx.MockTransport(respond), trust_env=False
        )
        kwargs["http_options"] = options
        client = original_client(*args, **kwargs)
        state.clients.append(client)
        return client

    monkeypatch.setattr(genai, "Client", offline_client)
    yield state
    for client in state.clients:
        client.close()


def _ok(text):
    return 200, {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}}]}


def _err(status, msg="Unavailable"):
    return status, {"error": {"code": status, "status": "UNAVAILABLE", "message": msg}}


def _called_models(state):
    models = []
    for req in state.requests:
        url = str(req.url)
        model = url.split("/models/", 1)[1].split(":generateContent", 1)[0]
        models.append(model)
    return models


def test_hydrogen_and_38_busy_503_falls_back_fast_to_36_flash(engine, gemini_http, monkeypatch):
    sleeps = []
    monkeypatch.setattr(engine.time, "sleep", sleeps.append)
    gemini_http.responses.extend([
        _err(503, "This model is currently experiencing high demand."),
        _err(503, "This model is currently experiencing high demand."),
        _ok(json.dumps(CLIPS)),
    ])
    cfg = SimpleNamespace(
        api_key_gemini="synthetic-key",
        gemini_model="gemini-4-hydrogen",
        gemini_fallback_model="gemini-3.6-flash",
        gemini_fallback_models=["gemini-3.8-flash", "gemini-3.6-flash"],
        jumlah_clip=1,
        durasi_hook=3,
    )

    result = engine.analyze_with_gemini("Test transcript", cfg)

    assert result == CLIPS
    assert _called_models(gemini_http) == [
        "gemini-4-hydrogen",
        "gemini-3.8-flash",
        "gemini-3.6-flash",
    ]
    assert sleeps == []
    assert cfg.ai_run_meta["model"] == "gemini-3.6-flash"
    assert cfg.ai_run_meta["requested_model"] == "gemini-4-hydrogen"
    assert cfg.ai_run_meta["fallback_used"] is True
    assert len(cfg.ai_run_meta["attempted_models"]) == 3


def test_auth_401_does_not_failover_to_other_models(engine, gemini_http, monkeypatch):
    sleeps = []
    monkeypatch.setattr(engine.time, "sleep", sleeps.append)
    gemini_http.responses.append(_err(401, "API key not valid"))
    cfg = SimpleNamespace(
        api_key_gemini="bad-key",
        gemini_model="gemini-4-hydrogen",
        gemini_fallback_model="gemini-3.6-flash",
        gemini_fallback_models=["gemini-3.8-flash", "gemini-3.6-flash"],
        jumlah_clip=1,
        durasi_hook=3,
    )

    with pytest.raises(RuntimeError, match="non-retryable"):
        engine.analyze_with_gemini("Test transcript", cfg)

    assert _called_models(gemini_http) == ["gemini-4-hydrogen"]
    assert sleeps == []


def test_voiceover_uses_three_model_fallback_chain(gemini_http):
    voiceover = _load_module("_fallback_chain_voiceover", ROOT / "clipping" / "voiceover.py")
    gemini_http.responses.extend([
        _err(503, "High demand"),
        _err(429, "Quota exceeded"),
        _ok('"Komentar singkat"'),
    ])
    cfg = SimpleNamespace(
        api_key_gemini="synthetic-key",
        gemini_model="gemini-4-hydrogen",
        gemini_fallback_model="gemini-3.6-flash",
        gemini_fallback_models=["gemini-3.8-flash", "gemini-3.6-flash"],
    )

    script = voiceover.generate_commentary_script("Test transcript", cfg)

    assert script == "Komentar singkat"
    assert _called_models(gemini_http) == [
        "gemini-4-hydrogen",
        "gemini-3.8-flash",
        "gemini-3.6-flash",
    ]


def test_config_adapter_sets_cpu_int8_and_fallback_chain(tmp_path, monkeypatch):
    monkeypatch.setattr(config_adapter, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(config_adapter, "_has_cuda_gpu", lambda: False)

    req = JobCreateRequest(url="https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    cfg = config_adapter.build_config_from_payload(req.model_dump(mode="json"), "job123")

    assert cfg.whisper_device == "cpu"
    assert cfg.whisper_compute_type == "int8"
    assert cfg.gemini_model == "gemini-4-hydrogen"
    assert cfg.gemini_fallback_models == ["gemini-3.8-flash", "gemini-3.6-flash"]

    req_manual = JobCreateRequest(
        url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        gemini_model="gemini-3.6-flash",
        gemini_auto_fallback=False,
    )
    cfg_manual = config_adapter.build_config_from_payload(req_manual.model_dump(mode="json"), "job124")
    assert cfg_manual.gemini_model == "gemini-3.6-flash"
    assert cfg_manual.gemini_fallback_models == []
