# Personal Telegram bot on free models

A small bot you run on your own laptop. It talks to free models on OpenRouter and falls back to a local Ollama model when OpenRouter is busy or down.

What it does:
- **Private chat:** ask it anything. It remembers the last 20 messages per chat (`/reset` clears that).
- **Groups you add it to:** it keeps a local log of the messages it can see, answers when you @mention it or reply to it, and `/summarize [n]` sums up the last n messages (topics, decisions, open asks).
- **Locked to you:** only user ids in `ALLOWED_USER_IDS` can use it, and it leaves any group someone else adds it to.

Commands: `/help`, `/summarize [n]`, `/reset`, `/forget` (delete all stored data for that chat), `/backend` (which model answered), `/whoami` (your user id).

Files: `bot.py` (Telegram handlers), `llm.py` (OpenRouter + Ollama fallback), `store.py` (SQLite memory and group log), `.env.example` (settings).

## What this bot can and can't see

This uses the official **Bot API**, so it only sees chats where it is a member or that message it directly. It can't read your personal chats, DMs with other people, or groups it isn't in.

Reading your whole personal account needs a **user client** (Telethon/Pyrogram over MTProto, with your own `api_id` from my.telegram.org) logged in as you. That's possible, but it carries real risk: Telegram can limit or ban accounts that automate a personal login, a leaked session file gives full access to your account, and everyone you chat with has their messages sent to a model they didn't agree to. I built the safe Bot API version. If you want the user-client version anyway, ask and I'll add it as a separate, read-only script.

## 1. Create the bot (Telegram, about 2 minutes)

1. In Telegram, open **@BotFather** and send `/newbot`. Pick a name and a username ending in `bot`.
2. Copy the token it gives you. Treat it like a password.
3. For group summaries, send `/setprivacy` to BotFather, pick your bot, choose **Disable**. Without this the bot only sees commands and mentions in groups. If the bot is already in a group, remove and re-add it after changing this.

## 2. Get an OpenRouter key (free)

1. Sign in at openrouter.ai and create a key under **Keys**.
2. Free models (ids ending in `:free`, or the `openrouter/free` router) cost nothing but have daily request limits and can be busy at peak times. That's what the Ollama fallback is for.
3. Free model providers may log prompts. For a private group, consider leaving `OPENROUTER_API_KEY` empty so everything stays on your laptop with Ollama.

## 3. Run it on Windows (recommended)

Run it in Windows PowerShell, not WSL, so it reaches Ollama on `localhost` without extra networking setup.

```powershell
# one-time: Python 3.11+ from python.org (tick "Add to PATH")
cd path\to\telegram-bot
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
notepad .env        # paste TELEGRAM_BOT_TOKEN and OPENROUTER_API_KEY
```

Fallback model (Ollama for Windows already installed):

```powershell
ollama pull qwen2.5:3b
```

`qwen2.5:3b` fits in your RTX 2050's 4 GB. Your `qwen2.5-coder:3b` also works, but the general model is better at chat and summaries.

Start the bot:

```powershell
python bot.py
```

Then in Telegram:
1. Send `/whoami` to your bot and copy your user id.
2. Put it in `.env` as `ALLOWED_USER_IDS=123456789`, stop the bot (Ctrl+C) and start it again.
3. Send it a message. Add it to a group, chat a bit, then send `/summarize`.

## Running in WSL instead

```bash
cd ~/telegram-bot
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env && nano .env
python bot.py
```

With WSL's default networking, `localhost` inside WSL is not Windows, so Ollama on Windows won't be reached. Either run Ollama inside WSL too, or add `networkingMode=mirrored` under `[wsl2]` in `%UserProfile%\.wslconfig` and run `wsl --shutdown`.

## Notes

- The bot only works while the script runs. It uses long polling, so no public URL or port forwarding is needed.
- Data lives in `bot.db` next to the script. `/forget` in a chat deletes that chat's data. Deleting the file wipes everything.
- The bot only sees group messages sent after it joined.
- Never commit `.env` (it's in `.gitignore`). If the token leaks, send `/revoke` to BotFather.
- To try other free models in order, set `OPENROUTER_MODELS=model-a:free,model-b:free`. Check `/backend` to see which one answered.
