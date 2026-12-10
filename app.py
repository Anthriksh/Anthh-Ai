import os
import re
import secrets
import json
import hmac
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, Response, flash, jsonify, redirect, render_template, request, stream_with_context, url_for
from flask_login import LoginManager, UserMixin, current_user, login_required, login_user, logout_user
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
import requests
from werkzeug.security import check_password_hash, generate_password_hash


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
MODEL_BACKEND = os.getenv("MODEL_BACKEND", "gateway" if os.getenv("VERCEL") else "ollama").strip().lower()
MODEL_NAME = os.getenv("MODEL_NAME", "nvidia/nemotron-3.5-lightning-free" if MODEL_BACKEND == "gateway" else "qwen3.5:4b")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
AI_GATEWAY_URL = os.getenv("AI_GATEWAY_URL", "https://ai-gateway.vercel.sh/v1")
OLLAMA_TUNNEL_URL = os.getenv("OLLAMA_TUNNEL_URL", "").rstrip("/")
OLLAMA_TUNNEL_TOKEN = os.getenv("OLLAMA_TUNNEL_TOKEN", "")
IS_VERCEL = bool(os.getenv("VERCEL"))
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
SECRET_KEY = os.getenv("SECRET_KEY", "").strip()
SIGNUP_CODE = os.getenv("SIGNUP_CODE", "").strip()
DEPLOYMENT_CONFIG_ERROR = IS_VERCEL and (not DATABASE_URL or not SECRET_KEY or not SIGNUP_CODE)
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgres://"):]
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgresql://"):]
MAX_MESSAGE_CHARS = 4000
MAX_MEMORY_CHARS = 240

