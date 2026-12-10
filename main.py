import asyncio
import logging
from datetime import timedelta
from contextlib import suppress
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select, func, delete
from app.config import settings
from app.db import Session, engine
from app.models import  User, Conversation, MessageRecord, ImportantMessage, AdminSetting, BusinessConnection, now
from app.history import inbox, transcript
from app.conversation_notice import mark_replied, notice_key, run_notices
from app.ai import reply
from app.mood import MOODS
from app.profile import (ask_name, cancel_reminder, profile_keyboard, prompt_mood,
                         register_profile_handlers, save_name)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger('personalai')
dp = Dispatcher()
register_profile_handlers(dp)

def menu():
    items = [('👥 Men yo‘qligimda','away'),('📜 Suhbatlar tarixi','history'),('✉️ Shaxsiy xabar','direct'),('📢 Umumiy xabar','broadcast'),('🔔 Muhim xabarlar','important'),('📊 Statistika','stats'),('⚙️ Sozlamalar','settings')]
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t,callback_data='admin:'+k)] for t,k in items])

async def setting(session, key, default):
    v = await session.get(AdminSetting, key)
    return v.value if v else default

async def save_setting(session, key, value):
    v = await session.get(AdminSetting, key)
    if v: v.value = value
    else: session.add(AdminSetting(key=key,value=value))

async def get_user(session, tg):
    user = await session.scalar(select(User).where(User.telegram_id==tg.id))
    if user is None:
        user = User(telegram_id=tg.id,username=tg.username)
        session.add(user)
        await session.flush()
    else:
        user.username=tg.username
    return user

async def get_conv(session,user,chat_id,channel='bot',business_id=''):
    q=select(Conversation).where(Conversation.chat_id==chat_id,Conversation.channel==channel,Conversation.business_connection_id==business_id)
    conv=await session.scalar(q)
    if conv is None:
        conv=Conversation(user_id=user.id,chat_id=chat_id,channel=channel,business_connection_id=business_id)
        session.add(conv)
        await session.flush()
    conv.last_seen_at=now()
    return conv

business_followups: dict[tuple[str, int], asyncio.Task] = {}

ATTACHMENTS = (
    ("photo", "Rasm", "Rasm keldi 👍"),
    ("document", "Fayl", "Fayl keldi 👍"),
    ("video", "Video", "Video keldi 👍"),
    ("voice", "Ovozli xabar", "Ovozli xabar keldi 👍"),
    ("audio", "Audio", "Audio keldi 👍"),
    ("animation", "GIF", "GIF keldi 🙂"),
    ("sticker", "Stiker", "Stiker keldi 🙂"),
)


def cancel_business_followup(key: tuple[str, int]) -> None:
    task = business_followups.pop(key, None)
    if task is not None:
        task.cancel()

async def followup_is_current(session, business_id, conv_id, reply_id):
    if not settings.business_enabled:
        return False

    if await setting(session, "mode", "away") != "away":
        return False

    connection = await session.get(BusinessConnection, business_id)
    if not connection or not connection.enabled or not connection.can_reply:
        return False

    conversation = await session.get(Conversation, conv_id)
    if conversation is None:
        return False

    if conversation.paused_until and conversation.paused_until > now():
        return False

    latest_message_id = await session.scalar(
        select(func.max(MessageRecord.id)).where(
            MessageRecord.conversation_id == conv_id
        )
    )
    return latest_message_id == reply_id

