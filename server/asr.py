"""P6-A U1 · 语音转写通道（独立 ASR，标准库实现）。

硬约束（任务书 §0）：

  · ASR 未配置 / 超时 / 非 200 / 坏响应 → 静默返回 ''，**永不抛异常**；
    文字通道是平级通道，前端据此静默处理，不弹错、不阻塞。
  · 不引入新依赖：只用 `urllib.request` / `json` / `os` / `uuid`；
    multipart 自己拼，OpenAI 兼容口径（字段 `file` + `model`）。
  · 不在前端放 ASR 地址/密钥：一律经自家后端 `/api/intent/transcribe`。
  · 音频大小硬上限，超限直接降级，**不发任何网络请求**。

⚠️ 本模块常量在导入时读 env（与任务书给的口径一致）；测试请 monkeypatch
模块级常量（如 `asr.ASR_URL`），不要指望改 env 能影响已导入的常量。
"""
import json
import logging
import os
import urllib.request
import uuid

_LOG = logging.getLogger(__name__)

# ── 配置（导入时读 env；测试 monkeypatch 模块常量）────────────
ASR_URL = os.getenv("COTTON_ASR_URL", "")     # OpenAI 兼容服务的根地址，例如 http://<host>:8000/v1
ASR_KEY = os.getenv("COTTON_ASR_KEY", "")
ASR_MODEL = os.getenv("COTTON_ASR_MODEL", "Qwen3-ASR-0.6B-MLX-4bit")
ASR_TIMEOUT = 8.0                            # 秒（语音比文本慢，但必须有上限）
MAX_AUDIO_BYTES = 8 * 1024 * 1024            # 8MB 上限


def _multipart_body(audio_bytes, filename):
    """拼 multipart/form-data：字段 `file` + `model`（不依赖第三方库）。"""
    boundary = "----cottonasr" + uuid.uuid4().hex
    # 文件名只取安全字符，避免把引号/换行塞进 Header 造成畸形请求。
    safe_name = (str(filename or "audio.mp3")
                 .replace('"', "").replace("\r", "").replace("\n", ""))
    chunks = [
        ("--%s\r\n" % boundary).encode("ascii"),
        ('Content-Disposition: form-data; name="file"; filename="%s"\r\n'
         % safe_name).encode("utf-8"),
        b"Content-Type: application/octet-stream\r\n\r\n",
        bytes(audio_bytes),
        b"\r\n",
        ("--%s\r\n" % boundary).encode("ascii"),
        b'Content-Disposition: form-data; name="model"\r\n\r\n',
        str(ASR_MODEL or "").encode("utf-8"),
        b"\r\n",
        ("--%s--\r\n" % boundary).encode("ascii"),
    ]
    return b"".join(chunks), "multipart/form-data; boundary=%s" % boundary


def transcribe(audio_bytes: bytes, filename: str = "audio.mp3") -> str:
    """转写音频 → 文本。**永不抛异常**：

       ASR 未配置 → 返回 ''（degraded，且不发任何请求）
       超限 / 超时 / 非 200 / 坏响应 → 返回 ''
       成功 → 返回文本（strip）
    """
    try:
        url = str(ASR_URL or "").strip()
        if not url:
            return ""
        if not isinstance(audio_bytes, (bytes, bytearray)):
            return ""
        if len(audio_bytes) > MAX_AUDIO_BYTES:
            _LOG.debug("音频超过 %s 字节，跳过 ASR", MAX_AUDIO_BYTES)
            return ""

        body, content_type = _multipart_body(audio_bytes, filename)
        headers = {"Content-Type": content_type}
        key = str(ASR_KEY or "").strip()
        if key:
            headers["Authorization"] = "Bearer %s" % key

        endpoint = url.rstrip("/") + "/audio/transcriptions"
        request = urllib.request.Request(endpoint, data=body,
                                         headers=headers, method="POST")
        response = urllib.request.urlopen(request, timeout=ASR_TIMEOUT)
        try:
            status = getattr(response, "status", None)
            if status is None:
                code = getattr(response, "getcode", None)
                status = code() if callable(code) else code
            if status is not None and int(status) != 200:
                _LOG.debug("ASR 返回非 200：%s", status)
                return ""
            raw = response.read()
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()

        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", "replace")
        data = json.loads(raw)
        if not isinstance(data, dict):
            return ""
        text = data.get("text")
        return text.strip() if isinstance(text, str) else ""
    except Exception:
        _LOG.debug("ASR 转写失败，静默降级为空文本", exc_info=True)
        return ""
