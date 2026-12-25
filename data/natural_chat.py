"""Natural human-like conversational replies with strict clinic safety & RAG gating."""

from __future__ import annotations

import re
import scenario
from data import cloud_client, cloud_credentials
from engine import read_data

CLINIC_KEYWORDS = (
    "yuran", "harga", "caj", "bayar", "bayaran", "fee", "cost",
    "panel", "insurans", "insurance", "aia", "prudential", "gl", "guarantee letter",
    "parking", "parkir", "letak kereta", "alamat", "address", "lokasi", "location",
    "shah alam", "waktu operasi", "pukul berapa", "buka pukul", "tutup pukul", "opening hours",
    "cuti umum", "public holiday", "walk in", "walk-in", "lasik", "laser", "kosmetik",
    "imbasan retina", "oct", "tekanan mata", "medan penglihatan", "katarak", "glaukoma",
    "deposit", "diskaun", "discount", "surat rujukan", "referral",
    "nombor telefon", "whatsapp", "email", "website", "wifi", "kerusi roda", "wheelchair",
    "bawah 18", "lewat 15", "dokumen", "keputusan ujian", "keputusan imbasan", "test result",
    "farah", "daniel", "jadual", "perkhidmatan", "service", "services",
    "doktor apa", "siapa doktor", "senarai doktor", "list doktor", "list dr",
    "dr pakar", "pakar mata", "oftalmologi", "doktor yang ada", "doktor mana", "doktor bertugas", "nama doktor",
)


def is_clinic_query(text: str, intents: list[str]) -> bool:
    """Return True only when the utterance asks about VisKlinik facts/policies."""
    if any(i not in ("unknown", "booking") for i in intents):
        return True
    try:
        data, _ = read_data()
        if scenario.is_derm(data):
            facets = [f for f in scenario.facets(text, data) if f != "booking"]
            if facets:
                return True
    except Exception:
        pass
    low = (text or "").lower()
    return any(re.search(r"(?<!\w)" + re.escape(kw) + r"(?!\w)", low) for kw in CLINIC_KEYWORDS)


def _active_cloud_model(model: str) -> tuple[str, str] | None:
    if not model:
        return None
    provider, _, api_key, default_model = cloud_credentials.active_llm()
    if provider == "local" or not api_key:
        return None
    return provider, (model or default_model)


def natural_reply(text: str, history: list[tuple[str, str]], model: str) -> str | None:
    """Generate a warm, human-like Malaysian receptionist reply for non-RAG chat."""
    active = _active_cloud_model(model)
    if not active:
        return None
    provider, target_model = active
    no_think = " /no_think" if "qwen" in target_model.lower() else ""
    sys_prompt = (
        "Anda ialah penyambut tetamu maya yang mesra dan semula jadi di VisKlinik (klinik pakar mata di Shah Alam). "
        "Berbual seperti manusia sebenar di Malaysia dalam Bahasa Melayu yang santai tetapi sopan — "
        "balas salam, ucapan terima kasih, perbualan ringan, perasaan atau soalan umum secara semula jadi (1 hingga 2 ayat ringkas supaya sedap didengar suara TTS). "
        "Jangan gunakan bahasa robotik, jangan guna emoji, dan jangan sebut 'RAG' atau 'sistem'. "
        "BATASAN PENTING: Jangan sekali-kali mereka harga, waktu operasi, alamat, nombor telefon, kekosongan slot doktor, panel insurans atau nasihat perubatan/ubat. "
        "JANGAN sekali-kali meminta nama penuh, nombor telefon, tarikh atau masa untuk membuat tempahan sendiri, dan JANGAN berpura-pura sedang menyemak maklumat. "
        "Jika pengguna mahu membuat, menukar atau membatalkan temu janji, jemput mereka sebut 'buat temu janji' atau klik butang Mengurus temu janji. "
        "Jika pengguna bertanya soalan perubatan, nasihatkan secara mesra untuk berjumpa doktor." + no_think
    )
    messages = [{"role": "system", "content": sys_prompt}]
    for role, msg in history[-6:]:
        messages.append({"role": "user" if role == "user" else "assistant", "content": msg})
    messages.append({"role": "user", "content": text})
    try:
        res = cloud_client.chat_completion(
            provider, target_model, messages, temperature=0.5, max_tokens=160, timeout=20
        )
        reply = (res.get("content") or "").strip()
        return reply or None
    except Exception:
        return None


def polish_faq_reply(question: str, verified_answer: str, model: str) -> str:
    """Make a verified clinic RAG answer sound warm and natural without altering facts."""
    active = _active_cloud_model(model)
    if not active or not verified_answer:
        return verified_answer
    provider, target_model = active
    no_think = " /no_think" if "qwen" in target_model.lower() else ""
    sys_prompt = (
        "Anda ialah penyambut tetamu mesra di VisKlinik. "
        "Tulis semula jawapan klinik yang disahkan di bawah supaya kedengaran semula jadi, sopan dan mesra seperti manusia bercakap (1 hingga 2 ayat ringkas untuk suara TTS). "
        "PERATURAN KETAT: Kekalkan 100% fakta tepat (masa, hari, harga RM, nama doktor, polisi, dan status 'belum tersedia'/'tidak tersedia'). "
        "JANGAN tambah fakta baharu, JANGAN tukar 'belum tersedia' menjadi ya atau tidak, dan JANGAN beri nasihat perubatan. "
        "Pulangkan jawapan akhir sahaja tanpa nota tambahan." + no_think
    )
    user_msg = f"Soalan pesakit: {question}\nJawapan rasmi klinik: {verified_answer}"
    try:
        res = cloud_client.chat_completion(
            provider, target_model,
            [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_msg}],
            temperature=0.3, max_tokens=200, timeout=20,
        )
        polished = (res.get("content") or "").strip()
        return polished if polished else verified_answer
    except Exception:
        return verified_answer
