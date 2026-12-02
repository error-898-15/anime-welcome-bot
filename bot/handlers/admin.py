import asyncio
import html
import io
import logging
from typing import Any

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatType, ParseMode
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from bot.banner_generator import generate_welcome_banner
from bot.themes import COLOR_SWATCHES, PREDEFINED_THEMES, THEME_COLOR_FIELDS
from bot.utils import (
    build_backup_zip,
    format_duration,
    format_uptime,
    format_welcome_caption,
    is_authorized_admin,
    is_super_admin,
    safe_edit_or_send,
)

logger = logging.getLogger("bot.admin")


# -------------------- BASIC COMMANDS --------------------
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    chat = update.effective_chat
    if not chat or not update.message:
        return

    if chat.type != ChatType.PRIVATE:
        await update.message.reply_text(
            "Anime Welcome Bot is active here! Message me in private and use /admin to configure banners."
        )
        return

    if is_authorized_admin(user.id if user else None, context):
        await show_dashboard(update, context)
    else:
        uid = user.id if user else "Unknown"
        await update.message.reply_text(
            f"Hello! This bot automatically generates anime welcome banners for authorized groups.\n\n"
            f"Your Telegram User ID: <code>{uid}</code>\n"
            f"<i>Only authorized admins can open the Admin Panel.</i>",
            parse_mode=ParseMode.HTML,
        )


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    chat = update.effective_chat
    if not chat or not update.message:
        return

    if chat.type != ChatType.PRIVATE:
        await update.message.reply_text("Please open our private DM chat and send /admin there.")
        return

    if not is_authorized_admin(user.id if user else None, context):
        await update.message.reply_text("Access denied. You are not an authorized bot admin.")
        return

    context.user_data.pop("awaiting_input", None)
    await show_dashboard(update, context)


async def cmd_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    uid = update.effective_user.id if update.effective_user else "Unknown"
    cid = update.effective_chat.id if update.effective_chat else "Unknown"
    await update.message.reply_text(
        f"Your User ID: <code>{uid}</code>\nCurrent Chat ID: <code>{cid}</code>",
        parse_mode=ParseMode.HTML,
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    text = (
        "<b>Anime Welcome Bot Guide</b>\n\n"
        "1. Add this bot to your Group, Supergroup, or Channel.\n"
        "2. Promote it to <b>Administrator</b> (with Post Messages for channels, and Delete Messages if using auto-delete).\n"
        "3. Open a private DM with the bot and send /admin to customize banners, upload transparent PNG anime characters, pick themes, and preview changes.\n\n"
        "<i>Tip: When uploading a transparent PNG character, send it as a File/Document so Telegram keeps transparency!</i>"
    )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)


# -------------------- MENUS --------------------
async def show_dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db = context.bot_data["db"]
    s = db.get_all_settings()
    chats = db.list_chats(active_only=True)
    char_asset = db.get_asset(s.get("active_character_id"))
    char_name = html.escape(char_asset["name"]) if char_asset else "None uploaded"
    uptime = format_uptime(context.bot_data.get("start_time", 0.0))
    today_count = db.get_today_welcomed()
    total_count = s.get("total_welcomed", 0)
    status_icon = "🟢 Active" if s.get("welcome_enabled", True) else "🔴 Paused"
    pending_note = "\n⚠️ <i>You have unsaved preview edits (open Preview to Apply or Revert).</i>" if s.get("admin_snapshot") else ""

    text = (
        "<b>🌸 Anime Welcome Bot — Dashboard</b>\n\n"
        f"• <b>Bot Status:</b> {status_icon} (Uptime: {uptime})\n"
        f"• <b>Total Welcomed:</b> {total_count} (Today: {today_count})\n"
        f"• <b>Active Groups/Channels:</b> {len(chats)}\n"
        f"• <b>Current Theme:</b> {html.escape(str(s.get('active_theme_name')))}\n"
        f"• <b>Anime Character:</b> {char_name}\n"
        f"• <b>Banner Size:</b> {s.get('banner_width')}×{s.get('banner_height')} | Layout: {s.get('layout')}"
        f"{pending_note}"
    )

    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🎨 Banner Customization", callback_data="adm:ban"),
                InlineKeyboardButton("🌈 Theme Customization", callback_data="adm:thm"),
            ],
            [
                InlineKeyboardButton("👋 Welcome Settings", callback_data="adm:wel"),
                InlineKeyboardButton("👁 Preview Banner", callback_data="adm:prv"),
            ],
            [
                InlineKeyboardButton("⚙️ Bot Settings", callback_data="adm:bot"),
                InlineKeyboardButton("💾 Backup / Restore", callback_data="adm:bkp"),
            ],
            [InlineKeyboardButton("🔄 Refresh Dashboard", callback_data="adm:dash")],
        ]
    )
    await safe_edit_or_send(update, context, text, kb)


async def show_banner_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db = context.bot_data["db"]
    db.ensure_snapshot()
    s = db.get_all_settings()
    char_asset = db.get_asset(s.get("active_character_id"))
    bg_asset = db.get_asset(s.get("active_background_id"))
    logo_asset = db.get_asset(s.get("active_logo_id"))

    text = (
        "<b>🎨 Banner Customization</b>\n\n"
        f"• <b>Title:</b> {html.escape(str(s.get('banner_title')))}\n"
        f"• <b>Subtitle:</b> {html.escape(str(s.get('banner_subtitle')))}\n"
        f"• <b>Character:</b> {html.escape(char_asset['name']) if char_asset else 'None'}\n"
        f"• <b>Background:</b> {html.escape(bg_asset['name']) if bg_asset else 'Theme Gradient'}\n"
        f"• <b>Logo:</b> {html.escape(logo_asset['name']) if logo_asset else 'None'} ({'On' if s.get('logo_enabled') else 'Off'})\n"
        f"• <b>Layout:</b> {s.get('layout')} | <b>Border:</b> {s.get('border_style')}\n"
        f"• <b>Font:</b> {html.escape(str(s.get('active_font')))} | <b>PFP Size:</b> {s.get('pfp_size')}\n"
        f"• <b>Char Pos:</b> {s.get('char_position')} | <b>Size:</b> {s.get('banner_width')}×{s.get('banner_height')}"
    )

    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🧝 Anime Character", callback_data="adm:chr_menu"),
                InlineKeyboardButton("🖼 Background Image", callback_data="adm:bg_menu"),
            ],
            [
                InlineKeyboardButton("🏷 Banner Logo", callback_data="adm:logo_menu"),
                InlineKeyboardButton("✏️ Banner Title", callback_data="adm:in:banner_title"),
            ],
            [
                InlineKeyboardButton("💬 Banner Subtitle", callback_data="adm:in:banner_subtitle"),
                InlineKeyboardButton("👥 Group Name Display", callback_data="adm:grp_disp"),
            ],
            [
                InlineKeyboardButton("📐 Banner Layout", callback_data="adm:lay_menu"),
                InlineKeyboardButton("🔲 Border Style", callback_data="adm:brd_menu"),
            ],
            [
                InlineKeyboardButton("🔤 Font Style", callback_data="adm:fnt_menu"),
                InlineKeyboardButton("⭕ PFP Size", callback_data="adm:pfps_menu"),
            ],
            [
                InlineKeyboardButton("📍 Character Position", callback_data="adm:cpos_menu"),
                InlineKeyboardButton("📏 Dimensions", callback_data="adm:dim_menu"),
            ],
            [
                InlineKeyboardButton("👁 Preview", callback_data="adm:prv"),
                InlineKeyboardButton("⬅️ Dashboard", callback_data="adm:dash"),
            ],
        ]
    )
    await safe_edit_or_send(update, context, text, kb)


async def show_theme_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db = context.bot_data["db"]
    db.ensure_snapshot()
    s = db.get_all_settings()
    active_name = s.get("active_theme_name", "Royal Purple")
    custom_themes = db.list_custom_themes()

    text = (
        "<b>🌈 Theme Customization</b>\n\n"
        f"Current Theme: <b>{html.escape(str(active_name))}</b>\n"
        "Select a built-in theme, customize colors, or save your own custom theme."
    )

    rows: list[list[InlineKeyboardButton]] = []
    preset_names = list(PREDEFINED_THEMES.keys())
    for i in range(0, len(preset_names), 2):
        row = []
        for name in preset_names[i : i + 2]:
            mark = "✅ " if name == active_name else ""
            row.append(InlineKeyboardButton(f"{mark}{name}", callback_data=f"adm:thm_pre:{name}"))
        rows.append(row)

    for ct in custom_themes[:6]:
        mark = "✅ " if ct["name"] == active_name else "🎨 "
        rows.append(
            [
                InlineKeyboardButton(f"{mark}{ct['name']}", callback_data=f"adm:thm_csel:{ct['id']}"),
                InlineKeyboardButton("🗑", callback_data=f"adm:thm_cdel:{ct['id']}"),
            ]
        )

    rows.append(
        [
            InlineKeyboardButton("🎨 Edit Theme Colors", callback_data="adm:thm_colors"),
            InlineKeyboardButton("💾 Save as Custom Theme", callback_data="adm:in:save_theme"),
        ]
    )
    rows.append(
        [
            InlineKeyboardButton("👁 Preview", callback_data="adm:prv"),
            InlineKeyboardButton("⬅️ Dashboard", callback_data="adm:dash"),
        ]
    )
    await safe_edit_or_send(update, context, text, InlineKeyboardMarkup(rows))


async def show_theme_colors_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db = context.bot_data["db"]
    s = db.get_all_settings()
    cfg = s.get("active_theme_config") or {}

    lines = ["<b>🎨 Edit Theme Colors</b>\n"]
    rows: list[list[InlineKeyboardButton]] = []
    for field, label in THEME_COLOR_FIELDS:
        val = cfg.get(field, "#FFFFFF")
        lines.append(f"• <b>{label}:</b> <code>{val}</code>")
        rows.append([InlineKeyboardButton(f"{label} ({val})", callback_data=f"adm:tcol:{field}")])

    rows.append([InlineKeyboardButton("⬅️ Back to Themes", callback_data="adm:thm")])
    await safe_edit_or_send(update, context, "\n".join(lines), InlineKeyboardMarkup(rows))


async def show_color_picker(
    update: Update, context: ContextTypes.DEFAULT_TYPE, field: str
) -> None:
    db = context.bot_data["db"]
    cfg = db.get_setting("active_theme_config") or {}
    current = cfg.get(field, "#FFFFFF")
    label = dict(THEME_COLOR_FIELDS).get(field, field)

    text = (
        f"<b>🎨 Pick Color: {label}</b>\n\n"
        f"Current value: <code>{current}</code>\n"
        "Tap a preset color below or enter your own Hex code (e.g. <code>#FF55AA</code>)."
    )

    rows: list[list[InlineKeyboardButton]] = []
    for i in range(0, len(COLOR_SWATCHES), 3):
        row = [
            InlineKeyboardButton(name, callback_data=f"adm:tset:{field}:{hex_val}")
            for name, hex_val in COLOR_SWATCHES[i : i + 3]
        ]
        rows.append(row)

    rows.append([InlineKeyboardButton("⌨️ Enter Custom Hex Code", callback_data=f"adm:in:hex:{field}")])
    rows.append([InlineKeyboardButton("⬅️ Back to Colors", callback_data="adm:thm_colors")])
    await safe_edit_or_send(update, context, text, InlineKeyboardMarkup(rows))


