"""Messenger bridge for browser-use + Gemini.

A Facebook Page messages this service; each text message becomes a
browser-use agent task (Gemini) and the result is sent back via Messenger.
After the task finishes, a screenshot of the final page is sent as well.

Environment variables:
    GEMINI_API_KEY (or GOOGLE_API_KEY)  - Gemini key, required
    GEMINI_MODEL                         - default: gemini-2.5-flash
    MESSENGER_VERIFY_TOKEN               - random string, must match the Meta app webhook settings
    MESSENGER_PAGE_ACCESS_TOKEN          - Page token from the Meta app, required
    MESSENGER_APP_SECRET                 - optional, enables X-Hub-Signature-256 checks
    AGENT_TIMEOUT                        - max seconds per task, default 600
    AGENT_MAX_STEPS                      - max agent steps, default 60

Run locally:
    pip install -e . && pip install -r messenger_agent/requirements.txt
    uvicorn messenger_agent.app:app --host 0.0.0.0 --port 8080

Webhook callback URL for the Meta app:
    <PUBLIC_URL>/webhook/messenger
"""

import asyncio
import hashlib
import hmac
import json
import os
import secrets
import threading

import requests
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse

from browser_use import Agent, Browser
from browser_use.llm import ChatGoogle

GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
MESSENGER_VERIFY_TOKEN = os.environ.get("MESSENGER_VERIFY_TOKEN", "")
MESSENGER_PAGE_ACCESS_TOKEN = os.environ.get("MESSENGER_PAGE_ACCESS_TOKEN", "")
MESSENGER_APP_SECRET = os.environ.get("MESSENGER_APP_SECRET", "")
AGENT_TIMEOUT = float(os.environ.get("AGENT_TIMEOUT", "600"))
AGENT_MAX_STEPS = int(os.environ.get("AGENT_MAX_STEPS", "60"))
GRAPH_BASE = "https://graph.facebook.com/v21.0"
MAX_REPLY_CHARS = 1900

app = FastAPI(title="browser-use Messenger bridge")
_run_lock = threading.Lock()


def _verify_signature(raw_body: bytes, signature: str | None) -> bool:
    if not MESSENGER_APP_SECRET:
        return True
    if not signature or not signature.startswith("sha256="):
        return False
    expected = hmac.new(
        MESSENGER_APP_SECRET.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(signature[7:], expected)


def _send_message(psid: str, text: str) -> bool:
    if not MESSENGER_PAGE_ACCESS_TOKEN:
        return False
    try:
        resp = requests.post(
            GRAPH_BASE + "/me/messages",
            params={"access_token": MESSENGER_PAGE_ACCESS_TOKEN},
            json={"recipient": {"id": psid}, "message": {"text": text[:MAX_REPLY_CHARS]}},
            timeout=20,
        )
        resp.raise_for_status()
        return True
    except Exception:
        return False


def _send_image(psid: str, jpeg: bytes) -> bool:
    """Send a JPEG screenshot to a Messenger user via the Send API file upload."""
    if not MESSENGER_PAGE_ACCESS_TOKEN:
        return False
    try:
        resp = requests.post(
            GRAPH_BASE + "/me/messages",
            params={"access_token": MESSENGER_PAGE_ACCESS_TOKEN},
            data={
                "recipient": json.dumps({"id": psid}),
                "message": json.dumps({"attachment": {"type": "image", "payload": {}}}),
            },
            files={"filedata": ("screenshot.jpg", jpeg, "image/jpeg")},
            timeout=30,
        )
        resp.raise_for_status()
        return True
    except Exception:
        return False


def _run_agent_task(psid: str, text: str):
    """Run one browser-use task, send the result text, then a screenshot. Runs in background."""
    if not _run_lock.acquire(blocking=False):
        _send_message(psid, "⏳ في مهمة شغالة هسه، استنى تخلص وابعت طلبك تاني.")
        return
    browser = None
    try:
        if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
            _send_message(psid, "❌ مفتاح Gemini غير مضبوط. أضف GEMINI_API_KEY في إعدادات الاستضافة.")
            return
        _send_message(psid, "🔍 شغال على طلبك في المتصفح، دقيقة...")
        # keep_alive=True: the browser must stay alive after run_sync so a
        # screenshot can be taken; it is closed in the finally block below.
        browser = Browser("chromium", keep_alive=True)
        agent = Agent(
            task=text,
            llm=ChatGoogle(GEMINI_MODEL),
            browser=browser,
        )
        result = agent.run_sync(max_steps=AGENT_MAX_STEPS, timeout=AGENT_TIMEOUT)
        answer = (result.final_result() or "").strip() or "انتهت المهمة بدون نتيجة نصية."
        if len(answer) > MAX_REPLY_CHARS:
            answer = answer[: MAX_REPLY_CHARS - 1] + "…"
        _send_message(psid, answer)
        try:
            jpeg = browser._screenshot(10.0)
        except Exception:
            jpeg = None
        if jpeg:
            _send_image(psid, jpeg)
    except Exception as exc:
        _send_message(psid, f"عذراً، فشلت المهمة: {exc}")
    finally:
        if browser is not None:
            try:
                asyncio.run(browser.close())
            except Exception:
                pass
        _run_lock.release()


@app.get("/health")
def health():
    return {"status": "ok", "agent": "browser-use-messenger", "model": GEMINI_MODEL}


@app.get("/webhook/messenger")
def messenger_verify(request: Request):
    params = request.query_params
    if params.get("hub.mode") == "subscribe" and params.get("hub.verify_token"):
        if not MESSENGER_VERIFY_TOKEN:
            raise HTTPException(503, "اضبط MESSENGER_VERIFY_TOKEN في متغيرات البيئة.")
        if secrets.compare_digest(params["hub.verify_token"], MESSENGER_VERIFY_TOKEN):
            return PlainTextResponse(params.get("hub.challenge", ""))
    raise HTTPException(403, "فشل التحقق من webhook.")


@app.post("/webhook/messenger")
async def messenger_webhook(request: Request, background: BackgroundTasks):
    raw = await request.body()
    if not _verify_signature(raw, request.headers.get("X-Hub-Signature-256")):
        raise HTTPException(403, "توقيع غير صالح.")
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except Exception:
        raise HTTPException(400, "JSON غير صالح.")
    if payload.get("object") != "page":
        raise HTTPException(404, "ليس حدث صفحة.")
    for entry in payload.get("entry", []):
        for event in entry.get("messaging", []):
            sender = (event.get("sender") or {}).get("id", "")
            message = event.get("message") or {}
            if not sender or not message or message.get("is_echo"):
                continue
            text = (message.get("text") or "").strip()
            if not text:
                _send_message(sender, "أستقبل الرسائل النصية فقط حالياً.")
                continue
            background.add_task(_run_agent_task, sender, text)
    return {"status": "ok"}
