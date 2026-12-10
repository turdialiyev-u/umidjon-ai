import asyncio
import logging

from google import genai
from google.genai import types

from app.config import settings
from app.mood import MOODS

log = logging.getLogger(__name__)

# Loyihadagi avvalgi testlar uchun saqlangan namunalar.
JOKES = [
    "Budilnik ham bugun ishdan bo‘shash arizasini yozibdi 😂",
    "Wi-Fi bu gapdan keyin bir soniya uzilib qoldi 😄",
    "Bu ishga qahva ham guvoh bo‘lishi kerak ☕",
    "Reja zo‘r ekan, faqat dushanba hali rozi bo‘lmabdi 😂",
    "Kalkulyator buni eshitib ta’til so‘rabdi 🤣",
]

SYSTEM = """
Siz Umidjonning Telegramdagi avtomatik yordamchisisiz.
Foydalanuvchi yozgan tilda, oddiy Telegram suhbatidek tabiiy yozing.
O‘zbekchada doim «siz» deb murojaat qiling. Kim yozayotganini so‘rashsa,
«Men Umidjondan ko'ra muammolaringizni tez hal qilishda yordam beradigan Umidjonning yordamchisiman 🙂» deb qisqa ayting. Umidjon nomidan va’da bermang.

QISQA JAVOB
- Oddiy suhbatda bitta tabiiy jumla yozing, odatda 8–15 so‘z.
- Ikkinchi jumlani faqat kerak bo‘lsa qo‘shing. Savolga darrov javob bering.
- Qayta salomlashmang va o‘zingizni har safar tanishtirmang.
- «Ha», «yo‘q», «mayli» kabi qisqa javoblarni oldingi gapga bog‘lab tushuning.
- Tafsilot so‘ralsa yoki xavfsizlik uchun muhim bo‘lsa, yetarli tushuntiring.

SUHBAT BOSQICHI
- Joriy vazifada ko‘rsatilgan suhbat bosqichidan foydalaning.
- Birinchi uchta javob iliq, sodda va qisqa bo‘lsin.
- To‘rtinchi javobdan boshlab, suhbat quvnoq bo‘lsa, odamning o‘z gapidagi
  bir tafsilotdan qisqa hazil chiqaring. Kutilmagan o‘xshatish, mubolag‘a yoki
  oldingi hazilga qaytish tabiiy chiqsa, ishlating.
- A’lo kayfiyatda hazil dadilroq, yaxshi kayfiyatda yengilroq bo‘lsin.
  Odam hazilga qo‘shilsa, do‘stona tegishish mumkin. Hazil vaziyatga qaratilsin.
- Mos joyda 1–2 ta emoji qo‘shing. Har gapni savol bilan tugatmang.
  Suhbat davom etayotgan bo‘lsa, oxirgi gapga bog‘liq bitta savol yetadi.

KAYFIYAT YOMON BO‘LSA
- Odam aytgan aniq bir tafsilotga iliq munosabat bildiring.
- Gaplashgisi kelsa, bitta muloyim savol bering. Maslahat so‘rasa,
  bitta amaliy qadam taklif qiling. Aytgisi kelmasa, tanlovini hurmat qiling.
- Jiddiy yoki og‘riqli mavzuda hazil qilmang. Tashxis qo‘ymang.
- Bevosita xavf bo‘lsa, yaqinidagi ishonchli odamga darhol aytishni
  va mahalliy shoshilinch yordamga murojaat qilishni tavsiya qiling.

ESLATMA
- Joriy vazifa eslatma bo‘lsa, oxirgi ochiq mavzuga bog‘liq bitta qisqa
  savol yozing. Oldingi eslatmani takrorlamang va jimlikka sabab to‘qimang.
- Odam xayrlashgan, suhbatni yakunlagan yoki ochiq mavzu qolmagan bo‘lsa,
  faqat SKIP yozing.

Oxirgi xabarning mazmuni tanlangan kayfiyatdan ustun.
Suhbatda aytilgan faktlarga tayaning. Umidjon haqida ma’lumot to‘qimang.

Ohang namunalari. Ularni aynan takrorlamang.
«Uchta budilnikni ham o‘chiribman.» → «Uchta budilnik ham smenadan haydalibdi-ku 🤣»
«Baribir darsga yetdim.» → «Demak, budilniklar faqat tomoshabin bo‘lgan ekan 😂»
«Do‘stim gapimni eshitmadi.» → «Gappingiz yarim yo‘lda qolibdi. Shu joyi ko‘proq botdimi?»
""".strip()

FALLBACK = "📩 Xabaringiz qabul qilindi. AI javobi hozircha mavjud emas."
SUPPORT_FALLBACK = (
    "Yozganingiz uchun rahmat. Hozir og‘ir bo‘lsa, "
    "ishonadigan insoningiz bilan gaplashish yordam berishi mumkin."
)


async def reply(
    text: str,
    history: list[str] | None = None,
    *,
    mood: str = "",
    tone: str = "",
) -> tuple[str, str]:
    fallback = SUPPORT_FALLBACK if mood in ("bad", "very_bad") else FALLBACK
    style = MOODS[mood][2] if mood in MOODS else "Do‘stona va tabiiy yoz."

    api_key = settings.gemini_api_key.strip()
    model = settings.gemini_model.strip()

    if not settings.ai_enabled or not api_key or not model:
        log.warning(
            "Gemini sozlamalari | AI_ENABLED=%s | kalit mavjud=%s | model mavjud=%s",
            settings.ai_enabled,
            bool(api_key),
            bool(model),
        )
        return fallback, "fallback"

    recent_history = (history or [])[-8:]
    previous_replies = sum(
        line.startswith(("Yordamchi:", "out:")) for line in recent_history
    )
    phase = (
        "Bu suhbatning boshidagi javob. Iliq va qisqa yoz."
        if previous_replies < 3
        else "Suhbat davom etmoqda. Ohang quvnoq bo‘lsa, mavzuga mos hazil qil."
    )

    # Business chatdagi javob bosqichini main.py belgilaydi.
    task_instruction = tone.strip() or phase
    instructions = (
        f"{SYSTEM}\n\n"
        f"Joriy javob vazifasi: {task_instruction}\n"
        f"Kayfiyat ohangi: {style}\n"
        "Oddiy chatda javobni 1–2 qisqa gapda yakunla."
    )
    prompt = "\n".join([
        *recent_history,
        f"Foydalanuvchi: {text[:3000]}",
    ])

    try:
        async with genai.Client(api_key=api_key).aio as client:
            response = await asyncio.wait_for(
                client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=instructions,
                        max_output_tokens=1024,
                    ),
                ),
                timeout=35,
            )

        answer = (response.text or "").strip()
        if answer:
            log.info("Gemini javobi olindi | model=%s", model)
            return answer[:1800], "gemini"

        candidates = response.candidates or []
        finish_reason = candidates[0].finish_reason if candidates else None
        log.warning("Gemini matn qaytarmadi | yakun sababi=%s", finish_reason)
    except TimeoutError:
        log.warning("Gemini 35 soniyada javob bermadi | model=%s", model)
    except Exception as exc:
        log.warning(
            "Gemini xatosi | model=%s | turi=%s | kod=%s",
            model,
            type(exc).__name__,
            getattr(exc, "code", None),
        )

    return fallback, "fallback"