async def show_welcome_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db = context.bot_data["db"]
    s = db.get_all_settings()
    captions = s.get("welcome_captions") or []
    cap_preview = html.escape(captions[0]) if captions else "None"
    del_str = format_duration(int(s.get("auto_delete_seconds", 0)))

    text = (
        "<b>👋 Welcome Settings</b>\n\n"
        f"• <b>Welcome Messages:</b> {'✅ Enabled' if s.get('welcome_enabled') else '❌ Disabled'}\n"
        f"• <b>Welcome Banners (Image):</b> {'✅ Enabled' if s.get('banner_enabled') else '❌ Text Only'}\n"
        f"• <b>Member Profile Picture:</b> {'✅ Shown' if s.get('pfp_enabled') else '❌ Hidden'}\n"
        f"• <b>Anime Character:</b> {'✅ Shown' if s.get('character_enabled') else '❌ Hidden'}\n"
        f"• <b>Auto-Delete Timer:</b> {del_str}\n"
        f"• <b>Caption Templates ({len(captions)}):</b>\n<code>{cap_preview}</code>"
    )

    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    f"Welcomes: {'ON' if s.get('welcome_enabled') else 'OFF'}",
                    callback_data="adm:tog:welcome_enabled",
                ),
                InlineKeyboardButton(
                    f"Banners: {'ON' if s.get('banner_enabled') else 'OFF'}",
                    callback_data="adm:tog:banner_enabled",
                ),
            ],
            [
                InlineKeyboardButton(
                    f"Member PFP: {'ON' if s.get('pfp_enabled') else 'OFF'}",
                    callback_data="adm:tog:pfp_enabled",
                ),
                InlineKeyboardButton(
                    f"Anime Char: {'ON' if s.get('character_enabled') else 'OFF'}",
                    callback_data="adm:tog:character_enabled",
                ),
            ],
            [
                InlineKeyboardButton("📝 Customize Welcome Text", callback_data="adm:in:welcome_captions"),
                InlineKeyboardButton(f"⏱ Auto-Delete ({del_str})", callback_data="adm:del_menu"),
            ],
            [
                InlineKeyboardButton("🏘 Group-Specific Settings", callback_data="adm:grps"),
                InlineKeyboardButton("⬅️ Dashboard", callback_data="adm:dash"),
            ],
        ]
    )
    await safe_edit_or_send(update, context, text, kb)


async def show_groups_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db = context.bot_data["db"]
    chats = db.list_chats(active_only=False)
    if not chats:
        text = (
            "<b>🏘 Group & Channel Settings</b>\n\n"
            "No groups or channels tracked yet.\n"
            "Add the bot to a group or channel and make it an Admin—it will appear here automatically!"
        )
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="adm:wel")]])
        await safe_edit_or_send(update, context, text, kb)
        return

    text = "<b>🏘 Select a Group or Channel</b>\n\nConfigure per-chat welcome overrides:"
    rows = []
    for c in chats[:15]:
        badge = "✅" if c.get("is_active") else "⚪"
        ctype = "📢" if c.get("chat_type") == "channel" else "👥"
        rows.append(
            [
                InlineKeyboardButton(
                    f"{badge} {ctype} {c['title'][:28]}",
                    callback_data=f"adm:grp:{c['chat_id']}",
                )
            ]
        )
    rows.append([InlineKeyboardButton("⬅️ Back", callback_data="adm:wel")])
    await safe_edit_or_send(update, context, text, InlineKeyboardMarkup(rows))


async def show_single_group(
    update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int
) -> None:
    db = context.bot_data["db"]
    chat = db.get_chat(chat_id)
    if not chat:
        await show_groups_list(update, context)
        return

    eff = db.get_effective_chat_settings(chat_id)
    ov = chat.get("overrides", {})
    text = (
        f"<b>{html.escape(chat['title'])}</b> (<code>{chat_id}</code>)\n"
        f"Type: <b>{chat['chat_type']}</b> | Bot Admin: {'✅' if chat['is_admin'] else '❌'}\n"
        f"Can Delete: {'✅' if chat['can_delete'] else '❌'} | Welcomed: {chat['welcomed_count']}\n\n"
        f"• <b>Welcomes Here:</b> {'✅ Enabled' if eff.get('welcome_enabled') else '❌ Disabled'}\n"
        f"• <b>Custom Title:</b> {html.escape(str(ov.get('banner_title', '(Global Default)')))}\n"
        f"• <b>Custom Subtitle:</b> {html.escape(str(ov.get('banner_subtitle', '(Global Default)')))}\n"
        f"• <b>Auto-Delete:</b> {format_duration(int(eff.get('auto_delete_seconds', 0)))}"
    )

    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    f"Toggle Welcomes ({'ON' if eff.get('welcome_enabled') else 'OFF'})",
                    callback_data=f"adm:gtog:{chat_id}",
                )
            ],
            [
                InlineKeyboardButton("✏️ Override Title", callback_data=f"adm:in:gtitle:{chat_id}"),
                InlineKeyboardButton("📝 Override Caption", callback_data=f"adm:in:gcap:{chat_id}"),
            ],
            [
                InlineKeyboardButton("♻️ Reset to Global Defaults", callback_data=f"adm:grst:{chat_id}"),
                InlineKeyboardButton("⬅️ Back", callback_data="adm:grps"),
            ],
        ]
    )
    await safe_edit_or_send(update, context, text, kb)


