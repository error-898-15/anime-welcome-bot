import asyncio
import html
import logging
from pathlib import Path

from PIL import ImageFont
from telegram import Message, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from bot.handlers import admin
from bot.themes import THEME_COLOR_FIELDS, get_default_theme, normalize_hex
from bot.utils import (
    is_authorized_admin,
    is_super_admin,
    restore_backup_zip,
    sanitize_filename,
    validate_and_save_font,
    validate_and_save_image,
)

logger = logging.getLogger("bot.admin_inputs")

MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024  # Telegram Bot API download limit

IMAGE_ACTIONS = {"char", "bg", "logo"}
FILE_ACTIONS = {"font", "restore_zip"}


async def _reply(message: Message, text: str) -> None:
    await message.reply_text(text, parse_mode=ParseMode.HTML)


async def _download_bytes(message: Message) -> tuple[bytes, str] | None:
    """Download the photo/document attached to a message. Returns (bytes, file_name)."""
    if message.document:
        doc = message.document
        if doc.file_size and doc.file_size > MAX_DOWNLOAD_BYTES:
            await _reply(message, "❌ File is too large (Telegram bots can download max 20 MB).")
            return None
        tg_file = await doc.get_file()
        data = await tg_file.download_as_bytearray()
        return bytes(data), doc.file_name or "upload"
    if message.photo:
        tg_file = await message.photo[-1].get_file()
        data = await tg_file.download_as_bytearray()
        return bytes(data), "photo.png"
    return None


def _asset_label(file_name: str, fallback: str) -> str:
    stem = Path(file_name).stem if file_name else ""
    return (sanitize_filename(stem, fallback) or fallback)[:40]


