"""Asynchronous local multilingual translation (supports Ollama or local NLLB/MarianMT)."""

from __future__ import annotations

import asyncio
import logging
import threading
from dataclasses import dataclass

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

LANG_NAMES = {
    "en": "English",
    "te": "Telugu",
    "hi": "Hindi",
    "ta": "Tamil",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
}

NLLB_LANG_CODES = {
    "en": "eng_Latn",
    "te": "tel_Telu",
    "hi": "hin_Deva",
    "ta": "tam_Taml",
    "es": "spa_Latn",
    "fr": "fra_Latn",
    "de": "deu_Latn",
}


@dataclass
class TranslationResult:
    """Result of translating a caption segment with explicit uncertainty tracking."""

    translated_text: str | None
    target_language: str
    uncertain: bool
    backend_used: str
    note: str | None = None


class LocalTranslator:
    """Non-blocking local translation engine with honest fallback reporting."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._nllb_model = None
        self._nllb_tokenizer = None
        self._nllb_checked = False
        self._ollama_ok: bool | None = None

    def _try_load_cached_nllb(self) -> bool:
        if self._nllb_checked:
            return self._nllb_model is not None
        with self._lock:
            if self._nllb_checked:
                return self._nllb_model is not None
            self._nllb_checked = True
            try:
                from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

                model_name = "facebook/nllb-200-distilled-600M"
                self._nllb_tokenizer = AutoTokenizer.from_pretrained(
                    model_name, local_files_only=True
                )
                self._nllb_model = AutoModelForSeq2SeqLM.from_pretrained(
                    model_name, local_files_only=True
                )
                logger.info("Loaded cached local NLLB-200 translation model.")
                return True
            except Exception as exc:
                logger.info("Cached NLLB-200 model not found locally (%s).", exc)
                return False

    def _translate_nllb_sync(self, text: str, src_lang: str, tgt_lang: str) -> str:
        src_code = NLLB_LANG_CODES.get(src_lang, "eng_Latn")
        tgt_code = NLLB_LANG_CODES.get(tgt_lang, "eng_Latn")
        assert self._nllb_tokenizer is not None and self._nllb_model is not None
        self._nllb_tokenizer.src_lang = src_code
        inputs = self._nllb_tokenizer(text, return_tensors="pt", truncation=True, max_length=256)
        forced_bos_id = self._nllb_tokenizer.convert_tokens_to_ids(tgt_code)
        tokens = self._nllb_model.generate(
            **inputs,
            forced_bos_token_id=forced_bos_id,
            max_new_tokens=200,
        )
        return str(self._nllb_tokenizer.batch_decode(tokens, skip_special_tokens=True)[0]).strip()

    async def _try_ollama_translate(
        self, text: str, src_lang: str, tgt_lang: str
    ) -> str | None:
        settings = get_settings()
        src_name = LANG_NAMES.get(src_lang, src_lang)
        tgt_name = LANG_NAMES.get(tgt_lang, tgt_lang)
        prompt = (
            f"Translate the following spoken transcript from {src_name} (may include mixed English) "
            f"into natural {tgt_name}. Preserve names, numbers, and deadlines accurately. "
            f"Return ONLY the translated text without commentary.\n\nText: {text}"
        )
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    f"{settings.ollama_base_url}/api/generate",
                    json={
                        "model": settings.ollama_model,
                        "prompt": prompt,
                        "stream": False,
                        "options": {"temperature": 0.1},
                    },
                )
                if resp.status_code == 200:
                    data = resp.json()
                    out = str(data.get("response", "")).strip()
                    if out:
                        self._ollama_ok = True
                        return out
        except Exception:
            self._ollama_ok = False
        return None

    async def translate(
        self,
        text: str,
        *,
        source_lang: str,
        target_lang: str,
        code_switched: bool = False,
    ) -> TranslationResult:
        """Translate text asynchronously; never blocks caller and reports unavailability honestly."""
        cleaned = text.strip()
        if not cleaned or not target_lang or (source_lang == target_lang and not code_switched):
            return TranslationResult(
                translated_text=cleaned if source_lang == target_lang and not code_switched else None,
                target_language=target_lang,
                uncertain=False,
                backend_used="passthrough",
            )

        if target_lang not in LANG_NAMES:
            return TranslationResult(
                translated_text=None,
                target_language=target_lang,
                uncertain=True,
                backend_used="none",
                note=f"Target language '{target_lang}' is not supported by local translation.",
            )

        # 1. Try cached local NLLB model
        if self._try_load_cached_nllb():
            try:
                translated = await asyncio.to_thread(
                    self._translate_nllb_sync, cleaned, source_lang, target_lang
                )
                return TranslationResult(
                    translated_text=translated,
                    target_language=target_lang,
                    uncertain=code_switched,
                    backend_used="nllb-200-local",
                    note="Code-switched input may affect literal phrasing." if code_switched else None,
                )
            except Exception as exc:
                logger.warning("Local NLLB translation failed: %s", exc)

        # 2. Try local Ollama runtime if available
        ollama_out = await self._try_ollama_translate(cleaned, source_lang, target_lang)
        if ollama_out:
            return TranslationResult(
                translated_text=ollama_out,
                target_language=target_lang,
                uncertain=False,
                backend_used=f"ollama:{get_settings().ollama_model}",
            )

        # 3. Honest fallback when no local translation weights or Ollama model are available
        return TranslationResult(
            translated_text=None,
            target_language=target_lang,
            uncertain=True,
            backend_used="unavailable",
            note=(
                "Local translation model not available yet. Run `scripts/download_models.py --translation` "
                "or start Ollama with a local model."
            ),
        )


_translator = LocalTranslator()


def get_translator() -> LocalTranslator:
    return _translator
