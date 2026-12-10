from datetime import timedelta, timezone

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import func, select

from app.models import Conversation, MessageRecord, User

PAGE_SIZE = 10
TASHKENT = timezone(timedelta(hours=5))


def button(label, action):
    return InlineKeyboardButton(text=label, callback_data=f'admin:{action}')


async def inbox(session, section, page):
    messages = select(
        MessageRecord.conversation_id,
        func.max(MessageRecord.id).label('latest_id'),
    )
    if section == 'away':
        messages = messages.where(MessageRecord.source == 'away')
    latest = messages.group_by(MessageRecord.conversation_id).subquery()
    rows = (await session.execute(
        select(Conversation, User)
        .join(latest, latest.c.conversation_id == Conversation.id)
        .join(User, User.id == Conversation.user_id)
        .order_by(latest.c.latest_id.desc())
        .offset(page * PAGE_SIZE)
        .limit(PAGE_SIZE + 1)
    )).all()

    keyboard = []
    for conversation, user in rows[:PAGE_SIZE]:
        name = user.name or user.username or str(user.telegram_id)
        channel = 'Business' if conversation.channel == 'business' else 'Bot'
        keyboard.append([button(
            f'{name[:40]} · {channel} · {user.telegram_id}',
            f'thread:{section}:{page}:{conversation.id}:0',
        )])
    navigation = []
    if page:
        navigation.append(button('← Oldingi sahifa', f'{section}:{page - 1}'))
    if len(rows) > PAGE_SIZE:
        navigation.append(button('Keyingi sahifa →', f'{section}:{page + 1}'))
    if navigation:
        keyboard.append(navigation)
    keyboard.append([button('🏠 Admin menyu', 'menu')])
    title = '👥 Men yo‘qligimda yozganlar' if section == 'away' else '📜 Suhbatlar tarixi'
    text = f'{title}\nSahifa {page + 1}'
    if not rows:
        text += '\nBu sahifada suhbat yo‘q.'
    return text, InlineKeyboardMarkup(inline_keyboard=keyboard)


async def transcript(session, section, page, conversation_id, message_page):
    rows = (await session.execute(
        select(MessageRecord, User)
        .join(Conversation, Conversation.id == MessageRecord.conversation_id)
        .join(User, User.id == Conversation.user_id)
        .where(Conversation.id == conversation_id)
        .order_by(MessageRecord.id.desc())
        .offset(message_page)
        .limit(2)
    )).all()
    navigation = []
    if len(rows) > 1:
        navigation.append(button(
            '← Eski xabar', f'thread:{section}:{page}:{conversation_id}:{message_page + 1}',
        ))
    if message_page:
        navigation.append(button(
            'Yangi xabar →', f'thread:{section}:{page}:{conversation_id}:{message_page - 1}',
        ))
    keyboard = [navigation] if navigation else []
    keyboard.append([button('↩️ Ro‘yxatga qaytish', f'{section}:{page}')])
    text = 'Xabar topilmadi.'
    if rows:
        record, user = rows[0]
        author = (user.name or user.username or 'Murojaatchi')[:35]
        if record.direction == 'out':
            author = 'Umidjon' if record.source == 'admin' else 'Yordamchi'
        date = record.created_at.astimezone(TASHKENT)
        header = f'{author} · {date:%d.%m.%Y %H:%M}'
        name = user.name or 'Ism kiritilmagan'
        username = f'@{user.username}' if user.username else 'username yo‘q'
        identity = f'{name} · {username} · ID {user.telegram_id}'
        text = f'{identity}\n{header}\n\n{record.text}'
        if len(text) > 4096:
            text = record.text
            keyboard.insert(0, [button(header, 'noop')])
            keyboard.insert(0, [button(f'{username} · ID {user.telegram_id}', 'noop')])
            keyboard.insert(0, [button(name, 'noop')])
    return text, InlineKeyboardMarkup(inline_keyboard=keyboard)
