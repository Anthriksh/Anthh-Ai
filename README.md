# Anthh AI

A private, local-first AI chat workspace for macOS. It has a polished browser UI, local accounts, SQLite chat history, adjustable replies, and editable long-term memories. Ollama runs the Qwen3.5 4B model on the same Mac; prompts are not sent to a hosted inference service.

## Features

- Local username/password accounts with securely hashed passwords.
- SQLite database for accounts, conversations, messages, settings, and memories.
- Streaming replies from a locally running Ollama model.
- Adjustable answer length, conversation deletion, and reviewable memories.
- Responsive chat interface, starter prompts, and CSRF-protected requests.

## Install Ollama and the model

1. Download and install Ollama for Mac from [ollama.com/download](https://ollama.com/download), then open the Ollama app.
2. In Terminal, download the Qwen3.5 4B model:

   ```bash
   ollama pull qwen3.5:4b
   ```

The model download is about 3.3–4.0 GB. The DeepSeek-V3.2 model we tried earlier has 685B parameters and is far too large to run on a MacBook Air. Qwen3.5 4B is a smaller local compromise; it will not match ChatGPT's largest hosted models, and speed depends on your Mac's memory.

## Run Anthh AI

Open Terminal in your `Ollama` project folder. Set up the app's Python environment and dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create `.env` from `.env.example` if you don't already have one. Set a private random `SECRET_KEY` and keep it the same between restarts. Set `MODEL_NAME=qwen3.5:4b` and `OLLAMA_URL=http://127.0.0.1:11434`. No Hugging Face token is needed. If you previously made one for the app, remove its `HF_TOKEN` line from `.env`; you can revoke that token in Hugging Face settings if you no longer use it.

Start the app:

```bash
python3 app.py
```

Open <http://127.0.0.1:5000> and sign in. Ollama must be running for the chat to respond. If Anthh AI says the model isn't downloaded, run `ollama pull qwen3.5:4b` in a separate Terminal window.

## Data and privacy

The SQLite file `localmind.sqlite3` stays beside `app.py` and stores account names, password hashes, chats, settings, and memories. Inference runs through the Ollama service on `127.0.0.1`; prompts and memories are not sent to a hosted model provider. Do not save passwords or other sensitive details as AI memories.

This app is configured for personal use on your Mac, not for public internet hosting. Public deployment would need a different security and model-serving setup.
