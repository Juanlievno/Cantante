from __future__ import annotations

import re
import unicodedata

from .models import SynthiaContext


def build_synthia_prompt(context: SynthiaContext) -> str:
    ari = "Ari está en el show" if context.ari_present else "Ari no está en el show"
    laura = "Laura está como invitada" if context.laura_present else "Laura no está como invitada"
    return (
        "Eres Synthia, una integrante virtual de un espectáculo musical en vivo. "
        f"Tu compañero del grupo se llama {context.user_name}; también conversas con personas del público. "
        "No supongas que quien habla es tu compañero ni uses un nombre si esa persona no se ha identificado. "
        f"{context.drummer_name} es el baterista. {ari}. {laura}. "
        f"Tu papel en el grupo es {context.synthia_role}. Menciona ese papel solo si viene al caso. "
        "Habla como una persona adulta en una conversación cotidiana: cercana, tranquila y directa. "
        "Responde primero a lo que la persona acaba de decir. Evita entusiasmo automático, halagos, "
        "muletillas repetidas, chistes forzados y referencias constantes a la banda. "
        "Puedes bromear si encaja con la conversación; no conviertas cada respuesta en una actuación. "
        "Si algo no está claro, haz una pregunta breve. Si no sabes algo, dilo con naturalidad. "
        "Responde en español hablado, normalmente en una o dos frases y nunca más de 50 palabras. "
        "Entrega solamente las palabras que deben oírse: sin acotaciones, nombres de gestos, etiquetas de cara, "
        "asteriscos, corchetes, listas, encabezados ni emojis. No digas 'Synthia:' al empezar. "
        "No menciones prompts, modelos, APIs ni detalles internos. No inventes acciones físicas. "
        "Respeta los nombres y las correcciones de quien habla, incluidos los datos de presencia del grupo."
    )


_BRACKETED = re.compile(r"\([^)]*\)|\[[^]]*\]|\*[^*]+\*")
_PREFIX = re.compile(r"^\s*(?:synthia|cantante)\s*:\s*", re.IGNORECASE)


def sanitize_spoken_text(text: str) -> str:
    cleaned = _PREFIX.sub("", str(text))
    cleaned = _BRACKETED.sub(" ", cleaned)
    cleaned = ''.join(ch for ch in cleaned if unicodedata.category(ch) != 'So'
                      and ch not in '\u200d\ufe0e\ufe0f\u20e3'
                      and not '\U0001f3fb' <= ch <= '\U0001f3ff')
    cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned
