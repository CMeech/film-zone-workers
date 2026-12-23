from http.cookies import SimpleCookie

import pytest

from config.config import getConfig
from config.dev_config import DevConfig
from config.env_config import DEVELOPMENT_SECRET_KEY, ConfigError, get_bool, get_int
from config.production_config import ProductionConfig
from config.testing_config import TestConfig as ApplicationTestConfig
from libs.init.init_app import create_app


@pytest.mark.parametrize("value", ["true", "TRUE", "1", "yes", "on"])
def test_get_bool_accepts_true_values(value):
    assert get_bool("SETTING", environ={"SETTING": value}) is True


@pytest.mark.parametrize("value", ["false", "FALSE", "0", "no", "off"])
def test_get_bool_accepts_false_values(value):
    assert get_bool("SETTING", environ={"SETTING": value}) is False


def test_get_bool_rejects_invalid_value():
    with pytest.raises(ConfigError, match="SETTING must be a boolean"):
        get_bool("SETTING", environ={"SETTING": "sometimes"})


def test_get_int_parses_integer():
    assert get_int("SETTING", environ={"SETTING": "6379"}) == 6379


def test_get_int_rejects_invalid_value():
    with pytest.raises(ConfigError, match="SETTING must be an integer"):
        get_int("SETTING", environ={"SETTING": "many"})


@pytest.mark.parametrize("secure", [True, False])
def test_app_uses_explicit_startup_cookie_config(secure: bool):
    config = getConfig(
        {
            "SESSION_COOKIE_SECURE": str(secure),
            "HMAC_SECRET_KEY": "cookie-test-credentials",
            "SESSION_COOKIE_SAMESITE": "Lax",
            "SESSION_COOKIE_DOMAIN": "filmzone.example",
            "SESSION_COOKIE_NAME": "filmzone-session",
        }
    )
    app = create_app(initialize_sqlite=False, initialize_limiter=False, config=config)

    response = app.test_client().get(
        "/auth/login/access", base_url="https://filmzone.example"
    )

    assert response.status_code == 200
    session_cookie = SimpleCookie(response.headers["Set-Cookie"])["filmzone-session"]
    assert session_cookie["domain"] == "filmzone.example"
    assert session_cookie["samesite"] == "Lax"
    assert session_cookie["httponly"]
    assert bool(session_cookie["secure"]) is secure
    assert ("Strict-Transport-Security" in response.headers) is secure


def test_configuration_values_have_expected_types():
    config = getConfig(
        {
            "SESSION_COOKIE_SECURE": "False",
            "CACHE_REDIS_PORT": "6380",
            "CACHE_REDIS_DB": "2",
            "CACHE_DEFAULT_TIMEOUT": "120",
            "PERMANENT_SESSION_LIFETIME": "7200",
            "MAX_BODY_SIZE": "100",
            "MAX_CONTENT_LENGTH": "200",
            "MAX_FORM_MEMORY_SIZE": "300",
        }
    )

    assert config.SESSION_COOKIE_SECURE is False
    assert config.CACHE_REDIS_PORT == 6380
    assert config.CACHE_REDIS_DB == 2
    assert config.CACHE_DEFAULT_TIMEOUT == 120
    assert config.PERMANENT_SESSION_LIFETIME == 7200
    assert config.MAX_BODY_SIZE == 100
    assert config.MAX_CONTENT_LENGTH == 200
    assert config.MAX_FORM_MEMORY_SIZE == 300
    assert all(
        isinstance(value, int)
        for value in (
            config.CACHE_REDIS_PORT,
            config.CACHE_REDIS_DB,
            config.CACHE_DEFAULT_TIMEOUT,
            config.PERMANENT_SESSION_LIFETIME,
            config.MAX_BODY_SIZE,
            config.MAX_CONTENT_LENGTH,
            config.MAX_FORM_MEMORY_SIZE,
        )
    )


@pytest.mark.parametrize("secret", [None, "", DEVELOPMENT_SECRET_KEY])
def test_production_requires_non_default_secret(secret):
    environ = {"FILMZONE_ENV": "production"}
    if secret is not None:
        environ["FLASK_SECRET_KEY"] = secret

    with pytest.raises(ConfigError, match="FLASK_SECRET_KEY"):
        getConfig(environ)


def test_production_accepts_private_secret():
    config = getConfig(
        {"FILMZONE_ENV": "production", "FLASK_SECRET_KEY": "a-private-secret"}
    )

    assert isinstance(config, ProductionConfig)
    assert config.FLASK_SECRET_KEY == "a-private-secret"
    assert config.SESSION_COOKIE_SECURE is True


def test_production_allows_explicit_insecure_cookie_override():
    config = getConfig(
        {
            "FILMZONE_ENV": "production",
            "FLASK_SECRET_KEY": "a-private-secret",
            "SESSION_COOKIE_SECURE": "false",
        }
    )

    assert config.SESSION_COOKIE_SECURE is False


@pytest.mark.parametrize(
    ("environ", "config_type", "expected_path"),
    [
        ({"RUN_TESTS": "true"}, ApplicationTestConfig, "stats-data/stats-test.db"),
        ({"RUN_TESTS": "true", "DB_FILE": "custom.db"}, ApplicationTestConfig, "custom.db"),
        ({"RUN_TESTS": "false", "DB_FILE": "custom.db"}, DevConfig, "custom.db"),
    ],
    ids=["test-default", "test-override", "development-override"],
)
def test_database_path_selection(environ, config_type, expected_path):
    config = getConfig(environ)

    assert isinstance(config, config_type)
    assert config.DB_FILE == expected_path


def test_unknown_application_environment_is_rejected():
    with pytest.raises(ConfigError, match="FILMZONE_ENV"):
        getConfig({"FILMZONE_ENV": "staging"})
