"""Private, authenticated bridge from Vercel to Ollama on this Mac.

Expose this service only through a Cloudflare Quick Tunnel. It deliberately
has no browser CORS support; the Vercel Flask server calls it server-to-server.
"""

import hmac
import json
import os

import requests
from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request, stream_with_context


load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
MODEL_NAME = os.getenv("MODEL_NAME", "qwen3.5:4b")
BRIDGE_TOKEN = os.getenv("OLLAMA_TUNNEL_TOKEN", "")


@app.get("/health")
def health():
    # Do not reveal the model name, token state, or local Ollama address.
    return jsonify(status="ok")


@app.post("/internal/chat")
def chat():
    if not BRIDGE_TOKEN:
        return jsonify(error="Bridge is not configured."), 503

    supplied = request.headers.get("Authorization", "")
    expected = f"Bearer {BRIDGE_TOKEN}"
    if not hmac.compare_digest(supplied, expected):
        return jsonify(error="Unauthorized."), 401

    body = request.get_json(silent=True)
    messages = body.get("messages") if isinstance(body, dict) else None
    if not isinstance(messages, list) or not 1 <= len(messages) <= 24:
        return jsonify(error="Invalid messages."), 400

    allowed_roles = {"system", "user", "assistant"}
    clean_messages = []
    total_chars = 0
    for message in messages:
        if not isinstance(message, dict):
            return jsonify(error="Invalid messages."), 400
        role, content = message.get("role"), message.get("content")
        if role not in allowed_roles or not isinstance(content, str) or not content.strip():
            return jsonify(error="Invalid messages."), 400
        total_chars += len(content)
        if total_chars > 24000:
            return jsonify(error="Prompt is too long."), 413
        clean_messages.append({"role": role, "content": content})

    try:
        max_tokens = int(body.get("max_tokens", 512))
    except (TypeError, ValueError):
        return jsonify(error="Invalid generation limit."), 400
    max_tokens = min(max(max_tokens, 64), 1024)

    try:
        ollama_response = requests.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": MODEL_NAME,
                "messages": clean_messages,
                "stream": True,
                "think": False,
                "options": {
                    "num_ctx": 4096,
                    "num_predict": max_tokens,
                    "temperature": 0.7,
                    "top_p": 0.8,
                },
            },
            stream=True,
            timeout=(10, 600),
        )
        ollama_response.raise_for_status()
    except requests.RequestException:
        app.logger.warning("Could not reach the local Ollama service")
        return jsonify(error="Local model service is unavailable."), 502

    @stream_with_context
    def events():
        try:
            for line in ollama_response.iter_lines(decode_unicode=True):
                if not line:
                    continue
                try:
                    payload = json.loads(line)
                except (TypeError, ValueError):
                    continue
                if payload.get("error"):
                    app.logger.warning("Ollama reported a model error")
                    yield "data: " + json.dumps({"error": "Model generation failed."}) + "\n\n"
                    return
                content = payload.get("message", {}).get("content", "")
                if content:
                    chunk = {"choices": [{"delta": {"content": content}}]}
                    yield "data: " + json.dumps(chunk, ensure_ascii=False) + "\n\n"
                if payload.get("done"):
                    break
            yield "data: [DONE]\n\n"
        except requests.RequestException:
            app.logger.warning("The local Ollama stream ended unexpectedly")
            yield "data: " + json.dumps({"error": "Model stream interrupted."}) + "\n\n"
        finally:
            ollama_response.close()

    return Response(events(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache, no-store",
        "X-Accel-Buffering": "no",
    })


if __name__ == "__main__":
    # Bind only on loopback; Cloudflare Tunnel is the only public path.
    app.run(host="127.0.0.1", port=int(os.getenv("BRIDGE_PORT", "5001")), threaded=True)
