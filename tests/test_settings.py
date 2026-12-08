from sqlalchemy.engine import make_url

from src.app.settings import Settings


def test_db_url_escapes_special_chars_in_password():
    s = Settings(
        _env_file=None,
        DB_USER="santa",
        DB_PASSWORD="p@ss:w/rd",
        DB_HOST="db",
        DB_PORT=5432,
        DB_NAME="santa",
        TOKEN="x",
    )

    url = make_url(s.DB_URL)

    assert url.drivername == "postgresql+asyncpg"
    assert url.username == "santa"
    assert url.password == "p@ss:w/rd"
    assert url.host == "db"
    assert url.port == 5432
    assert url.database == "santa"