async def handle_admin_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    if not message or not user:
        return
    if not is_authorized_admin(user.id, context):
        return

    action = context.user_data.get("awaiting_input")
    if not action:
        return

    db = context.bot_data["db"]
    config = context.bot_data["config"]
    text = (message.text or "").strip()
    base_action = action.split(":", 1)[0]

    # ---------- Media inputs ----------
    if base_action in IMAGE_ACTIONS or base_action in FILE_ACTIONS:
        if not (message.photo or message.document):
            await _reply(message, "⚠️ Please send a <b>photo or file</b> (or press Cancel).")
            return

        downloaded = await _download_bytes(message)
        if downloaded is None:
            return
        raw, file_name = downloaded

        try:
            if base_action == "char":
                path = await asyncio.to_thread(
                    validate_and_save_image, raw, config.characters_dir, "char"
                )
                aid = db.add_asset("character", _asset_label(file_name, "character"), str(path))
                db.set_setting("active_character_id", aid)
                db.set_setting("character_enabled", True)
                context.user_data.pop("awaiting_input", None)
                await _reply(message, "✅ Anime character uploaded and activated.")
                await admin.show_banner_menu(update, context)

            elif base_action == "bg":
                path = await asyncio.to_thread(
                    validate_and_save_image, raw, config.backgrounds_dir, "bg", 2000
                )
                aid = db.add_asset("background", _asset_label(file_name, "background"), str(path))
                db.set_setting("active_background_id", aid)
                context.user_data.pop("awaiting_input", None)
                await _reply(message, "✅ Background uploaded and activated.")
                await admin.show_banner_menu(update, context)

            elif base_action == "logo":
                path = await asyncio.to_thread(
                    validate_and_save_image, raw, config.logos_dir, "logo", 600
                )
                aid = db.add_asset("logo", _asset_label(file_name, "logo"), str(path))
                db.set_setting("active_logo_id", aid)
                db.set_setting("logo_enabled", True)
                context.user_data.pop("awaiting_input", None)
                await _reply(message, "✅ Logo uploaded and enabled.")
                await admin.show_banner_menu(update, context)

            elif base_action == "font":
                path = await asyncio.to_thread(
                    validate_and_save_font, raw, config.fonts_dir, file_name
                )
                try:
                    ImageFont.truetype(str(path), size=20)
                except Exception:
                    path.unlink(missing_ok=True)
                    raise ValueError("That file is not a valid font.")
                db.add_asset("font", _asset_label(file_name, "font"), str(path))
                db.set_setting("active_font", str(path))
                context.user_data.pop("awaiting_input", None)
                await _reply(message, "✅ Font uploaded and activated.")
                await admin.show_banner_menu(update, context)

            elif base_action == "restore_zip":
                count = await asyncio.to_thread(restore_backup_zip, raw, config, db)
                context.user_data.pop("awaiting_input", None)
                await _reply(message, f"✅ Backup restored ({count} asset files).")
                await admin.show_dashboard(update, context)

        except ValueError as exc:
            await _reply(message, f"❌ {html.escape(str(exc))}")
        except Exception as exc:  # corrupt image, bad zip, etc.
            logger.warning("Admin upload failed (%s): %s", base_action, exc)
            await _reply(message, "❌ Could not process that file. Make sure it is a valid file and try again.")
        return

    # ---------- Text inputs ----------
    if not text:
        await _reply(message, "⚠️ Please send <b>text</b> for this setting (or press Cancel).")
        return

    if base_action == "banner_title":
        if len(text) > 40:
            await _reply(message, "❌ Title is too long (max 40 characters).")
            return
        db.set_setting("banner_title", text)
        context.user_data.pop("awaiting_input", None)
        await admin.show_banner_menu(update, context)

    elif base_action == "banner_subtitle":
        if len(text) > 80:
            await _reply(message, "❌ Subtitle is too long (max 80 characters).")
            return
        db.set_setting("banner_subtitle", text)
        context.user_data.pop("awaiting_input", None)
        await admin.show_banner_menu(update, context)

    elif base_action == "group_override":
        db.set_setting("group_display_override", "" if text == "-" else text[:60])
        context.user_data.pop("awaiting_input", None)
        await admin.show_banner_menu(update, context)

    elif base_action == "welcome_captions":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not lines:
            await _reply(message, "❌ Please send at least one caption line.")
            return
        if any(len(ln) > 300 for ln in lines) or len(lines) > 20:
            await _reply(message, "❌ Max 20 lines, each up to 300 characters.")
            return
        db.set_setting("welcome_captions", lines)
        context.user_data.pop("awaiting_input", None)
        await admin.show_welcome_settings(update, context)

    elif base_action == "save_theme":
        name = text[:30]
        cfg = db.get_setting("active_theme_config") or get_default_theme()
        db.save_custom_theme(name, cfg)
        cfg["name"] = name
        db.set_setting("active_theme_name", name)
        db.set_setting("active_theme_config", cfg)
        context.user_data.pop("awaiting_input", None)
        await admin.show_theme_menu(update, context)

    elif base_action == "auto_delete":
        if not text.isdigit() or int(text) > 86400:
            await _reply(message, "❌ Enter a whole number of seconds between 0 and 86400.")
            return
        db.set_setting("auto_delete_seconds", int(text))
        context.user_data.pop("awaiting_input", None)
        await admin.show_welcome_settings(update, context)

    elif base_action == "add_admin":
        if not is_super_admin(user.id, context):
            context.user_data.pop("awaiting_input", None)
            await _reply(message, "❌ Only Super Admins can add admins.")
            return
        if not text.isdigit():
            await _reply(message, "❌ Send a numeric Telegram User ID.")
            return
        db.add_admin(int(text), added_by=user.id)
        context.user_data.pop("awaiting_input", None)
        await admin.show_bot_settings(update, context)

    elif base_action == "hex":
        field = action.split(":", 1)[1] if ":" in action else ""
        valid_fields = {f for f, _ in THEME_COLOR_FIELDS}
        hex_val = normalize_hex(text)
        if field not in valid_fields:
            context.user_data.pop("awaiting_input", None)
            await admin.show_theme_colors_menu(update, context)
            return
        if hex_val is None:
            await _reply(message, "❌ Invalid hex code. Example: <code>#8B5CF6</code>")
            return
        cfg = db.get_setting("active_theme_config") or get_default_theme()
        cfg[field] = hex_val
        cfg["name"] = "Custom Theme"
        db.set_setting("active_theme_name", "Custom Theme")
        db.set_setting("active_theme_config", cfg)
        context.user_data.pop("awaiting_input", None)
        await admin.show_theme_colors_menu(update, context)

    elif base_action in ("gtitle", "gcap"):
        try:
            chat_id = int(action.split(":", 1)[1])
        except (IndexError, ValueError):
            context.user_data.pop("awaiting_input", None)
            await admin.show_groups_list(update, context)
            return
        if base_action == "gtitle":
            db.update_chat_override(chat_id, "banner_title", text[:40])
        else:
            db.update_chat_override(chat_id, "welcome_captions", [text[:300]])
        context.user_data.pop("awaiting_input", None)
        await admin.show_single_group(update, context, chat_id)

    else:
        context.user_data.pop("awaiting_input", None)
        await _reply(message, "⚠️ Unknown input state. Use /admin to start again.")