def schedule_business_followup(
    bot, business_id, chat_id, conv_id, reply_id, context, mood
):
    key = (business_id, chat_id)
    cancel_business_followup(key)

    async def send_followup():
        try:
            await asyncio.sleep(60)

            async with Session() as session:
                if not await followup_is_current(
                    session, business_id, conv_id, reply_id
                ):
                    return

            answer, source = await reply(
                "Oxirgi yozishmadan ochiq qolgan mavzuni olib, bitta qisqa "
                "va tabiiy davom savoli yoz. Har safar mavzuga mos yangi "
                "ibora tanla. Xushmuomala bo‘l va doim «siz» deb murojaat qil. "
                "Jimlikni xafalik deb talqin qilma. Odam xayrlashgan yoki "
                "gaplashishni istamasligini aytgan bo‘lsa, faqat SKIP yoz.",
                context,
                mood=mood,
                tone="Qayta salomlashma. Faqat bitta qisqa jumla yoz.",
            )

            answer = answer.strip()
            if source != "gemini" or not answer:
                return
            if answer.strip("` .*!\n").upper() == "SKIP":
                return

            async with Session() as session:
                if not await followup_is_current(
                    session, business_id, conv_id, reply_id
                ):
                    return

                await bot.send_message(
                    chat_id, answer, business_connection_id=business_id
                )
                if await mark_replied(session, conv_id):
                    session.add(MessageRecord(
                        conversation_id=conv_id,
                        direction="out",
                        text=answer,
                        source="followup",
                    ))
                    await session.commit()

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("Suhbat eslatmasi yuborilmadi: %s", type(exc).__name__)
        finally:
            if business_followups.get(key) is asyncio.current_task():
                business_followups.pop(key, None)

    business_followups[key] = asyncio.create_task(send_followup())


def business_tone(previous_replies: int) -> str:
    if previous_replies == 0:
        return (
            "Bu suhbatdagi birinchi javob. Xabar «Assalomu alaykum» yoki "
            "shunga o‘xshash salom bilan boshlangan bo‘lsa, "
            "«Va alaykum assalom!» deb javob ber. «Salom»ga «Salom!» de. "
            "Salomlashmagan bo‘lsa, «Salom!» deb darrov masalasiga o‘t. "
            "Bu avtomatik javob ekanini bir marta tabiiy ayt. "
            "Faqat salomlashgan bo‘lsa, nima masalada yordam kerakligini "
            "so‘ra. Natijani kafolatlama. Ikki qisqa jumlagacha yoz."
        )

    if previous_replies < 3:
        return (
            "Qayta salomlashma. Oxirgi gapga 1–2 qisqa, tabiiy jumla yoz. "
            "Har javobni savol bilan tugatma."
        )

    return (
        "Suhbatdagi aniq tafsilotni olib davom et. Odam quvnoq bo‘lsa, "
        "uning aynan o‘sha gapidan topqir hazil chiqar yoki oldingi hazilga qayt. "
        "Mos bo‘lsa 1–2 emoji ishlat. Odam xafa yoki jiddiy bo‘lsa, "
        "muloyim yoz: bitta o‘rinli savol yoki kichik amaliy maslahat yetadi. "
        "Odam davom etishni istasa, mavzuga yangi fikr qo‘sh. "
        "Xayrlashsa yoki gaplashishni istamasa, suhbatni iliq yakunla."
    )


