import asyncio
import logging
from collections.abc import Awaitable, Callable

from aiogram import Bot, F
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, ForceReply, KeyboardButton, Message, ReplyKeyboardMarkup
from sqlalchemy.dialects.postgresql import insert
from app.ai import reply
from app.db import Session
from app.models import AdminSetting, User
from app.mood import MOODS, MOOD_BUTTON, ask_mood, mood_keyboard

RENAME_BUTTON = "✏️ Ismni o‘zgartirish"
log = logging.getLogger(__name__)
REMINDER_SECONDS = 60
pending_reminders: dict[int, asyncio.Task] = {}
NAME_REMINDER = "Iltimos, tayyor bo‘lganingizda ismingizni yozing 🙂"
RENAME_PROMPT = "Yangi ismingizni yozing (1–80 belgi)."

profile_keyboard = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text=RENAME_BUTTON), KeyboardButton(text=MOOD_BUTTON)]],
    resize_keyboard=True,
    is_persistent=True,
)


def is_reply_to_name_prompt(message: Message, bot: Bot) -> bool:
    prompt = message.reply_to_message
    return bool(
        prompt and prompt.from_user and prompt.from_user.id == bot.id
        and prompt.text in (RENAME_PROMPT, NAME_REMINDER)
    )


def cancel_reminder(user_id: int):
    task = pending_reminders.pop(user_id, None)
    if task:
        task.cancel()


def schedule_reminder(user_id: int, notify: Callable[[], Awaitable[object]]):
    cancel_reminder(user_id)

    async def remind():
        try:
            await asyncio.sleep(REMINDER_SECONDS)
            await notify()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("Eslatma yuborilmadi: %s", type(exc).__name__)
        finally:
            if pending_reminders.get(user_id) is asyncio.current_task():
                pending_reminders.pop(user_id, None)

    pending_reminders[user_id] = asyncio.create_task(remind())


async def ask_name(message: Message):
    user_id = message.from_user.id
    await message.answer(
        RENAME_PROMPT,
        reply_markup=ForceReply(input_field_placeholder="Ismingiz"),
    )

    async def remind_name():
        return await message.answer(
            NAME_REMINDER,
            reply_markup=ForceReply(input_field_placeholder="Ismingiz"),
        )

    schedule_reminder(user_id, remind_name)


async def prompt_mood(message: Message):
    await ask_mood(message)

    async def remind_mood():
        return await message.answer(
            "Tayyor bo‘lganingizda, iltimos, hozirgi kayfiyatingizni tanlang 🙂",
            reply_markup=mood_keyboard,
        )

    schedule_reminder(message.from_user.id, remind_mood)


async def save_name(message: Message, raw_name: str):
    name = " ".join(raw_name.split())
    if not 1 <= len(name) <= 80:
        await ask_name(message)
        return

    sender = message.from_user
    query = insert(User).values(
        telegram_id=sender.id, username=sender.username, name=name,
    )
    query = query.on_conflict_do_update(
        index_elements=[User.telegram_id],
        set_={"name": query.excluded.name, "username": query.excluded.username},
    )
    async with Session.begin() as session:
        await session.execute(query)
    cancel_reminder(sender.id)
    await message.answer(f"✅ Ismingiz yangilandi: {name}", reply_markup=profile_keyboard)
    await prompt_mood(message)


async def name_reply(message: Message):
    await save_name(message, message.text or "")


async def name_command(message: Message, command: CommandObject):
    await save_name(message, command.args or "")


async def choose_mood(query: CallbackQuery):
    message = query.message
    choice = (query.data or "").partition(":")[2]

    if (
        not isinstance(message, Message)
        or message.chat.type != "private"
        or choice not in MOODS
    ):
        await query.answer()
        return

    statement = insert(AdminSetting).values(
        key=f"mood:{query.from_user.id}",
        value=choice,
    )
    async with Session.begin() as session:
        await session.execute(
            statement.on_conflict_do_update(
                index_elements=[AdminSetting.key],
                set_={"value": statement.excluded.value},
            )
        )

    cancel_reminder(query.from_user.id)
    await query.answer("Kayfiyat saqlandi")

    answer, source = await reply(
        f"Foydalanuvchi hozirgi kayfiyatini «{MOODS[choice][0]}» deb belgiladi. "
        "Unga o‘zbek tilida, tanloviga mos qisqa javob yoz. "
        "Suhbatni davom ettirish uchun bitta tabiiy savol ber.",
        mood=choice,
    )

    if source != "gemini":
        await message.answer(
            "Kayfiyatingiz saqlandi. Gemini hozir javob bera olmadi. "
            "Birozdan keyin yana urinib ko‘ring.",
            reply_markup=profile_keyboard,
        )
        return

    await message.answer(answer, reply_markup=profile_keyboard)

def register_profile_handlers(dispatcher):
    private_user = (F.chat.type == "private", F.from_user, ~F.from_user.is_bot)
    dispatcher.callback_query.register(choose_mood, F.data.startswith("mood:"))
    dispatcher.message.register(prompt_mood, *private_user, F.text == MOOD_BUTTON)
    dispatcher.message.register(ask_name, *private_user, F.text == RENAME_BUTTON)
    dispatcher.message.register(name_command, *private_user, Command("ism"))
    dispatcher.message.register(
        name_reply, *private_user, F.text, is_reply_to_name_prompt,
    )
