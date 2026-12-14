"""Personal Telegram bot on free models.

- Private chat: talk to the model; it remembers the last MEMORY_TURNS messages.
- Groups you add it to: it keeps a local log of messages it can see, answers when
  you @mention it or reply to it, and /summarize sums up recent messages.
Only user ids in ALLOWED_USER_IDS can use it.
"""
import logging
import os
from datetime import datetime

from dotenv import load_dotenv
from telegram import Update
from telegram.constants import ChatAction, ChatType
from telegram.ext import (Application, ChatMemberHandler, CommandHandler, ContextTypes,
                          MessageHandler, filters)

from llm import LLM
from store import Store

load_dotenv()
logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
for _n in ("httpx", "httpx2"):  # these log request URLs, which contain the bot token
    logging.getLogger(_n).setLevel(logging.WARNING)
log = logging.getLogger("bot")

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
ALLOWED = {int(x) for x in os.environ.get("ALLOWED_USER_IDS", "").replace(" ", "").split(",") if x}
MEMORY_TURNS = int(os.environ.get("MEMORY_TURNS", "20"))
SUMMARY_DEFAULT = int(os.environ.get("SUMMARY_DEFAULT", "100"))
SUMMARY_MAX = 500
TG_LIMIT = 4000

SYSTEM_PROMPT = (
    "You are a concise personal assistant inside Telegram. Answer in plain text, short paragraphs, "
    "no markdown tables. If you don't know, say so."
)
SUMMARY_PROMPT = (
    "Summarise this Telegram group conversation for someone who missed it. Give: 1) the main topics "
    "in a few bullets, 2) any decisions made, 3) open questions or things someone asked the reader "
    "to do, with who asked. Be brief. Use names as shown."
)

store = Store(os.environ.get("DB_PATH", "bot.db"))
llm = LLM(
    openrouter_key=os.environ.get("OPENROUTER_API_KEY", ""),
    openrouter_models=[m.strip() for m in os.environ.get("OPENROUTER_MODELS", "openrouter/free").split(",") if m.strip()],
    ollama_base_url=os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1"),
    ollama_model=os.environ.get("OLLAMA_MODEL", ""),
)


def allowed(update: Update) -> bool:
    user = update.effective_user
    return bool(user and user.id in ALLOWED)


def name_of(update: Update) -> str:
    u = update.effective_user
    if not u:
        return "someone"
    return u.full_name or u.username or str(u.id)


async def send_long(update: Update, text: str):
    for i in range(0, len(text), TG_LIMIT):
        await update.effective_message.reply_text(text[i:i + TG_LIMIT])


async def ask_model(update: Update, context: ContextTypes.DEFAULT_TYPE, messages: list[dict]) -> str | None:
    await context.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
    try:
        return await llm.chat(messages)
    except Exception as e:
        log.error("model call failed: %s", e)
        await update.effective_message.reply_text(
            "No model answered just now (free models can be rate-limited). Try again in a minute."
        )
        return None


# ---------- commands ----------

async def cmd_whoami(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Works for anyone, so you can find the id to put in ALLOWED_USER_IDS.
    await update.effective_message.reply_text(
        f"Your user id: {update.effective_user.id}\nThis chat id: {update.effective_chat.id}"
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    await update.effective_message.reply_text(
        "Private chat: just send a message.\n"
        "Groups: @mention me or reply to me.\n\n"
        "/summarize [n] - sum up the last n group messages (default %d)\n"
        "/reset - forget our conversation in this chat\n"
        "/forget - delete everything stored for this chat, including the group log\n"
        "/backend - which model answered last\n"
        "/whoami - show your user id" % SUMMARY_DEFAULT
    )


async def cmd_reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    store.reset_memory(update.effective_chat.id)
    await update.effective_message.reply_text("Memory for this chat cleared.")


async def cmd_forget(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    store.forget_chat(update.effective_chat.id)
    await update.effective_message.reply_text("Everything stored for this chat is deleted.")


async def cmd_backend(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    chain = " -> ".join(f"{n}:{m}" for n, _, m in llm.backends)
    await update.effective_message.reply_text(f"Order tried: {chain}\nLast answer from: {llm.last_used or 'none yet'}")


async def cmd_summarize(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    chat = update.effective_chat
    if chat.type == ChatType.PRIVATE:
        await update.effective_message.reply_text("Add me to a group, then run /summarize there.")
        return
    n = SUMMARY_DEFAULT
    if context.args and context.args[0].isdigit():
        n = max(5, min(int(context.args[0]), SUMMARY_MAX))
    rows = store.recent_log(chat.id, n)
    if len(rows) < 3:
        await update.effective_message.reply_text(
            "I haven't seen enough messages here yet. I only see messages sent after I joined, "
            "and only all of them if privacy mode is off in BotFather."
        )
        return
    transcript = "\n".join(
        f"[{datetime.fromtimestamp(ts).strftime('%d %b %H:%M')}] {author}: {text}" for author, text, ts in rows
    )
    answer = await ask_model(update, context, [
        {"role": "system", "content": SUMMARY_PROMPT},
        {"role": "user", "content": transcript},
    ])
    if answer:
        await send_long(update, f"Summary of the last {len(rows)} messages:\n\n{answer}")


# ---------- messages ----------

async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    text = msg.text or ""
    is_private = chat.type == ChatType.PRIVATE

    if is_private:
        if not allowed(update):
            await msg.reply_text("This is a private bot.")
            return
        history = store.history(chat.id, MEMORY_TURNS)
        store.add(chat.id, "user", text)
        answer = await ask_model(update, context, [{"role": "system", "content": SYSTEM_PROMPT}, *history,
                                                   {"role": "user", "content": text}])
        if answer:
            store.add(chat.id, "assistant", answer)
            await send_long(update, answer)
        return

    # Group: decide whether this message is addressed to the bot.
    me = context.bot.username
    mentioned = bool(me) and f"@{me}".lower() in text.lower()
    replied_to_me = bool(msg.reply_to_message and msg.reply_to_message.from_user
                         and msg.reply_to_message.from_user.id == context.bot.id)

    if not ((mentioned or replied_to_me) and allowed(update)):
        store.add(chat.id, "log", text, author=name_of(update))
        return

    question = text.replace(f"@{me}", "").strip() if me else text
    store.add(chat.id, "user", question, author=name_of(update))
    recent = store.recent_log(chat.id, 30)
    context_block = "\n".join(f"{a}: {t}" for a, t, _ in recent[:-1])
    answer = await ask_model(update, context, [
        {"role": "system", "content": SYSTEM_PROMPT + " You are in a group chat. Recent messages:\n" + context_block},
        {"role": "user", "content": f"{name_of(update)}: {question}"},
    ])
    if answer:
        store.add(chat.id, "assistant", answer)
        await send_long(update, answer)


async def on_added(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Leave any group that someone outside ALLOWED_USER_IDS adds the bot to."""
    change = update.my_chat_member
    if change.new_chat_member.status in ("member", "administrator") and change.from_user.id not in ALLOWED:
        log.info("Leaving chat %s: added by non-allowed user %s", change.chat.id, change.from_user.id)
        await context.bot.leave_chat(change.chat.id)


def main():
    if not TOKEN:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set. Copy .env.example to .env and fill it in.")
    if not ALLOWED:
        log.warning("ALLOWED_USER_IDS is empty: nobody can use the bot. Send /whoami to get your id.")
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("whoami", cmd_whoami))
    app.add_handler(CommandHandler(["start", "help"], cmd_help))
    app.add_handler(CommandHandler("reset", cmd_reset))
    app.add_handler(CommandHandler("forget", cmd_forget))
    app.add_handler(CommandHandler("backend", cmd_backend))
    app.add_handler(CommandHandler(["summarize", "summarise"], cmd_summarize))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(ChatMemberHandler(on_added, ChatMemberHandler.MY_CHAT_MEMBER))
    log.info("Bot running. Press Ctrl+C to stop.")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