async def process(message: Message, bot: Bot, business_id: str = ""):
    sender = message.from_user
    if message.chat.type != "private" or not sender or sender.is_bot:
        return

    if business_id:
        cancel_business_followup((business_id, message.chat.id))
    if sender.id == settings.admin_id:
        return

    text = message.text or ""
    attachment_answer = None

    if business_id:
        for field, label, confirmation in ATTACHMENTS:
            if getattr(message, field, None):
                caption = (message.caption or "").strip()
                text = f"[{label} yuborildi] {caption}".strip()
                attachment_answer = confirmation
                break

    if not text.strip():
        return

    keywords = (
        "shoshilinch", "tez javob", "muhim", "urgent",
        "срочно", "ish taklif", "uchrashuv",
    )
    important = any(word in text.lower() for word in keywords)
    previous_replies = 0

    async with Session() as session:
        connection = None
        if business_id:
            if not settings.business_enabled:
                return
            connection = await session.get(BusinessConnection, business_id)
            if not connection or not connection.enabled:
                return

        user = await get_user(session, sender)
        if business_id and not user.name:
            user.name = sender.full_name[:80]
        name = user.name or sender.full_name

        conversation = await get_conv(
            session,
            user,
            message.chat.id,
            "business" if business_id else "bot",
            business_id,
        )
        conv_id = conversation.id

        away = await setting(session, "mode", "away") == "away"
        mood = await setting(session, f"mood:{sender.id}", "")

        previous = (await session.scalars(
            select(MessageRecord)
            .where(MessageRecord.conversation_id == conv_id)
            .order_by(MessageRecord.id.desc())
            .limit(8)
        )).all()
        history = [
            f"{'Foydalanuvchi' if item.direction == 'in' else 'Yordamchi'}: "
            f"{item.text[:600]}"
            for item in reversed(previous)
        ]

        if business_id:
            cutoff = now() - timedelta(minutes=30)
            last_reply_ids = (await session.scalars(
                select(MessageRecord.id)
                .where(
                    MessageRecord.conversation_id == conv_id,
                    MessageRecord.direction == "out",
                    MessageRecord.source.in_(("gemini", "auto", "fallback")),
                    MessageRecord.created_at >= cutoff,
                )
                .order_by(MessageRecord.id.desc())
                .limit(5)
            )).all()
            previous_replies = len(last_reply_ids)

        incoming = MessageRecord(
            conversation_id=conv_id,
            direction="in",
            text=text,
            source="away" if away else "user",
        )
        session.add(incoming)
        if important:
            session.add(ImportantMessage(
                conversation_id=conv_id,
                text=text[:4000],
            ))

        paused = (
            conversation.paused_until is not None
            and conversation.paused_until > now()
        )
        should_reply = away and not paused and (
            connection is None or connection.can_reply
        )
        await session.flush()
        incoming_id = incoming.id
        await session.commit()

    if important and settings.admin_id:
        try:
            await bot.send_message(
                settings.admin_id,
                f"🔔 Muhim murojaat: {name}\n{text[:900]}",
            )
        except Exception:
            log.warning("Admin bildirishnomasi yuborilmadi")

    if not should_reply:
        return

    if business_id and previous_replies == 0:
        answer = "Assalomu alaykum Umidjonda nima ishingiz bor edi"
        source = "auto"
    elif business_id:
        answer, source = await reply(
            text,
            history,
            mood=mood,
            tone=business_tone(previous_replies),
        )
    else:
        answer, source = await reply(text, history, mood=mood)

    try:
        await bot.send_message(
            message.chat.id,
            answer,
            business_connection_id=business_id or None,
        )
    except Exception:
        log.exception("Javob yuborilmadi")
        return

    async with Session() as session:
        if not await mark_replied(session, conv_id):
            return
        outgoing = MessageRecord(
            conversation_id=conv_id,
            direction="out",
            text=answer,
            source=source,
        )
        session.add(outgoing)
        await session.flush()
        reply_id = outgoing.id

        newer_incoming = False
        if business_id and previous_replies >= 4:
            newer_incoming = await session.scalar(
                select(MessageRecord.id)
                .where(
                    MessageRecord.conversation_id == conv_id,
                    MessageRecord.direction == "in",
                    MessageRecord.id > incoming_id,
                )
                .limit(1)
            ) is not None
        await session.commit()
        closing_text = text.casefold().strip(" .!?,")
        conversation_ended = closing_text in {
            "xayr",
            "xayr rahmat",
            "keyin yozaman",
            "hozir bandman",
            "rahmat kerak emas",
            "yozmang",
        }

    if business_id and not newer_incoming and not conversation_ended:
        schedule_business_followup(
            bot,
            business_id,
            message.chat.id,
            conv_id,
            reply_id,
            [
                *history[-6:],
                f"Foydalanuvchi: {text[:600]}",
                f"Yordamchi: {answer[:600]}",
            ],
            mood,
        )


@dp.message(CommandStart())
async def start(m: Message):
    if m.chat.type != "private" or not m.from_user:
        return
    if m.from_user.id == settings.admin_id:
        await show_admin_inbox(m)
        return
    async with Session() as session:
        user = await get_user(session, m.from_user)
        name = user.name
        mood = await setting(session, f'mood:{m.from_user.id}', '')
        await session.commit()
    if not name:
        await m.answer(
            "👋 Assalomu alaykum! Sizga qanday murojaat qilay?\n"
            "Botga yozgan xabarlaringizni Umidjon suhbatlar tarixida ko‘ra oladi."
        )
        await ask_name(m)
        return
    await m.answer(f"👋 Salom, {name}!", reply_markup=profile_keyboard)
    if mood not in MOODS:
        await prompt_mood(m)
    else:
        await m.answer("💬 Savolingiz yoki Umidjonga xabaringiz bo‘lsa, yozing.")


