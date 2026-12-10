from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

MOODS = {
    "very_bad": (
        "😞 Juda yomon",
        "Bugun juda og‘ir o‘tayotganga o‘xshaydi. Istasangiz, hozir sizga nima eng og‘irligini bir-ikki gapda yozing.",
        "Muloyim va jiddiy yoz. Bosim qilmay bitta ochiq savol ber yoki bitta sodda qadam taklif qil.",
    ),
    "bad": (
        "🙁 Yomon",
        "Buni aytganingiz uchun rahmat. Istasangiz, bugun nima bo‘lganini yozing yoki hozir sizga nima yordam berishini ayting.",
        "Hazilsiz va iliq yoz. Foydalanuvchi istasa, vaziyatni tushunish uchun bitta savol ber.",
    ),
    "good": (
        "🙂 Yaxshi",
        "Yaxshi ekan! Savolingiz bo‘lsa, bemalol yozing 🙂",
        "Do‘stona yoz, yengil hazil mos bo‘lsa ishlat.",
    ),
    "great": (
        "🤩 A’lo",
        "Zo‘r! Bugun hatto Wi-Fi ham parolini raqsga tushib aytayotgandir 😄",
        "Vaziyatga mos bo‘lsa, topqir va odobli kuchliroq hazil ishlat; savolga aniq javob ber.",
    ),
}

MOOD_BUTTON = "🎭 Kayfiyatni tanlash"
mood_keyboard = InlineKeyboardMarkup(inline_keyboard=[
    [InlineKeyboardButton(text=MOODS[key][0], callback_data=f"mood:{key}") for key in row]
    for row in (("very_bad", "bad"), ("good", "great"))
])


async def ask_mood(message):
    await message.answer(
        "Hozirgi kayfiyatingiz qanday?",
        reply_markup=mood_keyboard,
    )
