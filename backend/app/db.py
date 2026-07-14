from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import DB_PATH, ensure_dirs


class Base(DeclarativeBase):
    pass


ensure_dirs()
engine = create_engine(
    f"sqlite:///{DB_PATH}",
    connect_args={"check_same_thread": False},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def migrate():
    """Create tables and apply the v1 -> v2 (multi-channel) migration:
    add channel_id columns where missing and backfill a default channel."""
    Base.metadata.create_all(engine)
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in ("assets", "rundown_items", "as_run_log"):
            cols = {c["name"] for c in insp.get_columns(table)}
            if "channel_id" not in cols:
                conn.execute(text(
                    f"ALTER TABLE {table} ADD COLUMN channel_id INTEGER DEFAULT 1"
                ))
        n = conn.execute(text("SELECT COUNT(*) FROM channels")).scalar()
        if n == 0:
            conn.execute(text(
                "INSERT INTO channels (id, name, created_at) "
                "VALUES (1, 'Channel 1', CURRENT_TIMESTAMP)"
            ))
