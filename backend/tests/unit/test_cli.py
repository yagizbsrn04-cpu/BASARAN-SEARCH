import hashlib

import pytest

from novasearch.cli import main


def test_admin_key_prints_a_matching_hash(capsys: pytest.CaptureFixture[str]) -> None:
    main(["admin-key"])
    key_line, hash_line = capsys.readouterr().out.splitlines()
    key = key_line.rsplit(" ", 1)[1]
    assert len(key) >= 43  # 256 bits in base64url
    assert hash_line == f"NOVA_ADMIN_KEY_SHA256={hashlib.sha256(key.encode()).hexdigest()}"