app = Flask(__name__, static_folder="public/static", static_url_path="/static")
app.config.update(
    SECRET_KEY=SECRET_KEY or secrets.token_hex(32),
    SQLALCHEMY_DATABASE_URI=DATABASE_URL or ("sqlite:////tmp/anthh-ai-unconfigured.sqlite3" if IS_VERCEL else f"sqlite:///{BASE_DIR / 'localmind.sqlite3'}"),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True, "pool_size": 1, "max_overflow": 0} if DATABASE_URL else {},
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=(IS_VERCEL or os.getenv("COOKIE_SECURE", "0") == "1"),
    MAX_CONTENT_LENGTH=64 * 1024,
)
db = SQLAlchemy(app)
csrf = CSRFProtect(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "Sign in to open your chats."
login_manager.login_message_category = "info"


@app.context_processor
def template_settings():
    return {"is_vercel": IS_VERCEL, "cloud_mode": MODEL_BACKEND != "ollama"}


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(24), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    reply_length = db.Column(db.Integer, nullable=False, default=160)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    conversations = db.relationship("Conversation", backref="owner", cascade="all, delete-orphan")
    memories = db.relationship("Memory", backref="owner", cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Conversation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    title = db.Column(db.String(100), nullable=False, default="New chat")
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    messages = db.relationship("Message", backref="conversation", cascade="all, delete-orphan", order_by="Message.id")


class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey("conversation.id"), nullable=False, index=True)
    role = db.Column(db.String(16), nullable=False)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class Memory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    content = db.Column(db.String(MAX_MEMORY_CHARS), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def deployment_setup_response():
    missing = []
    if not DATABASE_URL:
        missing.append("DATABASE_URL (your hosted PostgreSQL connection string)")
    if not SECRET_KEY:
        missing.append("SECRET_KEY (a long random value)")
    if not SIGNUP_CODE:
        missing.append("SIGNUP_CODE (a private invite code)")
    body = "<h1>Anthh AI is almost ready</h1><p>The Vercel project needs these private environment settings before sign-in can start:</p><ul>" + "".join(f"<li>{item}</li>" for item in missing) + "</ul><p>Add them in Vercel → Anthh AI project → Settings → Environment Variables, then redeploy.</p>"
    return Response(body, status=503, content_type="text/html; charset=utf-8")


@app.before_request
def require_hosted_configuration():
    if DEPLOYMENT_CONFIG_ERROR:
        return deployment_setup_response()


def build_model_messages(user, conversation):
    memories = Memory.query.filter_by(user_id=user.id).order_by(Memory.id.desc()).limit(20).all()
    memory_block = "\n".join(f"- {memory.content}" for memory in reversed(memories))
    system_text = (
        "You are Anthh AI, a helpful, thoughtful, and honest personal AI assistant. "
        "Use saved memories only when relevant. Never claim to remember anything absent from the saved memories or chat. "
        "If unsure, say so. Give clear, well-structured answers and explain complex ideas in approachable steps."
    )
    if memory_block:
        system_text += "\n\nSaved user memories:\n" + memory_block

    history = Message.query.filter_by(conversation_id=conversation.id).order_by(Message.id.desc()).limit(8).all()
    history.reverse()
    messages = [{"role": "system", "content": system_text}]
    messages.extend({"role": item.role, "content": item.content} for item in history)
    return messages


def stream_model_reply(messages, reply_length):
    # These values were stored as UI choices in earlier versions. Give each
    # choice enough generation room to avoid ending ordinary answers mid-sentence.
    token_limits = {80: 256, 160: 512, 280: 768}
    num_predict = token_limits.get(reply_length, 512)
    if MODEL_BACKEND == "gateway":
        # Vercel rotates this token and sends the current value with each
        # function request. Prefer it in production so an old or invalid
        # AI_GATEWAY_API_KEY setting cannot override the project OIDC token.
        token = (
            (request.headers.get("x-vercel-oidc-token") if IS_VERCEL else None)
            or os.getenv("AI_GATEWAY_API_KEY")
            or os.getenv("VERCEL_OIDC_TOKEN")
        )
        if not token:
            raise RuntimeError("Vercel AI Gateway authentication is missing. Connect the project to Vercel AI Gateway and redeploy.")
        response = requests.post(
            f"{AI_GATEWAY_URL.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={"model": MODEL_NAME, "messages": messages, "stream": True,
                  "max_tokens": num_predict, "temperature": 0.7, "top_p": 0.8},
            stream=True, timeout=(10, 120),
        )
    elif MODEL_BACKEND == "ollama":
        response = requests.post(
            f"{OLLAMA_URL.rstrip('/')}/api/chat",
            json={"model": MODEL_NAME, "messages": messages, "stream": True, "think": False,
                  "options": {"num_ctx": 4096, "num_predict": num_predict, "temperature": 0.7, "top_p": 0.8}},
            stream=True, timeout=(10, 600),
        )
    elif MODEL_BACKEND == "tunnel":
        if not OLLAMA_TUNNEL_URL or not OLLAMA_TUNNEL_TOKEN:
            raise RuntimeError("The Mac model tunnel is not configured.")
        response = requests.post(
            f"{OLLAMA_TUNNEL_URL}/internal/chat",
            headers={"Authorization": f"Bearer {OLLAMA_TUNNEL_TOKEN}", "Content-Type": "application/json"},
            json={"messages": messages, "max_tokens": num_predict},
            stream=True, timeout=(10, 600),
        )
    else:
        raise RuntimeError("MODEL_BACKEND must be 'ollama', 'gateway', or 'tunnel'.")
    try:
        response.raise_for_status()
        response.encoding = "utf-8"
        for line in response.iter_lines(decode_unicode=True):
            if not line:
                continue
            if MODEL_BACKEND in ("gateway", "tunnel"):
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                payload = json.loads(data)
                if payload.get("error"):
                    raise RuntimeError("The model bridge reported a generation error.")
                choices = payload.get("choices") or []
                piece = ((choices[0].get("delta") or {}).get("content") if choices else "")
                if piece:
                    yield piece
                continue
            payload = json.loads(line)
            if payload.get("error"):
                raise RuntimeError(payload["error"])
            piece = payload.get("message", {}).get("content", "")
            if piece:
                yield piece
            if payload.get("done"):
                break
    finally:
        response.close()


def maybe_save_memory(user, text):
    patterns = (
        r"\bI (?:am|['’]m) learning\b", r"\bI study\b", r"\bI like\b",
        r"\bI love\b", r"\bI enjoy\b", r"\bI prefer\b",
        r"\bI want to become\b", r"\bmy goal is\b",
    )
    if not any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in patterns):
        return
    if re.search(r"password|passcode|home address|phone number|credit card|bank account", text, re.I):
        return
    detail = re.split(r"[.!?\n]", text, maxsplit=1)[0].strip()
    if not 5 <= len(detail) <= MAX_MEMORY_CHARS:
        return
    exists = Memory.query.filter_by(user_id=user.id, content=detail).first()
    count = Memory.query.filter_by(user_id=user.id).count()
    if not exists and count < 50:
        db.session.add(Memory(user_id=user.id, content=detail))
        db.session.commit()


