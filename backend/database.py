"""SQLAlchemy database configuration and connectivity helpers for MySQL 8."""

from typing import Generator, Optional, Tuple

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from backend.config import get_settings

Base = declarative_base()


def create_mysql_engine(include_database: bool = True):
    """Create a SQLAlchemy engine configured for MySQL 8 with UTF-8mb4."""
    settings = get_settings()
    return create_engine(
        settings.build_mysql_url(include_database=include_database),
        pool_pre_ping=True,
        pool_recycle=3600,
        echo=False,
    )


engine = create_mysql_engine(include_database=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per request with automatic rollback on failure."""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db(target_engine: Optional[Engine] = None) -> None:
    """Create missing database tables and additive nullable columns safely without data loss."""
    import backend.models  # noqa: F401  Ensure all ORM models are registered on Base.metadata

    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)

    inspector = inspect(eng)
    if inspector.has_table("competitors"):
        existing_cols = {col["name"] for col in inspector.get_columns("competitors")}
        if "logo_url" not in existing_cols:
            with eng.begin() as conn:
                conn.execute(text("ALTER TABLE competitors ADD COLUMN logo_url VARCHAR(500) NULL"))


def _sanitize_db_error(err: Exception, secret: str) -> str:
    """Strip secret strings from error messages before surfacing diagnostics."""
    msg = str(err)
    if secret:
        msg = msg.replace(secret, "***")
    return msg


def check_mysql_connectivity() -> Tuple[bool, str]:
    """Verify MySQL server authentication and target database accessibility."""
    settings = get_settings()
    secret = settings.mysql_password.get_secret_value()
    test_engine = create_mysql_engine(include_database=True)
    try:
        with test_engine.connect() as conn:
            row = conn.execute(text("SELECT VERSION(), DATABASE()")).fetchone()
            version_str = row[0] if row else "unknown"
            db_name = row[1] if row else settings.mysql_database
            return True, f"Connected to MySQL {version_str} (database: {db_name})"
    except SQLAlchemyError as exc:
        return False, _sanitize_db_error(exc, secret)
    finally:
        test_engine.dispose()


def check_session_connectivity(db: Session) -> Tuple[bool, str]:
    """Verify database connectivity using an existing SQLAlchemy session."""
    settings = get_settings()
    secret = settings.mysql_password.get_secret_value()
    dialect_name = db.bind.dialect.name if db.bind is not None else "unknown"
    try:
        if dialect_name == "mysql":
            row = db.execute(text("SELECT VERSION(), DATABASE()")).fetchone()
            version_str = row[0] if row else "unknown"
            db_name = row[1] if row else settings.mysql_database
            return True, f"Connected to MySQL {version_str} (database: {db_name})"
        if dialect_name == "sqlite":
            row = db.execute(text("SELECT sqlite_version()")).fetchone()
            version_str = row[0] if row else "unknown"
            return True, f"Connected to SQLite {version_str} (isolated test session)"
        db.execute(text("SELECT 1")).fetchone()
        return True, f"Connected to {dialect_name}"
    except SQLAlchemyError as exc:
        return False, _sanitize_db_error(exc, secret)
