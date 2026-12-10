# Anthh AI

Anthh AI is a personal AI chat workspace with accounts, conversation history, and editable long-term memories. It can run locally with Ollama, or as a Vercel app with PostgreSQL and either a hosted model or an authenticated bridge to Ollama on your Mac.

## Run locally on your Mac

Install Ollama from [ollama.com/download](https://ollama.com/download), open the Ollama app, and download the model:

```bash
ollama pull qwen3.5:4b
```

From this project folder, create the Python environment and install dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Copy `.env.example` to `.env`, set a private random `SECRET_KEY`, and keep the local settings as:

```env
MODEL_BACKEND=ollama
MODEL_NAME=qwen3.5:4b
OLLAMA_URL=http://127.0.0.1:11434
COOKIE_SECURE=0
```

Start the app:

```bash
python3 app.py
```

Open <http://127.0.0.1:5000>. Ollama must be open for replies to work. Local accounts, chats, and memories are stored in `localmind.sqlite3` beside the app.

## Deploy as a separate Vercel project

This is a separate project from the Anthh Studios portfolio. Import the `Anthriksh/Anthh-Ai` repository into a **new** Vercel project and leave the root directory as `.`. Vercel detects the Flask app from `app.py`; no custom build command is needed.

Before using the hosted app, attach a PostgreSQL database to the project (for example, a Neon project). In the Anthh AI Vercel project, set these server-side Environment Variables for Production and Preview:

- `DATABASE_URL`: the PostgreSQL connection URL from the database provider. Use its pooled connection URL when offered.
- `SECRET_KEY`: a long random secret used to protect sign-in sessions.
- `SIGNUP_CODE`: a private invite code that you keep to yourself. New account creation requires it.
- `MODEL_BACKEND`: `tunnel` to use Ollama on your Mac, or `gateway` to use Vercel AI Gateway.
- For `gateway`: `MODEL_NAME=nvidia/nemotron-3.5-lightning-free` and `AI_GATEWAY_URL=https://ai-gateway.vercel.sh/v1`.
- For `tunnel`: `MODEL_NAME=qwen3.5:4b`, `OLLAMA_TUNNEL_URL` set to the current Cloudflare HTTPS URL, and `OLLAMA_TUNNEL_TOKEN` set to the same private token as on your Mac.

For Gateway mode, Vercel can use the project OIDC token. If the project connection does not provide it, add `AI_GATEWAY_API_KEY` as a private Vercel environment variable. Never put database URLs, session secrets, invite codes, model tokens, tunnel URLs, or tunnel tokens in browser code or GitHub. Redeploy after changing environment variables.

### Mac-hosted Ollama bridge

The `ollama_bridge.py` service listens only on `127.0.0.1:5001`, requires the shared bearer token, and forwards requests to Ollama on `127.0.0.1:11434`. Start Ollama and the bridge on the Mac, then point a Cloudflare Quick Tunnel at port 5001:

```bash
python3 ollama_bridge.py
cloudflared tunnel --url http://127.0.0.1:5001
```

Keep the bridge and tunnel running, and keep the Mac awake. The tunnel URL is temporary; update `OLLAMA_TUNNEL_URL` in Vercel and redeploy if it changes. The browser continues to call the same-origin `/api/chat` route; Vercel sends requests to the tunnel server-to-server, so no browser CORS setup or browser-side secret is needed. Quick Tunnels are intended for testing/development, not always-on production hosting.

On the first visit, create your account using the invite code. Keep the code private; anyone who knows it can try to create an account. The project doesn’t have email verification or password recovery yet.

## Cloud data and privacy

In hosted mode, account names and password hashes, chats, settings, and memories are saved in the PostgreSQL database. The prompt and up to 20 saved memories go to the selected model service: Vercel AI Gateway in Gateway mode, or your Mac through the authenticated tunnel in tunnel mode. Avoid entering passwords, home addresses, phone numbers, payment details, or other sensitive information. The user can delete chats and saved memories from Anthh AI, but database backups may follow the database provider’s retention rules.

The free model is a practical no-cost starting point, not a promise of ChatGPT-level quality, speed, or uptime. Model availability and free-tier limits can change. Do not enable paid model usage or add billing details unless you and a parent/guardian have reviewed the pricing and agreed to it.

## Notes

- The local SQLite database is not migrated to Vercel. The hosted app starts with a fresh database for new users.
- The local Ollama mode remains available and does not send prompts to Vercel AI Gateway.
- Vercel Functions have temporary local storage, so the hosted app requires the configured PostgreSQL database for persistent user data.
