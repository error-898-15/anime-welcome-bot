import html
import io
import os
import random
import re
import time
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image
from telegram import InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest, TelegramError
from telegram.ext import ContextTypes

MAX_IMAGE_BYTES = 8 * 1024 * 1024  # 8 MB
MAX_FONT_BYTES = 5 * 1024 * 1024   # 5 MB
MAX_ZIP_BYTES = 40 * 1024 * 1024   # 40 MB


def is_authorized_admin(user_id: int | None, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if user_id is None:
        return False
    config = context.bot_data["config"]
    if user_id in config.admin_ids:
        return True
    db = context.bot_data["db"]
    return db.is_db_admin(user_id)


def is_super_admin(user_id: int | None, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if user_id is None:
        return False
    config = context.bot_data["config"]
    return user_id in config.admin_ids


def sanitize_filename(name: str, fallback: str = "file") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", name).strip("._")
    return cleaned[:64] or fallback


def validate_and_save_image(
    raw_bytes: bytes,
    dest_dir: Path,
    prefix: str,
    max_side: int = 1600,
) -> Path:
    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise ValueError("Image is larger than 8 MB. Please send a smaller file.")

    bio = io.BytesIO(raw_bytes)
    with Image.open(bio) as verify_img:
        verify_img.verify()

    bio.seek(0)
    with Image.open(bio) as img:
        img = img.convert("RGBA")
        if max(img.width, img.height) > max_side:
            img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)

        filename = f"{prefix}_{int(time.time() * 1000)}.png"
        dest_path = dest_dir / filename
        img.save(dest_path, format="PNG", optimize=True)
        return dest_path


def validate_and_save_font(raw_bytes: bytes, dest_dir: Path, orig_name: str) -> Path:
    if len(raw_bytes) > MAX_FONT_BYTES:
        raise ValueError("Font file exceeds 5 MB.")
    ext = Path(orig_name).suffix.lower()
    if ext not in (".ttf", ".otf"):
        raise ValueError("Only .ttf and .otf font files are supported.")
    safe_base = sanitize_filename(Path(orig_name).stem, "custom_font")
    dest_path = dest_dir / f"{safe_base}_{int(time.time())}{ext}"
    dest_path.write_bytes(raw_bytes)
    return dest_path


def format_welcome_caption(
    settings: dict[str, Any],
    user_id: int,
    display_name: str,
    username: str | None,
    group_title: str,
    member_count: int | str = "?",
    via_invite: bool = False,
) -> str:
    templates = settings.get("welcome_captions") or [
        "{name} has fluttered in, like a butterfly on the wind."
    ]
    if isinstance(templates, str):
        templates = [templates]

    if settings.get("random_caption_rotation", True) and len(templates) > 1:
        template = random.choice(templates)
    else:
        template = templates[0]

    safe_name = html.escape(display_name)
    safe_group = html.escape(group_title)
    mention = f'<a href="tg://user?id={user_id}">{safe_name}</a>'
    uname = f"@{html.escape(username)}" if username else safe_name

    caption = (
        template.replace("{name}", safe_name)
        .replace("{mention}", mention)
        .replace("{username}", uname)
        .replace("{group}", safe_group)
        .replace("{count}", str(member_count))
    )

    if via_invite and settings.get("invite_notice_enabled", True):
        caption = f"{caption}\n\n<i>Joined via invite link</i>"

    return caption[:1020]


def format_duration(seconds: int) -> str:
    if seconds <= 0:
        return "Off"
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    return f"{seconds // 3600}h"


def format_uptime(start_time: float) -> str:
    elapsed = max(0, int(time.time() - start_time))
    days, rem = divmod(elapsed, 86400)
    hours, rem = divmod(rem, 3600)
    mins, _ = divmod(rem, 60)
    if days > 0:
        return f"{days}d {hours}h {mins}m"
    if hours > 0:
        return f"{hours}h {mins}m"
    return f"{mins}m"


async def safe_edit_or_send(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    text: str,
    reply_markup: InlineKeyboardMarkup,
) -> None:
    query = update.callback_query
    if query and query.message:
        # If current message is a photo (e.g., from Preview), replace with a clean text menu
        if query.message.photo:
            chat_id = query.message.chat_id
            try:
                await query.message.delete()
            except TelegramError:
                pass
            await context.bot.send_message(
                chat_id=chat_id,
                text=text,
                reply_markup=reply_markup,
                parse_mode=ParseMode.HTML,
            )
            return
        try:
            await query.edit_message_text(
                text=text,
                reply_markup=reply_markup,
                parse_mode=ParseMode.HTML,
            )
            return
        except BadRequest as exc:
            if "Message is not modified" in str(exc):
                return
            await context.bot.send_message(
                chat_id=query.message.chat_id,
                text=text,
                reply_markup=reply_markup,
                parse_mode=ParseMode.HTML,
            )
            return

    if update.effective_chat:
        await context.bot.send_message(
            chat_id=update.effective_chat.id,
            text=text,
            reply_markup=reply_markup,
            parse_mode=ParseMode.HTML,
        )


def build_backup_zip(config: Any, db: Any) -> io.BytesIO:
    tmp_db = config.data_dir / f"backup_tmp_{int(time.time())}.db"
    db.create_backup_copy(tmp_db)

    mem_zip = io.BytesIO()
    try:
        with zipfile.ZipFile(mem_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(tmp_db, arcname="bot.db")
            for sub in ("characters", "backgrounds", "logos", "fonts"):
                folder = config.data_dir / sub
                if folder.exists():
                    for file_path in folder.iterdir():
                        if file_path.is_file():
                            zf.write(file_path, arcname=f"{sub}/{file_path.name}")
    finally:
        if tmp_db.exists():
            tmp_db.unlink()

    mem_zip.seek(0)
    return mem_zip


def restore_backup_zip(raw_bytes: bytes, config: Any, db: Any) -> int:
    if len(raw_bytes) > MAX_ZIP_BYTES:
        raise ValueError("Backup zip exceeds 40 MB limit.")

    mem_zip = io.BytesIO(raw_bytes)
    restored_files = 0
    with zipfile.ZipFile(mem_zip, mode="r") as zf:
        names = zf.namelist()
        if "bot.db" not in names:
            raise ValueError("Invalid backup archive: bot.db missing.")

        allowed_prefixes = ("characters/", "backgrounds/", "logos/", "fonts/")
        for member in names:
            norm = os.path.normpath(member).replace("\\", "/")
            if norm.startswith("..") or os.path.isabs(norm):
                raise ValueError("Unsafe file path detected in backup archive.")

        # Extract assets first
        for member in names:
            norm = member.replace("\\", "/")
            if norm.endswith("/"):
                continue
            if norm == "bot.db":
                continue
            if any(norm.startswith(p) for p in allowed_prefixes):
                target = (config.data_dir / norm).resolve()
                if not str(target).startswith(str(config.data_dir.resolve())):
                    raise ValueError("Invalid archive path.")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read(member))
                restored_files += 1

        # Restore SQLite safely by closing, replacing, and reopening
        db_bytes = zf.read("bot.db")
        db.close()
        config.db_path.write_bytes(db_bytes)
        # Re-open connection in-place
        new_db = type(db)(config.db_path)
        new_db.init_db()
        db._conn = new_db._conn

    # Asset paths in the DB are absolute and may point to the old server's folders.
    # Re-point them to this server's data directory.
    type_dirs = {
        "character": "characters",
        "background": "backgrounds",
        "logo": "logos",
        "font": "fonts",
    }
    font_remap: dict[str, str] = {}
    for asset_type, sub in type_dirs.items():
        for asset in db.list_assets(asset_type):
            new_path = str(config.data_dir / sub / Path(asset["file_path"].replace("\\", "/")).name)
            if new_path != asset["file_path"]:
                with db._lock:
                    db._conn.execute(
                        "UPDATE assets SET file_path = ? WHERE id = ?", (new_path, asset["id"])
                    )
                    db._conn.commit()
                font_remap[asset["file_path"]] = new_path
    active_font = db.get_setting("active_font")
    if isinstance(active_font, str) and active_font in font_remap:
        db.set_setting("active_font", font_remap[active_font])
    return restored_files