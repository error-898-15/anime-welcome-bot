import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    bot_token: str
    admin_ids: frozenset[int]
    data_dir: Path
    db_path: Path
    characters_dir: Path
    backgrounds_dir: Path
    logos_dir: Path
    fonts_dir: Path
    port: int
    enable_health_server: bool
    log_level: str


def _parse_admin_ids(raw: str) -> frozenset[int]:
    ids: set[int] = set()
    for part in raw.split(","):
        cleaned = part.strip()
        if cleaned.lstrip("-").isdigit():
            ids.add(int(cleaned))
    return frozenset(ids)


def load_config() -> Config:
    load_dotenv()

    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token or "Placeholder" in bot_token:
        raise RuntimeError(
            "Missing BOT_TOKEN environment variable. Set BOT_TOKEN in your host's environment settings or .env file."
        )

    admin_ids = _parse_admin_ids(os.getenv("ADMIN_IDS", ""))
    data_dir = Path(os.getenv("DATA_DIR", "data")).resolve()
    characters_dir = data_dir / "characters"
    backgrounds_dir = data_dir / "backgrounds"
    logos_dir = data_dir / "logos"
    fonts_dir = data_dir / "fonts"

    for folder in (data_dir, characters_dir, backgrounds_dir, logos_dir, fonts_dir):
        folder.mkdir(parents=True, exist_ok=True)

    db_path = data_dir / "bot.db"

    port_raw = os.getenv("PORT", "8080").strip()
    port = int(port_raw) if port_raw.isdigit() else 8080

    enable_health = os.getenv("ENABLE_HEALTH_SERVER", "true").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper()

    return Config(
        bot_token=bot_token,
        admin_ids=admin_ids,
        data_dir=data_dir,
        db_path=db_path,
        characters_dir=characters_dir,
        backgrounds_dir=backgrounds_dir,
        logos_dir=logos_dir,
        fonts_dir=fonts_dir,
        port=port,
        enable_health_server=enable_health,
        log_level=log_level,
    )