async def show_preview(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db = context.bot_data["db"]
    s = db.get_all_settings()
    user = update.effective_user
    display_name = user.full_name if user else "Shinobu Fan"
    uid = user.id if user else 0
    uname = user.username if user else "sample_user"

    pfp_bytes = None
    if s.get("pfp_enabled", True) and user:
        try:
            photos = await context.bot.get_user_profile_photos(user.id, limit=1)
            if photos and photos.photos:
                tg_file = await context.bot.get_file(photos.photos[0][-1].file_id)
                bio = io.BytesIO()
                await tg_file.download_to_memory(bio)
                pfp_bytes = bio.getvalue()
        except TelegramError:
            pass

    char_asset = db.get_asset(s.get("active_character_id"))
    bg_asset = db.get_asset(s.get("active_background_id"))
    logo_asset = db.get_asset(s.get("active_logo_id"))

    banner_io = await asyncio.to_thread(
        generate_welcome_banner,
        s,
        display_name,
        "PRIME METHODS GROUP",
        pfp_bytes,
        char_asset["file_path"] if char_asset else None,
        bg_asset["file_path"] if bg_asset else None,
        logo_asset["file_path"] if logo_asset else None,
    )

    caption = format_welcome_caption(
        settings=s,
        user_id=uid,
        display_name=display_name,
        username=uname,
        group_title="PRIME METHODS GROUP",
        member_count=671,
        via_invite=False,
    )
    has_snap = s.get("admin_snapshot") is not None
    note = "\n\n<i>Preview generated. Apply or Cancel pending edits below.</i>" if has_snap else ""
    full_caption = f"{caption}{note}"[:1024]

    buttons = [
        [
            InlineKeyboardButton("🌈 Switch Theme", callback_data="adm:thm"),
            InlineKeyboardButton("🧝 Switch Character", callback_data="adm:chr_menu"),
        ]
    ]
    if has_snap:
        buttons.append(
            [
                InlineKeyboardButton("✅ Apply Changes", callback_data="adm:prv_apply"),
                InlineKeyboardButton("❌ Cancel / Revert", callback_data="adm:prv_revert"),
            ]
        )
    buttons.append([InlineKeyboardButton("⬅️ Back to Dashboard", callback_data="adm:dash")])

    query = update.callback_query
    if query and query.message:
        try:
            await query.message.delete()
        except TelegramError:
            pass
        await context.bot.send_photo(
            chat_id=query.message.chat_id,
            photo=banner_io,
            caption=full_caption,
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(buttons),
        )


async def show_bot_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db = context.bot_data["db"]
    s = db.get_all_settings()

    text = (
        "<b>⚙️ Bot Settings</b>\n\n"
        f"• <b>Channel Welcomes:</b> {'✅ Enabled' if s.get('channel_welcome_enabled') else '❌ Disabled'}\n"
        f"• <b>Delete Join Service Msg:</b> {'✅ Yes' if s.get('delete_service_message') else '❌ No'}\n"
        f"• <b>Welcome Other Bots:</b> {'✅ Yes' if s.get('welcome_bots') else '❌ No'}\n"
        f"• <b>Invite-Link Notice:</b> {'✅ Shown' if s.get('invite_notice_enabled') else '❌ Hidden'}\n"
        f"• <b>Sticker White Outline:</b> {'✅ On' if s.get('sticker_outline') else '❌ Off'}\n"
        f"• <b>Show Theme Badge:</b> {'✅ On' if s.get('show_theme_badge') else '❌ Off'}\n"
        f"• <b>Rotate Captions Randomly:</b> {'✅ On' if s.get('random_caption_rotation') else '❌ Off'}"
    )

    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("👥 Group Permissions", callback_data="adm:perm_grp"),
                InlineKeyboardButton("📢 Channel Permissions", callback_data="adm:perm_chn"),
            ],
            [
                InlineKeyboardButton("🛡 Manage Admin IDs", callback_data="adm:admins"),
                InlineKeyboardButton(
                    f"Sticker Outline: {'ON' if s.get('sticker_outline') else 'OFF'}",
                    callback_data="adm:tog_bot:sticker_outline",
                ),
            ],
            [
                InlineKeyboardButton(
                    f"Del Service Msg: {'ON' if s.get('delete_service_message') else 'OFF'}",
                    callback_data="adm:tog_bot:delete_service_message",
                ),
                InlineKeyboardButton(
                    f"Welcome Bots: {'ON' if s.get('welcome_bots') else 'OFF'}",
                    callback_data="adm:tog_bot:welcome_bots",
                ),
            ],
            [
                InlineKeyboardButton(
                    f"Theme Badge: {'ON' if s.get('show_theme_badge') else 'OFF'}",
                    callback_data="adm:tog_bot:show_theme_badge",
                ),
                InlineKeyboardButton(
                    f"Invite Notice: {'ON' if s.get('invite_notice_enabled') else 'OFF'}",
                    callback_data="adm:tog_bot:invite_notice_enabled",
                ),
            ],
            [
                InlineKeyboardButton(
                    f"Rotate Captions: {'ON' if s.get('random_caption_rotation') else 'OFF'}",
                    callback_data="adm:tog_bot:random_caption_rotation",
                ),
                InlineKeyboardButton("⬅️ Dashboard", callback_data="adm:dash"),
            ],
        ]
    )
    await safe_edit_or_send(update, context, text, kb)


