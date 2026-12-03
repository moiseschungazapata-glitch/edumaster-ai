import io
import json
from urllib.error import HTTPError
import pytest

from app import ai_tutor


class Response:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def read(self, size):
        return json.dumps({"choices": [{"message": {"content": "  La fotosíntesis convierte luz en energía. "}}]}).encode()


def test_optional_ai_is_off_without_credentials(monkeypatch):
    monkeypatch.delenv("CLOUDFLARE_AI_ENABLED", raising=False)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a" * 32)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "secret")
    assert ai_tutor.explain("Explica la fotosíntesis") is None


def test_ai_sends_question_only_and_handles_quota(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_AI_ENABLED", "1")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a" * 32)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "secret")
    sent = []

    def fake_urlopen(request, timeout):
        sent.append((request, timeout))
        return Response()

    monkeypatch.setattr(ai_tutor, "urlopen", fake_urlopen)
    assert ai_tutor.explain("Explica la fotosíntesis") == "La fotosíntesis convierte luz en energía."
    request, timeout = sent[0]
    payload = json.loads(request.data)
    assert payload["model"] == "@cf/mistralai/mistral-small-3.1-24b-instruct"
    assert "cualquier tema" in payload["messages"][0]["content"]
    assert payload["messages"][-1] == {"role": "user", "content": "Explica la fotosíntesis"}
    assert ai_tutor.explain("¿Y cómo se aprende?", [{"question": "Una red neuronal", "answer": "Tiene capas."}])
    with_history = json.loads(sent[-1][0].data)["messages"]
    assert with_history[-3:] == [
        {"role": "user", "content": "Una red neuronal"},
        {"role": "assistant", "content": "Tiene capas."},
        {"role": "user", "content": "¿Y cómo se aprende?"},
    ]
    assert "student_id" not in request.data.decode()
    assert request.get_header("Authorization") == "Bearer secret"
    assert timeout == 28
    monkeypatch.setattr(ai_tutor, "urlopen", lambda *_args, **_kwargs: (_ for _ in ()).throw(
        HTTPError(request.full_url, 429, "quota", {}, io.BytesIO(b""))))
    with pytest.raises(ai_tutor.CloudflareAIError, match="límite"):
        ai_tutor.explain("Explica la fotosíntesis")
