"""P6-A U1 · 后端语音通道回归（server/asr.py + /api/intent/transcribe）。

覆盖任务书 §U1 七条必测 + 一条 Header 补充：

  1. ASR 未配置 → degraded=True / text=''，且**不发任何网络请求**
  2. 正常 JSON → text 为转写内容、degraded=False
  3. 超时（TimeoutError）→ degraded，不抛异常
  4. 非 200 → degraded
  5. 坏 JSON → degraded
  6. 音频超上限 → degraded 且不请求 ASR
  7. 未登录 → 401/403
  8. ASR_KEY 为空 → 不带 Authorization 头

全程 monkeypatch `urllib.request.urlopen`，不打真网络；临时库由 conftest 提供。
"""
import json

from tests.conftest import *  # noqa

from server import asr, deps

TRANSCRIBE_PATH = "/api/intent/transcribe"
AUDIO = b"ID3\x04fake-mp3-bytes"


class _FakeResponse:
    """最小 urllib 响应替身：status / read / close。"""

    def __init__(self, body, status=200):
        self.status = status
        self._body = body.encode("utf-8") if isinstance(body, str) else body

    def getcode(self):
        return self.status

    def read(self):
        return self._body

    def close(self):
        pass


def _fake_urlopen(records, response=None, error=None):
    """记录每次调用；按需返回替身或抛错。"""
    def _urlopen(request, timeout=None):
        records.append({"request": request, "timeout": timeout})
        if error is not None:
            raise error
        return response
    return _urlopen


def _boom(records):
    """任何网络调用都是测试失败（异常会被 transcribe 吞掉，靠 records 断言）。"""
    def _urlopen(*args, **kwargs):
        records.append(1)
        raise AssertionError("此场景不应发起 ASR 网络请求")
    return _urlopen


def _upload(client, token=None, data=AUDIO, filename="audio.mp3"):
    headers = auth_headers(token) if token else None  # noqa: F821
    return client.post(TRANSCRIBE_PATH,
                       files={"file": (filename, data, "audio/mpeg")},
                       headers=headers)


def _assert_degraded(resp):
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"ok": True, "text": "", "degraded": True}


# ── 1. 未配置：静默降级 + 零网络 ─────────────────────────────
def test_unconfigured_asr_silent_and_no_request(client, register, login, monkeypatch):
    monkeypatch.setattr(asr, "ASR_URL", "")
    calls = []
    monkeypatch.setattr(asr.urllib.request, "urlopen", _boom(calls))

    register()
    token = login()
    _assert_degraded(_upload(client, token))
    assert asr.transcribe(AUDIO) == ""
    assert calls == [], "未配置 ASR_URL 时不应发出任何网络请求"


# ── 2. 正常 JSON：文本回填 + 非 degraded ─────────────────────
def test_normal_json_returns_text(client, register, login, monkeypatch):
    monkeypatch.setattr(asr, "ASR_URL", " http://asr.local/v1 ")
    monkeypatch.setattr(asr, "ASR_KEY", "secret")
    records = []
    body = json.dumps({"text": "  今天三点上钢琴课  "}, ensure_ascii=False)
    monkeypatch.setattr(asr.urllib.request, "urlopen",
                        _fake_urlopen(records, _FakeResponse(body)))

    register()
    token = login()
    resp = _upload(client, token)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data == {"ok": True, "text": "今天三点上钢琴课", "degraded": False}

    assert len(records) == 1
    req = records[0]["request"]
    assert records[0]["timeout"] == asr.ASR_TIMEOUT
    assert req.full_url == "http://asr.local/v1/audio/transcriptions"
    assert req.get_header("Authorization") == "Bearer secret"
    assert b'name="file"' in req.data and b'name="model"' in req.data
    assert asr.ASR_MODEL.encode("utf-8") in req.data


# ── 3. 超时：不抛异常 ────────────────────────────────────────
def test_timeout_degrades_without_raising(client, register, login, monkeypatch):
    monkeypatch.setattr(asr, "ASR_URL", "http://asr.local/v1")
    monkeypatch.setattr(asr.urllib.request, "urlopen",
                        _fake_urlopen([], error=TimeoutError("timed out")))

    register()
    token = login()
    _assert_degraded(_upload(client, token))
    assert asr.transcribe(AUDIO) == ""


# ── 4. 非 200：degraded ──────────────────────────────────────
def test_non_200_degrades(client, register, login, monkeypatch):
    monkeypatch.setattr(asr, "ASR_URL", "http://asr.local/v1")
    monkeypatch.setattr(asr.urllib.request, "urlopen",
                        _fake_urlopen([], _FakeResponse('{"text":"不该出现"}',
                                                        status=500)))

    register()
    token = login()
    _assert_degraded(_upload(client, token))


# ── 5. 坏 JSON：degraded ─────────────────────────────────────
def test_bad_json_degrades(client, register, login, monkeypatch):
    monkeypatch.setattr(asr, "ASR_URL", "http://asr.local/v1")
    monkeypatch.setattr(asr.urllib.request, "urlopen",
                        _fake_urlopen([], _FakeResponse("<html>broken</html>")))

    register()
    token = login()
    _assert_degraded(_upload(client, token))
    assert asr.transcribe(AUDIO) == ""


# ── 6. 超限：不请求 ASR ──────────────────────────────────────
def test_oversize_audio_degrades_without_request(client, register, login, monkeypatch):
    monkeypatch.setattr(asr, "ASR_URL", "http://asr.local/v1")
    monkeypatch.setattr(asr, "MAX_AUDIO_BYTES", 4)
    calls = []
    monkeypatch.setattr(asr.urllib.request, "urlopen", _boom(calls))

    register()
    token = login()
    _assert_degraded(_upload(client, token, data=b"12345"))
    assert asr.transcribe(b"12345") == ""
    assert calls == [], "超限音频不应请求 ASR"


# ── 7. 鉴权：未登录 401/403，且不打 ASR ──────────────────────
def test_unauthorized_without_login(client, monkeypatch):
    monkeypatch.setattr(asr, "ASR_URL", "http://asr.local/v1")
    calls = []
    monkeypatch.setattr(asr.urllib.request, "urlopen", _boom(calls))

    assert _upload(client).status_code in (401, 403)
    assert calls == []
    assert TRANSCRIBE_PATH not in deps.PUBLIC_API_PATHS


# ── 8. 无密钥：不带 Authorization 头 ─────────────────────────
def test_empty_key_sends_no_authorization_header(monkeypatch):
    monkeypatch.setattr(asr, "ASR_URL", "http://asr.local/v1")
    monkeypatch.setattr(asr, "ASR_KEY", "")
    records = []
    monkeypatch.setattr(asr.urllib.request, "urlopen",
                        _fake_urlopen(records, _FakeResponse('{"text":"ok"}')))

    assert asr.transcribe(AUDIO) == "ok"
    assert len(records) == 1
    assert records[0]["request"].get_header("Authorization") is None
