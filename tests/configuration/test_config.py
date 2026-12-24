import pytest

from config.config import getConfig
from config.env_config import DEVELOPMENT_SECRET_KEY, ConfigError, get_bool, get_int


@pytest.mark.parametrize(
    ("value", "expected"),
    [("TRUE", True), ("1", True), ("yes", True), ("on", True),
     ("FALSE", False), ("0", False), ("no", False), ("off", False)],
)
def test_read_boolean_settings(value: str, expected: bool) -> None:
    assert get_bool("SETTING", environ={"SETTING": value}) is expected


def test_rejects_invalid_typed_settings() -> None:
    with pytest.raises(ConfigError, match="SETTING must be a boolean"):
        get_bool("SETTING", environ={"SETTING": "sometimes"})
    with pytest.raises(ConfigError, match="SETTING must be an integer"):
        get_int("SETTING", environ={"SETTING": "many"})


@pytest.mark.parametrize("secret", [None, "", DEVELOPMENT_SECRET_KEY])
def test_production_requires_private_secret(secret: str | None) -> None:
    environ = {"FILMZONE_ENV": "production"}
    if secret is not None:
        environ["FLASK_SECRET_KEY"] = secret
    with pytest.raises(ConfigError, match="FLASK_SECRET_KEY"):
        getConfig(environ)


def test_production_defaults_to_secure_cookies() -> None:
    config = getConfig({
        "FILMZONE_ENV": "production",
        "FLASK_SECRET_KEY": "a-private-secret",
        "PERMANENT_SESSION_LIFETIME": "7200",
    })
    assert config.SESSION_COOKIE_SECURE is True
    assert config.PERMANENT_SESSION_LIFETIME == 7200


def test_unknown_application_environment_is_rejected() -> None:
    with pytest.raises(ConfigError, match="FILMZONE_ENV"):
        getConfig({"FILMZONE_ENV": "staging"})