async def show_backup_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (
        "<b>💾 Backup & Restore</b>\n\n"
        "Free cloud platforms wipe local disk files when restarting or redeploying.\n"
        "• Tap <b>Export Backup (.zip)</b> to save your SQLite settings, themes, and uploaded anime PNGs right here in Telegram.\n"
        "• Tap <b>Restore Backup (.zip)</b> after a redeploy and upload that file to restore everything instantly."
    )
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("📤 Export Backup (.zip)", callback_data="adm:bkp_export")],
            [InlineKeyboardButton("📥 Restore Backup (.zip)", callback_data="adm:in:restore_zip")],
            [InlineKeyboardButton("⬅️ Dashboard", callback_data="adm:dash")],
        ]
    )
    await safe_edit_or_send(update, context, text, kb)


# -------------------- SUB-MENUS & CALLBACK ROUTER --------------------
async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return

    user = update.effective_user
    if not is_authorized_admin(user.id if user else None, context):
        await query.answer("Access denied: Admins only.", show_alert=True)
        return

    await query.answer()
    data = query.data or ""
    db = context.bot_data["db"]

    if data == "adm:dash":
        await show_dashboard(update, context)
    elif data == "adm:ban":
        await show_banner_menu(update, context)
    elif data == "adm:thm":
        await show_theme_menu(update, context)
    elif data == "adm:thm_colors":
        await show_theme_colors_menu(update, context)
    elif data == "adm:wel":
        await show_welcome_settings(update, context)
    elif data == "adm:grps":
        await show_groups_list(update, context)
    elif data == "adm:prv":
        await show_preview(update, context)
    elif data == "adm:bot":
        await show_bot_settings(update, context)
    elif data == "adm:bkp":
        await show_backup_menu(update, context)

    # Preview Apply / Revert
    elif data == "adm:prv_apply":
        db.apply_snapshot()
        await show_dashboard(update, context)
    elif data == "adm:prv_revert":
        db.revert_snapshot()
        await show_dashboard(update, context)

    # Cancel input prompt
    elif data == "adm:cancel_in":
        context.user_data.pop("awaiting_input", None)
        await show_dashboard(update, context)

    # Toggle booleans
    elif data.startswith("adm:tog:"):
        key = data.split(":", 2)[2]
        db.toggle_setting(key)
        await show_welcome_settings(update, context)
    elif data.startswith("adm:tog_bot:"):
        key = data.split(":", 2)[2]
        db.toggle_setting(key)
        await show_bot_settings(update, context)

    # Predefined & custom themes
    elif data.startswith("adm:thm_pre:"):
        tname = data.split(":", 2)[2]
        db.set_active_predefined_theme(tname)
        await show_theme_menu(update, context)
    elif data.startswith("adm:thm_csel:"):
        tid = int(data.split(":", 2)[2])
        ct = db.get_custom_theme(tid)
        if ct:
            db.set_setting("active_theme_name", ct["name"])
            db.set_setting("active_theme_config", ct["config"])
        await show_theme_menu(update, context)
    elif data.startswith("adm:thm_cdel:"):
        tid = int(data.split(":", 2)[2])
        db.delete_custom_theme(tid)
        await show_theme_menu(update, context)
    elif data.startswith("adm:tcol:"):
        field = data.split(":", 2)[2]
        await show_color_picker(update, context, field)
    elif data.startswith("adm:tset:"):
        _, _, field, hex_val = data.split(":", 3)
        cfg = db.get_setting("active_theme_config") or {}
        cfg[field] = hex_val
        cfg["name"] = "Custom Theme"
        db.set_setting("active_theme_name", "Custom Theme")
        db.set_setting("active_theme_config", cfg)
        await show_theme_colors_menu(update, context)

    # Character Menu
    elif data == "adm:chr_menu":
        chars = db.list_assets("character")
        active_id = db.get_setting("active_character_id")
        rows = [[InlineKeyboardButton("📤 Upload New Anime PNG", callback_data="adm:in:char")]]
        for c in chars[:8]:
            mark = "✅ " if c["id"] == active_id else ""
            rows.append(
                [
                    InlineKeyboardButton(f"{mark}{c['name'][:26]}", callback_data=f"adm:chr_sel:{c['id']}"),
                    InlineKeyboardButton("🗑", callback_data=f"adm:chr_del:{c['id']}"),
                ]
            )
        rows.append([InlineKeyboardButton("🚫 Disable Character", callback_data="adm:chr_clear")])
        rows.append([InlineKeyboardButton("⬅️ Back", callback_data="adm:ban")])
        await safe_edit_or_send(
            update,
            context,
            "<b>🧝 Anime Character Manager</b>\n\nSend a transparent PNG as a <b>File/Document</b> for best results.",
            InlineKeyboardMarkup(rows),
        )
    elif data.startswith("adm:chr_sel:"):
        aid = int(data.split(":", 2)[2])
        db.set_setting("active_character_id", aid)
        db.set_setting("character_enabled", True)
        await show_banner_menu(update, context)
    elif data.startswith("adm:chr_del:"):
        aid = int(data.split(":", 2)[2])
        asset = db.delete_asset(aid)
        if db.get_setting("active_character_id") == aid:
            db.set_setting("active_character_id", None)
        if asset:
            import os
            if os.path.isfile(asset["file_path"]):
                os.remove(asset["file_path"])
        await show_banner_menu(update, context)
    elif data == "adm:chr_clear":
        db.set_setting("active_character_id", None)
        await show_banner_menu(update, context)

    # Background Menu
    elif data == "adm:bg_menu":
        bgs = db.list_assets("background")
        active_id = db.get_setting("active_background_id")
        rows = [[InlineKeyboardButton("📤 Upload Background Image", callback_data="adm:in:bg")]]
        for b in bgs[:8]:
            mark = "✅ " if b["id"] == active_id else ""
            rows.append(
                [
                    InlineKeyboardButton(f"{mark}{b['name'][:26]}", callback_data=f"adm:bg_sel:{b['id']}"),
                    InlineKeyboardButton("🗑", callback_data=f"adm:bg_del:{b['id']}"),
                ]
            )
        rows.append([InlineKeyboardButton("🎨 Use Theme Gradient", callback_data="adm:bg_clear")])
        rows.append([InlineKeyboardButton("⬅️ Back", callback_data="adm:ban")])
        await safe_edit_or_send(
            update, context, "<b>🖼 Background Manager</b>", InlineKeyboardMarkup(rows)
        )
    elif data.startswith("adm:bg_sel:"):
        db.set_setting("active_background_id", int(data.split(":", 2)[2]))
        await show_banner_menu(update, context)
    elif data.startswith("adm:bg_del:"):
        aid = int(data.split(":", 2)[2])
        asset = db.delete_asset(aid)
        if db.get_setting("active_background_id") == aid:
            db.set_setting("active_background_id", None)
        if asset:
            import os
            if os.path.isfile(asset["file_path"]):
                os.remove(asset["file_path"])
        await show_banner_menu(update, context)
    elif data == "adm:bg_clear":
        db.set_setting("active_background_id", None)
        await show_banner_menu(update, context)

    # Logo Menu
    elif data == "adm:logo_menu":
        enabled = db.get_setting("logo_enabled", False)
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("📤 Upload Banner Logo", callback_data="adm:in:logo")],
                [
                    InlineKeyboardButton(
                        f"Logo Display: {'ON' if enabled else 'OFF'}", callback_data="adm:logo_tog"
                    ),
                    InlineKeyboardButton("🗑 Clear Logo", callback_data="adm:logo_clear"),
                ],
                [InlineKeyboardButton("⬅️ Back", callback_data="adm:ban")],
            ]
        )
        await safe_edit_or_send(update, context, "<b>🏷 Banner Logo</b>", kb)
    elif data == "adm:logo_tog":
        db.toggle_setting("logo_enabled")
        await show_banner_menu(update, context)
    elif data == "adm:logo_clear":
        db.set_setting("active_logo_id", None)
        db.set_setting("logo_enabled", False)
        await show_banner_menu(update, context)

    # Group Display Menu
    elif data == "adm:grp_disp":
        s = db.get_all_settings()
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        f"Show 'to Group' Line: {'ON' if s.get('show_group_line') else 'OFF'}",
                        callback_data="adm:grp_disp_tog",
                    )
                ],
                [InlineKeyboardButton("✏️ Set Custom Group Text", callback_data="adm:in:group_override")],
                [InlineKeyboardButton("♻️ Use Actual Chat Name", callback_data="adm:grp_disp_reset")],
                [InlineKeyboardButton("⬅️ Back", callback_data="adm:ban")],
            ]
        )
        await safe_edit_or_send(update, context, "<b>👥 Group Name Display</b>", kb)
    elif data == "adm:grp_disp_tog":
        db.toggle_setting("show_group_line")
        await show_banner_menu(update, context)
    elif data == "adm:grp_disp_reset":
        db.set_setting("group_display_override", "")
        await show_banner_menu(update, context)

    # Layout / Border / Font / PFP / Position / Dimensions
    elif data == "adm:lay_menu":
        cur = db.get_setting("layout", "classic")
        opts = [("Classic (Screenshot)", "classic"), ("Centered", "centered"), ("Compact", "compact"), ("Minimal", "minimal")]
        rows = [[InlineKeyboardButton(f"{'✅ ' if val == cur else ''}{lbl}", callback_data=f"adm:lay:{val}")] for lbl, val in opts]
        rows.append([InlineKeyboardButton("⬅️ Back", callback_data="adm:ban")])
        await safe_edit_or_send(update, context, "<b>📐 Select Banner Layout</b>", InlineKeyboardMarkup(rows))
    elif data.startswith("adm:lay:"):
        db.set_setting("layout", data.split(":", 2)[2])
        await show_banner_menu(update, context)

    elif data == "adm:brd_menu":
        cur = db.get_setting("border_style", "accent_frame")
        opts = [
            ("Accent Frame (Screenshot)", "accent_frame"),
            ("Double Glow", "double_glow"),
            ("Minimal Thin", "minimal_thin"),
            ("Royal Corners", "royal_corners"),
            ("None", "none"),
        ]
        rows = [[InlineKeyboardButton(f"{'✅ ' if val == cur else ''}{lbl}", callback_data=f"adm:brd:{val}")] for lbl, val in opts]
        rows.append([InlineKeyboardButton("⬅️ Back", callback_data="adm:ban")])
        await safe_edit_or_send(update, context, "<b>🔲 Select Border Style</b>", InlineKeyboardMarkup(rows))
    elif data.startswith("adm:brd:"):
        db.set_setting("border_style", data.split(":", 2)[2])
        await show_banner_menu(update, context)

    elif data == "adm:fnt_menu":
        cur = db.get_setting("active_font", "serif")
        fonts = db.list_assets("font")
        rows = [
            [
                InlineKeyboardButton(f"{'✅ ' if cur == 'serif' else ''}Serif (Classic)", callback_data="adm:fnt:serif"),
                InlineKeyboardButton(f"{'✅ ' if cur == 'sans' else ''}Modern Sans", callback_data="adm:fnt:sans"),
            ],
            [InlineKeyboardButton(f"{'✅ ' if cur == 'mono' else ''}Tech Mono", callback_data="adm:fnt:mono")],
            [InlineKeyboardButton("📤 Upload Custom .ttf / .otf", callback_data="adm:in:font")],
        ]
        for f in fonts[:5]:
            mark = "✅ " if cur == f["file_path"] else ""
            rows.append([InlineKeyboardButton(f"{mark}{f['name']}", callback_data=f"adm:fnt_id:{f['id']}")])
        rows.append([InlineKeyboardButton("⬅️ Back", callback_data="adm:ban")])
        await safe_edit_or_send(update, context, "<b>🔤 Select Font</b>", InlineKeyboardMarkup(rows))
    elif data.startswith("adm:fnt:"):
        db.set_setting("active_font", data.split(":", 2)[2])
        await show_banner_menu(update, context)
    elif data.startswith("adm:fnt_id:"):
        fasset = db.get_asset(int(data.split(":", 2)[2]))
        if fasset:
            db.set_setting("active_font", fasset["file_path"])
        await show_banner_menu(update, context)

    elif data == "adm:pfps_menu":
        cur = db.get_setting("pfp_size", "medium")
        rows = [
            [
                InlineKeyboardButton(f"{'✅ ' if cur == s else ''}{s.title()}", callback_data=f"adm:pfps:{s}")
                for s in ("small", "medium", "large")
            ],
            [InlineKeyboardButton("⬅️ Back", callback_data="adm:ban")],
        ]
        await safe_edit_or_send(update, context, "<b>⭕ Profile Picture Size</b>", InlineKeyboardMarkup(rows))
    elif data.startswith("adm:pfps:"):
        db.set_setting("pfp_size", data.split(":", 2)[2])
        await show_banner_menu(update, context)

    elif data == "adm:cpos_menu":
        cur = db.get_setting("char_position", "right")
        opts = [("Right (Default)", "right"), ("Far Right", "far_right"), ("Bottom Right", "bottom_right"), ("Left Side", "left")]
        rows = [[InlineKeyboardButton(f"{'✅ ' if val == cur else ''}{lbl}", callback_data=f"adm:cpos:{val}")] for lbl, val in opts]
        rows.append([InlineKeyboardButton("⬅️ Back", callback_data="adm:ban")])
        await safe_edit_or_send(update, context, "<b>📍 Anime Character Position</b>", InlineKeyboardMarkup(rows))
    elif data.startswith("adm:cpos:"):
        db.set_setting("char_position", data.split(":", 2)[2])
        await show_banner_menu(update, context)

    elif data == "adm:dim_menu":
        cw, ch = db.get_setting("banner_width", 960), db.get_setting("banner_height", 480)
        dims = [(960, 480), (1000, 500), (1200, 600), (1280, 640)]
        rows = [
            [InlineKeyboardButton(f"{'✅ ' if (cw, ch) == (w, h) else ''}{w}×{h}", callback_data=f"adm:dim:{w}x{h}")]
            for w, h in dims
        ]
        rows.append([InlineKeyboardButton("⬅️ Back", callback_data="adm:ban")])
        await safe_edit_or_send(update, context, "<b>📏 Banner Dimensions</b>", InlineKeyboardMarkup(rows))
    elif data.startswith("adm:dim:"):
        w_str, h_str = data.split(":", 2)[2].split("x")
        db.set_setting("banner_width", int(w_str))
        db.set_setting("banner_height", int(h_str))
        await show_banner_menu(update, context)

    # Auto-delete timer
    elif data == "adm:del_menu":
        opts = [("Off", 0), ("30s", 30), ("1m", 60), ("5m", 300), ("10m", 600), ("30m", 1800)]
        rows = [
            [InlineKeyboardButton(lbl, callback_data=f"adm:del:{sec}") for lbl, sec in opts[:3]],
            [InlineKeyboardButton(lbl, callback_data=f"adm:del:{sec}") for lbl, sec in opts[3:]],
            [InlineKeyboardButton("⌨️ Custom Seconds", callback_data="adm:in:auto_delete")],
            [InlineKeyboardButton("⬅️ Back", callback_data="adm:wel")],
        ]
        await safe_edit_or_send(update, context, "<b>⏱ Auto-Delete Welcome Timer</b>", InlineKeyboardMarkup(rows))
    elif data.startswith("adm:del:"):
        db.set_setting("auto_delete_seconds", int(data.split(":", 2)[2]))
        await show_welcome_settings(update, context)

    # Per-group actions
    elif data.startswith("adm:grp:"):
        await show_single_group(update, context, int(data.split(":", 2)[2]))
    elif data.startswith("adm:gtog:"):
        cid = int(data.split(":", 2)[2])
        eff = db.get_effective_chat_settings(cid)
        db.update_chat_override(cid, "welcome_enabled", not bool(eff.get("welcome_enabled", True)))
        await show_single_group(update, context, cid)
    elif data.startswith("adm:grst:"):
        cid = int(data.split(":", 2)[2])
        db.reset_chat_overrides(cid)
        await show_single_group(update, context, cid)

    # Permissions & Admins
    elif data == "adm:perm_grp":
        chats = [c for c in db.list_chats() if c["chat_type"] != "channel"]
        lines = ["<b>👥 Group & Supergroup Permissions</b>\n"]
        lines.append("Required: Promote bot to <b>Administrator</b> to detect invite-link joins (`chat_member`).\n")
        for c in chats[:10]:
            lines.append(
                f"• {html.escape(c['title'])}: Admin={'✅' if c['is_admin'] else '❌'} | Del={'✅' if c['can_delete'] else '❌'}"
            )
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="adm:bot")]])
        await safe_edit_or_send(update, context, "\n".join(lines), kb)

    elif data == "adm:perm_chn":
        chans = [c for c in db.list_chats() if c["chat_type"] == "channel"]
        enabled = db.get_setting("channel_welcome_enabled", True)
        lines = [
            "<b>📢 Channel Permissions & Telegram Rules</b>\n",
            f"Channel Welcomes: <b>{'Enabled' if enabled else 'Disabled'}</b>\n",
            "• The bot MUST be a Channel <b>Administrator</b> with <b>Post Messages</b> enabled.",
            "• Telegram sends <code>chat_member</code> updates when subscribers join, depending on channel & user privacy limits.",
            "• Channel welcomes are posted as channel messages (not replies).\n",
        ]
        for c in chans[:10]:
            lines.append(
                f"• {html.escape(c['title'])}: Admin={'✅' if c['is_admin'] else '❌'} | Post={'✅' if c['can_post'] else '❌'}"
            )
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        f"Channel Welcomes: {'ON' if enabled else 'OFF'}",
                        callback_data="adm:tog_chn",
                    )
                ],
                [InlineKeyboardButton("⬅️ Back", callback_data="adm:bot")],
            ]
        )
        await safe_edit_or_send(update, context, "\n".join(lines), kb)
    elif data == "adm:tog_chn":
        db.toggle_setting("channel_welcome_enabled")
        await show_bot_settings(update, context)

    elif data == "adm:admins":
        config = context.bot_data["config"]
        db_admins = db.list_db_admins()
        lines = ["<b>🛡 Authorized Admins</b>\n", "<b>Super Admins (from env):</b>"]
        for sid in sorted(config.admin_ids):
            lines.append(f"• <code>{sid}</code>")
        lines.append("\n<b>Added Admins:</b>")
        rows = [[InlineKeyboardButton("➕ Add Admin ID", callback_data="adm:in:add_admin")]]
        for a in db_admins:
            lines.append(f"• <code>{a['user_id']}</code>")
            if is_super_admin(user.id if user else None, context):
                rows.append(
                    [InlineKeyboardButton(f"🗑 Remove {a['user_id']}", callback_data=f"adm:adm_rm:{a['user_id']}")]
                )
        if not db_admins:
            lines.append("<i>None added yet.</i>")
        rows.append([InlineKeyboardButton("⬅️ Back", callback_data="adm:bot")])
        await safe_edit_or_send(update, context, "\n".join(lines), InlineKeyboardMarkup(rows))
    elif data.startswith("adm:adm_rm:"):
        if is_super_admin(user.id if user else None, context):
            db.remove_admin(int(data.split(":", 2)[2]))
        await show_bot_settings(update, context)

    # Export Backup
    elif data == "adm:bkp_export":
        config = context.bot_data["config"]
        zip_io = await asyncio.to_thread(build_backup_zip, config, db)
        await context.bot.send_document(
            chat_id=query.message.chat_id,
            document=zip_io,
            filename="anime_welcome_backup.zip",
            caption="✅ Full backup (SQLite database + uploaded anime PNGs/backgrounds/logos).",
        )

    # Input prompts (handled in admin_inputs.py)
    elif data.startswith("adm:in:"):
        action = data.split(":", 2)[2]
        context.user_data["awaiting_input"] = action
        prompts = {
            "char": "📤 Send your <b>transparent PNG anime character</b> now.\n<i>Tip: Send it as a File/Document on Android so Telegram keeps the transparent background!</i>",
            "bg": "📤 Send your <b>background image</b> now (Photo or PNG/JPG File).",
            "logo": "📤 Send your <b>banner logo</b> (transparent PNG recommended).",
            "font": "📤 Send a <b>.ttf or .otf font file</b> as a Document.",
            "banner_title": "✏️ Type the new <b>Banner Title</b> (e.g. <code>WELCOME</code>):",
            "banner_subtitle": "💬 Type the new <b>Banner Subtitle</b> (e.g. <code>Shinobu is watching over this chat</code>):",
            "group_override": "👥 Type a <b>custom group display name</b> (or send <code>-</code> to use actual group names):",
            "welcome_captions": (
                "📝 Send your <b>welcome caption(s)</b>.\n"
                "Placeholders: <code>{name}</code>, <code>{mention}</code>, <code>{username}</code>, <code>{group}</code>, <code>{count}</code>\n"
                "<i>Tip: Put multiple lines to rotate captions randomly!</i>"
            ),
            "save_theme": "💾 Type a <b>name</b> for this custom theme (e.g. <code>Sakura Dusk</code>):",
            "auto_delete": "⏱ Enter auto-delete delay in <b>seconds</b> (e.g. <code>120</code>, or <code>0</code> to disable):",
            "add_admin": "🛡 Enter the <b>Telegram User ID</b> to grant admin access:",
            "restore_zip": "📥 Upload your <code>anime_welcome_backup.zip</code> file now to restore settings and assets:",
        }
        if action.startswith("hex:"):
            prompt_text = "⌨️ Type a 6-digit <b>Hex color code</b> (example: <code>#8B5CF6</code>):"
        elif action.startswith("gtitle:"):
            prompt_text = "✏️ Type a custom <b>Banner Title</b> for this specific group:"
        elif action.startswith("gcap:"):
            prompt_text = "📝 Type a custom <b>Welcome Caption</b> for this specific group:"
        else:
            prompt_text = prompts.get(action, "Send your input:")

        await safe_edit_or_send(
            update,
            context,
            prompt_text,
            InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="adm:cancel_in")]]),
        )