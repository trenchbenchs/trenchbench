"""4-voice neural TTS (Microsoft Edge Neural via edge-tts) with LRU cache and in-flight dedup."""
import asyncio
from collections import OrderedDict
import logging
import re
from typing import Any

log = logging.getLogger(__name__)

# 4 distinct Microsoft Multilingual Neural voices (fluent EN + RU + mixed crypto tickers)
VOICES: dict[str, dict[str, tuple[str, str, str]]] = {
    "en": {
        "APE": ("en-US-AndrewMultilingualNeural", "+12%", "+0Hz"),
        "META": ("en-US-EmmaMultilingualNeural", "+4%", "+0Hz"),
        "BOOMER": ("en-US-BrianMultilingualNeural", "-6%", "+0Hz"),
        "FADE": ("en-US-AvaMultilingualNeural", "+0%", "+0Hz"),
        "CHAT": ("en-US-AndrewMultilingualNeural", "+6%", "+0Hz"),
    },
    "ru": {
        "APE": ("en-US-AndrewMultilingualNeural", "+12%", "+0Hz"),
        "META": ("en-US-EmmaMultilingualNeural", "+4%", "+0Hz"),
        "BOOMER": ("en-US-BrianMultilingualNeural", "-6%", "+0Hz"),
        "FADE": ("en-US-AvaMultilingualNeural", "+0%", "+0Hz"),
        "CHAT": ("en-US-AndrewMultilingualNeural", "+6%", "+0Hz"),
    },
}

_MAX_CACHE = 120
_cache: OrderedDict[tuple[int, str], bytes] = OrderedDict()
_inflight: dict[tuple[int, str], asyncio.Future[bytes | None]] = {}


def format_spoken_text(event: dict[str, Any], lang: str) -> tuple[str, str]:
    """Return (voice_key, clean_spoken_text) for an arena feed event."""
    lang = "ru" if lang == "ru" else "en"
    kind = event.get("kind", "")
    voice_key = str(event.get("agent") or "CHAT")
    if voice_key not in VOICES[lang]:
        voice_key = "CHAT"

    body = str(event.get("body_ru") or event.get("body") or "") if lang == "ru" else str(event.get("body") or "")
    body = re.sub(r"https?://\S+", "", body)
    body = re.sub(r"\s+", " ", body).strip()[:220]

    prefix = ""
    if kind == "TRADES":
        side = str(event.get("side") or "")
        sym = str(event.get("symbol") or "").lstrip("$")
        if lang == "ru":
            side_word = {"BUY": "покупка", "SELL": "продажа", "SKIP": "пропуск"}.get(side, "")
            prefix = f"{voice_key}. {side_word} {sym}. " if sym else f"{voice_key}. "
        else:
            prefix = f"{voice_key}. {side.lower()} {sym}. " if sym else f"{voice_key}. "
    elif kind == "ROASTS":
        dec = str(event.get("decision") or "")
        prefix = f"{voice_key}. {dec}. " if dec else f"{voice_key}. "
    elif kind == "CHAT":
        nick = str(event.get("nick") or "anon")
        prefix = f"{nick}: "
    else:
        prefix = f"{voice_key}. "

    spoken = (prefix + body).replace("$", "").strip()
    return voice_key, spoken[:260]


async def _generate_mp3(voice_key: str, text: str, lang: str) -> bytes | None:
    try:
        import edge_tts
    except ImportError:
        log.warning("edge_tts not installed")
        return None
    voice, rate, pitch = VOICES.get(lang, VOICES["en"]).get(voice_key, VOICES["en"]["APE"])
    try:
        comm = edge_tts.Communicate(text, voice=voice, rate=rate)
        chunks: list[bytes] = []
        async for chunk in comm.stream():
            if chunk.get("type") == "audio" and chunk.get("data"):
                chunks.append(chunk["data"])
        audio = b"".join(chunks)
        return audio if len(audio) > 256 else None
    except Exception as exc:
        log.warning("edge_tts synthesis failed (%s/%s): %s: %s", voice_key, lang, type(exc).__name__, str(exc)[:100])
        return None


async def synthesize_event(event: dict[str, Any], lang: str) -> bytes | None:
    """Return cached or freshly synthesized MP3 bytes for a feed event."""
    lang = "ru" if lang == "ru" else "en"
    key = (int(event["id"]), lang)
    cached = _cache.get(key)
    if cached is not None:
        _cache.move_to_end(key)
        return cached

    pending = _inflight.get(key)
    if pending is not None:
        return await asyncio.shield(pending)

    loop = asyncio.get_running_loop()
    fut: asyncio.Future[bytes | None] = loop.create_future()
    _inflight[key] = fut
    try:
        voice_key, spoken = format_spoken_text(event, lang)
        audio = await asyncio.wait_for(_generate_mp3(voice_key, spoken, lang), timeout=12)
        if audio:
            _cache[key] = audio
            _cache.move_to_end(key)
            while len(_cache) > _MAX_CACHE:
                _cache.popitem(last=False)
        if not fut.done():
            fut.set_result(audio)
        return audio
    except Exception:
        if not fut.done():
            fut.set_result(None)
        return None
    finally:
        _inflight.pop(key, None)
