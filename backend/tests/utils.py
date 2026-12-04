"""Test helpers that are not fixtures."""

from pathlib import Path

from alembic import command
from alembic.config import Config

BACKEND_DIR = Path(__file__).resolve().parents[1]


def alembic_config(database_url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    return cfg


def run_alembic(cfg: Config, action: str, target: str) -> None:
    """Run an alembic command synchronously (call it in a worker thread from async tests)."""
    getattr(command, action)(cfg, target)
