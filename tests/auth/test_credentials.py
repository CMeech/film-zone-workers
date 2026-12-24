import hashlib
import hmac

import pytest
from flask import Flask

from config.config import getConfig
from config.env_config import ConfigError
from libs.auth.credentials import hash_credential, verify_credential
from libs.init.init_app import set_app_properties


@pytest.mark.parametrize("key", [None, "", " ", "session-key"])
def test_rejects_missing_or_reused_credential_key(key: str | None) -> None:
    environ = {"FLASK_SECRET_KEY": "session-key"}
    if key is not None:
        environ["HMAC_SECRET_KEY"] = key
    with pytest.raises(ConfigError, match="HMAC_SECRET_KEY"):
        set_app_properties(Flask(__name__), getConfig(environ))


def test_credential_check_preserves_exact_utf8() -> None:
    app = Flask(__name__)
    key = b"credentials-test-key"
    app.config["HMAC_SECRET_KEY"] = key
    expected = hmac.new(key, " É ".encode(), "sha256").hexdigest()
    with app.app_context():
        assert hash_credential(" É ") == expected
        assert verify_credential(expected, " É ")
        assert not verify_credential(expected, "é")
        assert not verify_credential(hashlib.sha256(" É ".encode()).hexdigest(), " É ")