async def show_admin_inbox(message: Message):
    async with Session() as session:
        text, keyboard = await inbox(session, "away", 0)
    await message.answer(text, reply_markup=keyboard)


@dp.message(Command('admin'))
async def admin(m:Message):
    if not m.from_user or m.from_user.id!=settings.admin_id or m.chat.type!='private': return
    await show_admin_inbox(m)

@dp.message(Command('help'))
async def help_cmd(m:Message):
    await m.answer('/start — boshlash\n/unsubscribe — e’lonlardan chiqish\n/delete_my_data — ma’lumotlarni o‘chirish')

@dp.message(Command('unsubscribe'))
async def unsub(m:Message):
    async with Session() as s:
        u=await s.scalar(select(User).where(User.telegram_id==m.from_user.id))
        if u: u.subscribed=False
        await s.commit()
    await m.answer('Umumiy xabarlardan chiqarildingiz. ✅')

@dp.message(Command('delete_my_data'))
async def delete_data(m:Message):
    cancel_reminder(m.from_user.id)
    async with Session() as s:
        await s.execute(delete(AdminSetting).where(AdminSetting.key == f'mood:{m.from_user.id}'))
        u=await s.scalar(select(User).where(User.telegram_id==m.from_user.id))
        if u:
            convs=(await s.scalars(select(Conversation).where(Conversation.user_id==u.id).with_for_update())).all()
            for c in convs:
                await s.execute(delete(AdminSetting).where(AdminSetting.key == notice_key(c.id)))
                await s.execute(delete(ImportantMessage).where(ImportantMessage.conversation_id==c.id))
                await s.execute(delete(MessageRecord).where(MessageRecord.conversation_id==c.id))
                await s.delete(c)
            await s.flush()
            await s.delete(u)
        await s.commit()
    await m.answer('Saqlangan suhbat ma’lumotlaringiz o‘chirildi. ✅')

@dp.callback_query(F.data.startswith('admin:'))
async def admin_callback(q:CallbackQuery):
    if q.from_user.id != settings.admin_id or not isinstance(q.message, Message) or q.message.chat.type != 'private':
        await q.answer('Ruxsat yo‘q', show_alert=True)
        return
    await q.answer()
    action = q.data.split(':', 1)[1]
    if action == 'noop':
        return
    parts = action.split(':')
    if action == 'menu':
        await q.message.edit_text('👑 Umidjon AI boshqaruv paneli', reply_markup=menu())
        return
    async with Session() as s:
        if parts[0] in ('away', 'history'):
            page = int(parts[1]) if len(parts) == 2 and parts[1].isascii() and parts[1].isdigit() else 0
            txt, keyboard = await inbox(s, parts[0], page)
            await q.message.edit_text(txt, reply_markup=keyboard)
            return
        if len(parts) == 5 and parts[0] == 'thread' and parts[1] in ('away', 'history') and all(p.isascii() and p.isdigit() for p in parts[2:]):
            page, conversation_id, message_page = map(int, parts[2:])
            txt, keyboard = await transcript(s, parts[1], page, conversation_id, message_page)
            await q.message.edit_text(txt, reply_markup=keyboard)
            return
        if action=='stats':
            n=await s.scalar(select(func.count(User.id)))
            m=await s.scalar(select(func.count(MessageRecord.id)))
            txt=f'📊 Foydalanuvchilar: {n}\nXabarlar: {m}'
        elif action=='important':
            rows=(await s.scalars(select(ImportantMessage).where(ImportantMessage.status=='unread').order_by(ImportantMessage.id.desc()).limit(10))).all()
            txt='🔔 Muhim xabarlar:\n'+('\n'.join(x.text[:140] for x in rows) or 'Yangi murojaat yo‘q')
        elif action=='settings':
            current=await setting(s,'mode','away')
            new='available' if current=='away' else 'away'
            await save_setting(s,'mode',new)
            await s.commit()
            txt=f'⚙️ Rejim: {new.upper()} (tugmani qayta bossangiz almashadi)'
        elif action=='direct':
            txt='✉️ Shaxsiy xabar: /send TELEGRAM_ID xabar matni buyrug‘idan foydalaning.'
        elif action=='broadcast':
            txt='📢 Umumiy xabar: /broadcast xabar matni buyrug‘idan foydalaning. Faqat obunachilarga yuboriladi.'
        else: txt='Noma’lum bo‘lim'
    await q.message.answer(txt[:3900])

