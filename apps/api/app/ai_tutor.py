"""Optional general conversation using Cloudflare Workers AI.

Only general questions and prior AI explanations are sent. Academic records stay in EduMaster.
"""
import json
import logging
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

# Instruct text model: short answers do not spend the completion budget on reasoning.
MODEL = "@cf/mistralai/mistral-small-3.1-24b-instruct"
logger = logging.getLogger("edumaster.ai_tutor")


class CloudflareAIError(Exception):
    """A safe, user-facing reason for an unsuccessful inference request."""


def available() -> bool:
    return (os.getenv("CLOUDFLARE_AI_ENABLED") == "1" and
            bool(re.fullmatch(r"[a-fA-F0-9]{32}", os.getenv("CLOUDFLARE_ACCOUNT_ID", ""))) and
            bool(os.getenv("CLOUDFLARE_API_TOKEN")))


def explain(question: str, history: list[dict[str, str]] | None = None) -> str | None:
    """Return a concise explanation; report provider failures without leaking secrets."""
    if not available():
        return None
    account = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    token = os.environ["CLOUDFLARE_API_TOKEN"]
    messages = [{"role": "system", "content":
                 "Eres el asistente conversacional de EduMaster. Responde en español a preguntas de cualquier tema "
                 "y a sus seguimientos, con claridad y cercanía. Puedes conversar también sobre temas no académicos. "
                 "No afirmes tener acceso al perfil, las calificaciones, el progreso o los cursos del alumno: "
                 "no recibes esos datos. No inventes datos personales ni recomendaciones académicas revisadas. "
                 "Reconoce la incertidumbre cuando corresponda y no solicites datos personales."}]
    for turn in (history or [])[-3:]:
        messages.extend(({"role": "user", "content": turn["question"][:500]},
                         {"role": "assistant", "content": turn["answer"][:1000]}))
    messages.append({"role": "user", "content": question})
    payload = json.dumps({
        "model": MODEL,
        "messages": messages,
        "max_completion_tokens": 350,
        "stream": False,
    }).encode("utf-8")
    request = Request(f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions",
                      data=payload, headers={"Authorization": f"Bearer {token}",
                                             "Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(request, timeout=28) as response:
            result = json.loads(response.read(20000))
        choice = result["choices"][0]
        answer = choice["message"]["content"]
        if isinstance(answer, list):
            answer = "\n".join(part.get("text", "") for part in answer if isinstance(part, dict))
        if isinstance(answer, str) and answer.strip():
            return answer.strip()[:3000]
        logger.warning("Cloudflare Workers AI returned empty content; finish_reason=%s", choice.get("finish_reason"))
        raise CloudflareAIError("Cloudflare devolvió una respuesta vacía. Inténtalo de nuevo.")
    except HTTPError as error:
        logger.warning("Cloudflare Workers AI failed with HTTP %s", error.code)
        if error.code in (401, 403):
            raise CloudflareAIError("Cloudflare rechazó el token o sus permisos (HTTP 401/403). Revisa las variables de Vercel.") from None
        if error.code == 429:
            raise CloudflareAIError("Cloudflare alcanzó el límite de solicitudes o la cuota. Inténtalo más tarde.") from None
        if error.code == 400:
            raise CloudflareAIError("Cloudflare rechazó la solicitud al modelo (HTTP 400). Revisa los registros de la API.") from None
        raise CloudflareAIError(f"Cloudflare no pudo responder (HTTP {error.code}). Inténtalo más tarde.") from None
    except (URLError, TimeoutError):
        logger.warning("Cloudflare Workers AI connection timed out or failed")
        raise CloudflareAIError("No se pudo conectar con Cloudflare a tiempo. Inténtalo de nuevo.") from None
    except (ValueError, KeyError, IndexError, TypeError):
        logger.warning("Cloudflare Workers AI returned an invalid response")
        raise CloudflareAIError("Cloudflare devolvió una respuesta inválida. Revisa los registros de la API.") from None
