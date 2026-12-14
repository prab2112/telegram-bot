"""SQLite storage: per-chat memory and a log of group messages for /summarize."""
import sqlite3
import time


class Store:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                role TEXT NOT NULL,          -- user | assistant | log
                author TEXT,
                text TEXT NOT NULL,
                ts REAL NOT NULL
            )"""
        )
        self.db.execute("CREATE INDEX IF NOT EXISTS idx_chat ON messages(chat_id, id)")
        self.db.commit()

    def add(self, chat_id: int, role: str, text: str, author: str | None = None):
        self.db.execute(
            "INSERT INTO messages(chat_id, role, author, text, ts) VALUES (?,?,?,?,?)",
            (chat_id, role, author, text, time.time()),
        )
        self.db.commit()

    def history(self, chat_id: int, limit: int) -> list[dict]:
        """Last `limit` user/assistant turns, oldest first, ready for the model."""
        rows = self.db.execute(
            "SELECT role, author, text FROM messages WHERE chat_id=? AND role IN ('user','assistant') "
            "ORDER BY id DESC LIMIT ?",
            (chat_id, limit),
        ).fetchall()
        out = []
        for role, author, text in reversed(rows):
            content = f"{author}: {text}" if role == "user" and author else text
            out.append({"role": role, "content": content})
        return out

    def recent_log(self, chat_id: int, limit: int) -> list[tuple[str, str, float]]:
        """Last `limit` messages seen in a chat (all people), oldest first."""
        rows = self.db.execute(
            "SELECT author, text, ts FROM messages WHERE chat_id=? AND role IN ('log','user') "
            "ORDER BY id DESC LIMIT ?",
            (chat_id, limit),
        ).fetchall()
        return list(reversed(rows))

    def reset_memory(self, chat_id: int):
        self.db.execute("DELETE FROM messages WHERE chat_id=? AND role IN ('user','assistant')", (chat_id,))
        self.db.commit()

    def forget_chat(self, chat_id: int):
        self.db.execute("DELETE FROM messages WHERE chat_id=?", (chat_id,))
        self.db.commit()
