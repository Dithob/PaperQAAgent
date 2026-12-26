import pytest

from app.services.url_security import validate_outbound_url


def test_outbound_url_rejects_private_networks() -> None:
    with pytest.raises(ValueError, match="private network"):
        validate_outbound_url("http://127.0.0.1:8000/internal")


def test_outbound_url_rejects_credentials() -> None:
    with pytest.raises(ValueError, match="credentials"):
        validate_outbound_url("https://user:pass@example.com/paper.pdf")


def test_provider_host_resolving_to_private_address_is_blocked(monkeypatch):
    import socket

    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", 443))
    ])
    with pytest.raises(ValueError, match="private network"):
        validate_outbound_url("https://api.openai.com/v1")
