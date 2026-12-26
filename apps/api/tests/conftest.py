"""Never run local unit tests against an operator's database or model keys."""
import os
import socket
from types import SimpleNamespace

import pytest

os.environ["PAPERQA_OFFLINE"] = "1"


@pytest.fixture(autouse=True)
def provider_dns(monkeypatch, request):
    """Mock DNS together with the provider HTTP fixtures, never actual network calls."""
    if request.path.name not in {"test_agent.py", "test_llm_providers.py", "test_streaming.py"}:
        return
    from app.services import url_security

    def resolve(host, port, **kwargs):
        if host in {"api.openai.com", "api.anthropic.com", "generativelanguage.googleapis.com"}:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        return socket.getaddrinfo(host, port, **kwargs)

    monkeypatch.setattr(url_security, "socket", SimpleNamespace(
        getaddrinfo=resolve, SOCK_STREAM=socket.SOCK_STREAM
    ))
