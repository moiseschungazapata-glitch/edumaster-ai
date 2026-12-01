"""Optional, bounded academic explanations using Cloudflare Workers AI.

Only the student's question is sent. Academic records and profile data stay in EduMaster.
"""
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

MODEL = "@cf/google/gemma-4-26b-a4b-it"


def available() -> bool:
    return (os.getenv("CLOUDFLARE_AI_ENABLED") == "1" and
            bool(re.fullmatch(r"[a-fA-F0-9]{32}", os.getenv("CLOUDFLARE_ACCOUNT_ID", ""))) and
            bool(os.getenv("CLOUDFLARE_API_TOKEN")))


def explain(question: str) -> str | None:
    """Return a concise explanation or None on quota, network or malformed responses."""
    if not available():
        return None
    account = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    token = os.environ["CLOUDFLARE_API_TOKEN"]
    payload = json.dumps({
        "model": MODEL,
        "messages": [
            {"role": "system", "content": "Eres un tutor académico en español. Explica conceptos de forma breve y clara. "
             "No inventes datos del alumno, calificaciones, progreso, cursos ni recomendaciones personales. "
             "Si no sabes algo, dilo. No pidas datos personales."},
            {"role": "user", "content": question},
        ],
        "max_completion_tokens": 350,
        "stream": False,
    }).encode("utf-8")
    request = Request(f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions",
                      data=payload, headers={"Authorization": f"Bearer {token}",
                                             "Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(request, timeout=12) as response:
            result = json.loads(response.read(20000))
        answer = result["choices"][0]["message"]["content"]
        return answer.strip()[:3000] if isinstance(answer, str) and answer.strip() else None
    except (HTTPError, URLError, TimeoutError, ValueError, KeyError, IndexError, TypeError):
        return None