@app.get("/signup")
def signup():
    if DEPLOYMENT_CONFIG_ERROR:
        return deployment_setup_response()
    if current_user.is_authenticated:
        return redirect(url_for("chat"))
    return render_template("auth.html", mode="signup")


@app.post("/signup")
def signup_post():
    if DEPLOYMENT_CONFIG_ERROR:
        return deployment_setup_response()
    if IS_VERCEL and not hmac.compare_digest(request.form.get("signup_code", ""), SIGNUP_CODE):
        flash("That invite code doesn’t match.", "error")
        return render_template("auth.html", mode="signup"), 403
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    if not re.fullmatch(r"[A-Za-z0-9_]{3,24}", username):
        flash("Choose a username with 3–24 letters, numbers, or underscores.", "error")
        return render_template("auth.html", mode="signup"), 400
    if len(password) < 12:
        flash("Use a password with at least 12 characters.", "error")
        return render_template("auth.html", mode="signup"), 400
    if User.query.filter_by(username=username).first():
        flash("That username is already taken.", "error")
        return render_template("auth.html", mode="signup"), 409
    user = User(username=username)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    login_user(user)
    return redirect(url_for("chat"))


@app.get("/login")
def login():
    if DEPLOYMENT_CONFIG_ERROR:
        return deployment_setup_response()
    if current_user.is_authenticated:
        return redirect(url_for("chat"))
    return render_template("auth.html", mode="login")


@app.post("/login")
def login_post():
    if DEPLOYMENT_CONFIG_ERROR:
        return deployment_setup_response()
    username = request.form.get("username", "").strip()
    user = User.query.filter_by(username=username).first()
    if not user or not user.check_password(request.form.get("password", "")):
        flash("That username and password don’t match.", "error")
        return render_template("auth.html", mode="login"), 401
    login_user(user, remember=False, fresh=True)
    return redirect(url_for("chat"))


