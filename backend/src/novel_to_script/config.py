"""应用配置"""

import os

from dotenv import load_dotenv

load_dotenv()

# 默认接入本地 GPU Broker(:9988, OpenAI 兼容接口)，可用环境变量覆盖。
# LLM_BASE_URL 形如 http://127.0.0.1:9988/v1 —— OpenAI SDK 会自动追加 /chat/completions。
DEEPSEEK_BASE_URL = os.getenv("LLM_BASE_URL", "http://127.0.0.1:9988/v1")
DEEPSEEK_MODEL = os.getenv("LLM_MODEL", "ornith-1.5-9b")
# Broker 不校验 key；真实 key 仍按用户存于数据库，由 UI 填写（填任意非空串即可）。
DEEPSEEK_API_KEY = os.getenv("LLM_API_KEY", "")  # Legacy — now per-user in DB

# 单次 LLM 请求超时(秒)。本地 9B 推理模型生成大 JSON 很慢，SDK 默认 600s 会顶不住。
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "1800"))
# 每次发给模型的章节数。本地模型越小越应调小(2)，单批更快、不易超时；默认 2。
LLM_BATCH_SIZE = int(os.getenv("LLM_BATCH_SIZE", "2"))
# 每批累计的最大正文字数。超过则本批不再追加章节（长章会自动退化为 batch=1），避免单批 prompt 过大导致极慢。
LLM_BATCH_MAX_CHARS = int(os.getenv("LLM_BATCH_MAX_CHARS", "4000"))
# 单个章节超过此字数时，自动按段落切成子块分别转换再合并（0=关闭，默认关闭）。
# 实测：对 5300 字这类章，切块反而更慢(总输出更多)，故默认关；仅在超大章怕截断时手动设小值开启。
LLM_CHUNK_CHARS = int(os.getenv("LLM_CHUNK_CHARS", "0"))

# 每个用户的 API Key 存储在数据库中


async def _ensure_column():
    """确保 users 表有 api_key 列（兼容旧数据库）"""
    from novel_to_script.database import get_db
    db = await get_db()
    try:
        await db.execute("ALTER TABLE users ADD COLUMN api_key TEXT DEFAULT ''")
        await db.commit()
    except Exception:
        pass  # column already exists
    finally:
        await db.close()


async def get_api_key(user_id: int) -> str | None:
    """获取指定用户的 API Key。"""
    from novel_to_script.database import get_db
    db = await get_db()
    try:
        cur = await db.execute("SELECT api_key FROM users WHERE id = ?", (user_id,))
        row = await cur.fetchone()
        return row["api_key"] if row and row["api_key"] else None
    finally:
        await db.close()


async def set_api_key(user_id: int, key: str) -> None:
    """设置指定用户的 API Key。"""
    await _ensure_column()
    from novel_to_script.database import get_db
    db = await get_db()
    try:
        await db.execute("UPDATE users SET api_key = ? WHERE id = ?", (key, user_id))
        await db.commit()
    finally:
        await db.close()


async def has_api_key(user_id: int) -> bool:
    """检查指定用户是否已设置 API Key。"""
    from novel_to_script.database import get_db
    await _ensure_column()
    db = await get_db()
    try:
        cur = await db.execute("SELECT api_key FROM users WHERE id = ?", (user_id,))
        row = await cur.fetchone()
        return bool(row and row["api_key"])
    finally:
        await db.close()
