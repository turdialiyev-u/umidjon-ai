import asyncio
import logging
from datetime import timedelta

from aiogram.types import InlineKeyboardMarkup
from sqlalchemy import String, cast, literal, select
from sqlalchemy.dialects.postgresql import insert

from app.config import settings
from app.db import Session
from app.history import button
from app.models import AdminSetting, Conversation, User, now

log = logging.getLogger(__name__)
NOTICE_PREFIX = "conversation_notice:"
IDLE_TIME = timedelta(minutes=5)
CHECK_SECONDS = 15


def notice_key(conversation_id):
    return f"{NOTICE_PREFIX}{conversation_id}"


async def mark_replied(session, conversation_id):
    conversation = await session.get(Conversation, conversation_id, with_for_update=True)
    if conversation is None:
        return False

    conversation.last_seen_at = now()
    statement = insert(AdminSetting).values(key=notice_key(conversation_id), value="pending")
    await session.execute(statement.on_conflict_do_nothing(index_elements=[AdminSetting.key]))
    return True


async def notify_one(bot):
    async with Session.begin() as session:
        row = (await session.execute(
            select(Conversation, User, AdminSetting)
            .join(User, User.id == Conversation.user_id)
            .join(
                AdminSetting,
                AdminSetting.key == literal(NOTICE_PREFIX) + cast(Conversation.id, String),
            )
            .where(Conversation.last_seen_at <= now() - IDLE_TIME)
            .order_by(Conversation.last_seen_at, Conversation.id)
            .limit(1)
            .with_for_update(of=Conversation, skip_locked=True)
        )).first()
        if row is None:
            return False

        conversation, user, notice = row
        name = user.name or user.username or "Ismi kiritilmagan"
        username = f"@{user.username}\n" if user.username else ""
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            button("💬 Yozishmalarni ochish", f"thread:away:0:{conversation.id}:0"),
        ]])
        await asyncio.wait_for(
            bot.send_message(
                settings.admin_id,
                f"🔔 Suhbat 5 daqiqadan beri faol emas.\n\n{name}\n"
                f"{username}Telegram ID: {user.telegram_id}",
                reply_markup=keyboard,
            ),
            timeout=10,
        )
        await session.delete(notice)
        return True


async def run_notices(bot):
    while True:
        try:
            while await notify_one(bot):
                pass
        except Exception as exc:
            log.warning("Suhbat bildirishnomasi kechikdi: %s", type(exc).__name__)
        await asyncio.sleep(CHECK_SECONDS)
