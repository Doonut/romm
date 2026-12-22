"""Checks that the Docker image's nginx keeps share tokens out of its access log."""

import re
from pathlib import Path

import pytest

NGINX_CONF = (
    Path(__file__).resolve().parents[2] / "docker" / "nginx" / "default.conf"
).read_text()


@pytest.mark.parametrize(
    ("uri", "masked"),
    [
        ("/api/share/s3cret", True),
        ("/api/share/s3cret?download=1", True),
        ("//api//share/s3cret", True),
        ("/api/roms/1/share-links", False),
        ("/rom/1?next=/api/share/", False),
    ],
)
def test_share_tokens_are_masked(uri: str, masked: bool):
    block = re.search(r"map \$request_uri \$logged_uri \{(.*?)\}", NGINX_CONF, re.S)
    assert block is not None
    rule = re.search(r'"~([^"]+)"\s+"([^"]+)";', block.group(1))
    assert rule is not None

    assert bool(re.search(rule.group(1), uri)) is masked
    assert "s3cret" not in rule.group(2)


def test_the_log_format_only_uses_the_masked_uri():
    log_format = re.search(r"log_format romm_logs (.*?);", NGINX_CONF, re.S)
    assert log_format is not None

    assert "$logged_uri" in log_format.group(1)
    # Each of these variables holds the raw path, and so the token.
    assert not re.search(r"\$(request_uri|request|uri)\b", log_format.group(1))