@app.post("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


@app.get("/")
@login_required
def chat():
    conversations = Conversation.query.filter_by(user_id=current_user.id).order_by(Conversation.updated_at.desc()).all()
    selected = request.args.get("c", type=int)
    active = None
    if selected:
        active = Conversation.query.filter_by(id=selected, user_id=current_user.id).first_or_404()
    elif conversations:
        active = conversations[0]
    return render_template("chat.html", conversations=conversations, active=active, cloud_mode=MODEL_BACKEND != "ollama")


@app.post("/api/conversations")
@login_required
def new_conversation():
    conversation = Conversation(user_id=current_user.id, title="New chat")
    db.session.add(conversation)
    db.session.commit()
    return jsonify({"id": conversation.id, "url": url_for("chat", c=conversation.id)})


@app.post("/api/chat")
@login_required
def send_message():
    data = request.get_json(silent=True) or {}
    text = str(data.get("message", "")).strip()
    conversation_id = data.get("conversation_id")
    if conversation_id not in (None, ""):
        try:
            conversation_id = int(conversation_id)
        except (TypeError, ValueError):
            return jsonify(error="That chat could not be found. Refresh the page and try again."), 400
        if conversation_id < 1:
            return jsonify(error="That chat could not be found. Refresh the page and try again."), 400
    if not text or len(text) > MAX_MESSAGE_CHARS:
        return jsonify(error=f"Write a message under {MAX_MESSAGE_CHARS} characters."), 400
    conversation = None
    if conversation_id:
        conversation = Conversation.query.filter_by(id=conversation_id, user_id=current_user.id).first()
    if conversation is None:
        conversation = Conversation(user_id=current_user.id, title=text[:48])
        db.session.add(conversation)
        db.session.flush()
    elif conversation.title == "New chat":
        conversation.title = text[:48]

    db.session.add(Message(conversation_id=conversation.id, role="user", content=text))
    conversation.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    maybe_save_memory(current_user, text)

    conversation_id = conversation.id
    conversation_url = url_for("chat", c=conversation_id)
    # Build the plain-data prompt before streaming starts. Flask-SQLAlchemy
    # removes its scoped session when the route returns the streaming response.
    model_messages = build_model_messages(current_user._get_current_object(), conversation)
    reply_length = current_user.reply_length

    @stream_with_context
    def reply_stream():
        answer_parts = []
        try:
            yield "data: " + json.dumps({"type": "start", "conversation_id": conversation_id, "conversation_url": conversation_url}) + "\n\n"
            chunks = stream_model_reply(model_messages, reply_length)
            for piece in chunks:
                if piece:
                    answer_parts.append(piece)
                    yield "data: " + json.dumps({"type": "token", "text": piece}, ensure_ascii=False) + "\n\n"
            answer = "".join(answer_parts).strip() or "I couldn’t form a reply. Try asking in a different way."
            db.session.add(Message(conversation_id=conversation_id, role="assistant", content=answer))
            saved_conversation = db.session.get(Conversation, conversation_id)
            saved_conversation.updated_at = datetime.now(timezone.utc)
            db.session.commit()
            yield "data: " + json.dumps({"type": "done"}) + "\n\n"
        except requests.ConnectionError:
            db.session.rollback()
            app.logger.exception("Could not connect to the configured model service")
            message = "Couldn’t reach the AI service. Try again in a moment."
            yield "data: " + json.dumps({"type": "error", "error": message}) + "\n\n"
        except requests.Timeout:
            db.session.rollback()
            app.logger.warning("The configured model service timed out")
            message = "The model took too long to reply. Check that your Mac is awake and Ollama is ready, then try again."
            yield "data: " + json.dumps({"type": "error", "error": message}) + "\n\n"
        except requests.HTTPError as error:
            db.session.rollback()
            response = error.response
            gateway_error_type = None
            if MODEL_BACKEND == "gateway" and response is not None:
                try:
                    error_payload = response.json()
                    gateway_error = error_payload.get("error", {}) if isinstance(error_payload, dict) else {}
                    if isinstance(gateway_error, dict):
                        gateway_error_type = gateway_error.get("type") or gateway_error.get("code")
                except (ValueError, TypeError):
                    pass
                # Keep logs useful without recording request bodies, credentials,
                # or arbitrary provider error text.
                app.logger.error(
                    "Vercel AI Gateway rejected a request (HTTP %s, error type %s)",
                    response.status_code,
                    gateway_error_type or "unknown",
                )
            else:
                app.logger.exception("Configured model service returned an HTTP error")
            if MODEL_BACKEND == "ollama" and error.response is not None and error.response.status_code == 404:
                message = f"The {MODEL_NAME} model isn’t downloaded yet. In Terminal, run: ollama pull {MODEL_NAME}"
            elif MODEL_BACKEND == "tunnel" and response is not None and response.status_code == 401:
                message = "The Mac model bridge rejected the request. Check that the same private tunnel token is set on Vercel and your Mac."
            elif MODEL_BACKEND == "tunnel":
                message = "Couldn’t reach the Mac model bridge. Check that Ollama, the bridge, and Cloudflare Tunnel are running."
            elif response is not None and response.status_code == 401:
                message = "Vercel AI Gateway rejected the API key (401). Check that AI_GATEWAY_API_KEY is a Gateway API key from the same Vercel team as this project, then redeploy. Never share the key in chat."
            elif response is not None and response.status_code == 403 and gateway_error_type == "access_denied":
                message = "Vercel AI Gateway denied this team’s access (403 access_denied). The request reached Gateway, but Vercel blocked it before the model replied. Check AI Gateway → Logs; if it still fails with a key from this same team, contact Vercel Support and include the failed request time. Don’t share your API key."
            elif response is not None and response.status_code == 403:
                safe_error_type = gateway_error_type if isinstance(gateway_error_type, str) else ""
                safe_error_type = safe_error_type[:40] if re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", safe_error_type) else ""
                detail = f" Gateway category: {safe_error_type}." if safe_error_type else ""
                message = f"Vercel AI Gateway denied the request (403).{detail} Check the Gateway key and team access in Vercel. If those are correct, contact Vercel Support with the failed request time. Don’t share your API key."
            else:
                message = "The AI service returned an error. Check the configured model service and try again."
            yield "data: " + json.dumps({"type": "error", "error": message}) + "\n\n"
        except RuntimeError as error:
            db.session.rollback()
            app.logger.exception("Model configuration or service error")
            if "AI Gateway authentication is missing" in str(error):
                message = "The AI model connection isn’t configured yet. Connect this Vercel project to AI Gateway, or add AI_GATEWAY_API_KEY in Production settings, then redeploy."
            elif "Mac model tunnel is not configured" in str(error):
                message = "The Mac model bridge is not configured yet. Add OLLAMA_TUNNEL_URL and OLLAMA_TUNNEL_TOKEN to Vercel, then redeploy."
            else:
                message = "The AI model returned an error. Check the model settings and try again."
            yield "data: " + json.dumps({"type": "error", "error": message}) + "\n\n"
        except Exception:
            db.session.rollback()
            app.logger.exception("Model reply failed")
            message = "Anthh AI couldn’t finish that reply. Check the model connection and try again."
            yield "data: " + json.dumps({"type": "error", "error": message}) + "\n\n"

    return Response(reply_stream(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })


@app.post("/api/conversations/<int:conversation_id>/delete")
@login_required
def delete_conversation(conversation_id):
    conversation = Conversation.query.filter_by(id=conversation_id, user_id=current_user.id).first_or_404()
    db.session.delete(conversation)
    db.session.commit()
    return jsonify(ok=True)


@app.get("/memories")
@login_required
def memories_page():
    memories = Memory.query.filter_by(user_id=current_user.id).order_by(Memory.id.desc()).all()
    return render_template("memories.html", memories=memories, cloud_mode=MODEL_BACKEND != "ollama")


@app.post("/api/memories")
@login_required
def add_memory():
    data = request.get_json(silent=True) or {}
    content = str(data.get("content", "")).strip()
    if not content or len(content) > MAX_MEMORY_CHARS:
        return jsonify(error=f"Memory must be 1–{MAX_MEMORY_CHARS} characters."), 400
    if re.search(r"password|passcode|home address|phone number|credit card|bank account", content, re.I):
        return jsonify(error="Please don’t save passwords or sensitive contact or payment details."), 400
    if Memory.query.filter_by(user_id=current_user.id).count() >= 50:
        return jsonify(error="You’ve reached the 50 memory limit. Remove one before adding another."), 400
    memory = Memory(user_id=current_user.id, content=content)
    db.session.add(memory)
    db.session.commit()
    return jsonify(id=memory.id, content=memory.content)


@app.post("/api/memories/<int:memory_id>/delete")
@login_required
def delete_memory(memory_id):
    memory = Memory.query.filter_by(id=memory_id, user_id=current_user.id).first_or_404()
    db.session.delete(memory)
    db.session.commit()
    return jsonify(ok=True)


@app.post("/settings")
@login_required
def settings():
    try:
        length = int(request.form.get("reply_length", "160"))
    except ValueError:
        length = 160
    current_user.reply_length = max(48, min(length, 320))
    db.session.commit()
    flash("Reply length saved.", "success")
    return redirect(url_for("chat"))


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify(error="That request is too large."), 413


with app.app_context():
    db.create_all()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=False)
