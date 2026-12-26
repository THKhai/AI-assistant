"""Security: the web server listens on this machine only unless HOST says otherwise (QC finding 2026-12-26);
the Docker image opts in to 0.0.0.0 so the container stays reachable."""
import importlib
import re
from pathlib import Path


def test_default_host_is_loopback(monkeypatch):
    from src.core import config
    monkeypatch.delenv("HOST", raising=False)
    try:
        assert importlib.reload(config).HOST == "127.0.0.1"
    finally:
        importlib.reload(config)


def test_docker_image_listens_on_all_interfaces():
    dockerfile = Path(__file__).resolve().parents[1] / "Dockerfile"
    assert re.search(r"^ENV HOST=0\.0\.0\.0$", dockerfile.read_text(encoding="utf-8"), re.M)
