# Anthh AI

Anthh AI is a personal AI chat workspace with accounts, conversation history, and editable long-term memories. It can run locally with Ollama, or as a hosted Vercel app with a PostgreSQL database and Vercel AI Gateway.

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

Before using the hosted app, attach a PostgreSQL database to the project (for example, a Neon project) and connect Vercel AI Gateway. In the Anthh AI Vercel project, add these Environment Variables for Production and Preview:

- `DATABASE_URL`: the PostgreSQL connection URL from the database provider. Use its pooled connection URL when offered.
- `SECRET_KEY`: a long random secret used to protect sign-in sessions.
- `SIGNUP_CODE`: a private invite code that you keep to yourself. New account creation requires it.
- `MODEL_BACKEND`: `gateway`
- `MODEL_NAME`: `nvidia/nemotron-3.5-lightning-free` (listed as a free model; free usage can have stricter limits and availability can change).
- `AI_GATEWAY_URL`: `https://ai-gateway.vercel.sh/v1`

Vercel AI Gateway can use the Vercel project OIDC token. If the project’s Gateway connection does not provide that token, add `AI_GATEWAY_API_KEY` as a private Vercel environment variable. Never put database URLs, session secrets, invite codes, or Gateway keys in GitHub or in browser code. Redeploy after adding environment variables.

On the first visit, create your account using the invite code. Keep the code private; anyone who knows it can try to create an account. The project doesn’t have email verification or password recovery yet.

## Cloud data and privacy

In hosted mode, account names and password hashes, chats, settings, and memories are saved in the PostgreSQL database. The prompt and up to 20 saved memories are sent to the selected hosted AI model to create a reply. Avoid entering passwords, home addresses, phone numbers, payment details, or other sensitive information. The user can delete chats and saved memories from Anthh AI, but database backups may follow the database provider’s retention rules.

The free model is a practical no-cost starting point, not a promise of ChatGPT-level quality, speed, or uptime. Model availability and free-tier limits can change. Do not enable paid model usage or add billing details unless you and a parent/guardian have reviewed the pricing and agreed to it.

## Notes

- The local SQLite database is not migrated to Vercel. The hosted app starts with a fresh database for new users.
- The local Ollama mode remains available and does not send prompts to Vercel AI Gateway.
- Vercel Functions have temporary local storage, so the hosted app requires the configured PostgreSQL database for persistent user data.