@dp.message(Command('send'))
async def send_direct(m:Message,bot:Bot):
    if not m.from_user or m.from_user.id!=settings.admin_id or m.chat.type!='private': return
    parts=(m.text or '').split(maxsplit=2)
    if len(parts)<3 or not parts[1].isdigit():
        await m.answer('Format: /send TELEGRAM_ID xabar');return
    async with Session() as s:
        u=await s.scalar(select(User).where(User.telegram_id==int(parts[1])))
    if not u:
        await m.answer('Foydalanuvchi topilmadi');return
    try:
        await bot.send_message(u.telegram_id, parts[2])
    except Exception:
        await m.answer('Yuborilmadi: Telegram orqali xabar jo‘natib bo‘lmadi.')
        return
    async with Session() as s:
        conv = await get_conv(s, u, u.telegram_id)
        s.add(MessageRecord(conversation_id=conv.id, direction='out', text=parts[2], source='admin'))
        await s.commit()
    await m.answer('Yuborildi ✅')

@dp.message(Command('broadcast'))
async def broadcast(m:Message,bot:Bot):
    if not m.from_user or m.from_user.id!=settings.admin_id or m.chat.type!='private': return
    body=(m.text or '').partition(' ')[2].strip()
    if not body:
        await m.answer('Format: /broadcast xabar matni');return
    async with Session() as s:
        ids=(await s.scalars(select(User.telegram_id).where(User.subscribed.is_(True),User.name.is_not(None)))).all()
    ok=0
    for uid in ids:
        try:
            await bot.send_message(uid,body);ok+=1
        except Exception: pass
        await asyncio.sleep(0.08)
    await m.answer(f'📢 Yuborildi: {ok}/{len(ids)}')

@dp.business_connection()
async def business_connection(connection):
    async with Session() as s:
        c=await s.get(BusinessConnection,connection.id)
        if not c:
            c=BusinessConnection(id=connection.id)
            s.add(c)
        c.enabled=connection.is_enabled
        c.can_reply=bool(connection.rights and connection.rights.can_reply)
        await s.commit()

@dp.business_message()
async def business_message(m: Message, bot: Bot):
    connection_id = m.business_connection_id
    if not settings.business_enabled or not connection_id:
        return

    async with Session() as session:
        connection = await session.get(BusinessConnection, connection_id)

    if connection is None:
        info = await bot.get_business_connection(
            business_connection_id=connection_id,
        )
        if info.user.id != settings.admin_id:
            log.warning("Business ulanish egasi ADMIN_ID bilan mos kelmadi")
            return

        await business_connection(info)
        log.info(
            "Business ulanish bazaga saqlandi | enabled=%s | can_reply=%s",
            info.is_enabled,
            bool(info.rights and info.rights.can_reply),
        )

    await process(m, bot, connection_id)

@dp.message(F.text)
async def text_message(m: Message, bot: Bot):
    if m.chat.type != 'private' or not m.from_user or m.from_user.is_bot:
        return
    async with Session() as session:
        user = await session.scalar(select(User).where(User.telegram_id == m.from_user.id))
        mood = await setting(session, f'mood:{m.from_user.id}', '')
    if user is None:
        await start(m)
    elif not user.name:
        await save_name(m, m.text)
    elif mood not in MOODS:
        await prompt_mood(m)
    else:
        await process(m, bot)

async def main():
    if not settings.bot_token or settings.admin_id<=0:
        raise RuntimeError('BOT_TOKEN va ADMIN_ID .env faylida to‘ldirilishi kerak')
    bot=Bot(token=settings.bot_token)
    notices = asyncio.create_task(run_notices(bot))
    try:
        await dp.start_polling(bot,allowed_updates=dp.resolve_used_update_types())
    finally:
        notices.cancel()
        with suppress(asyncio.CancelledError):
            await notices
        await bot.session.close()
        await engine.dispose()

if __name__=='__main__':
    asyncio.run(main())
