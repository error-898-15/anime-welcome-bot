import asyncio
import io
import logging
import time
from typing import Iterable

from telegram import Chat, ChatMember, ChatMemberUpdated, Update, User
from telegram.constants import ChatMemberStatus, ChatType, ParseMode
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from bot.banner_generator import generate_welcome_banner
from bot.utils import format_welcome_caption

logger = logging.getLogger("bot.welcome")

ACTIVE_STATUSES = {
    ChatMemberStatus.MEMBER,
    ChatMemberStatus.ADMINISTRATOR,
    ChatMemberStatus.OWNER,
}


def _is_member_status(member: ChatMember) -> bool:
    if member.status in ACTIVE_STATUSES:
        return True
    if member.status == ChatMemberStatus.RESTRICTED:
        return bool(getattr(member, "is_member", False))
    return False


def _should_skip_duplicate(
    context: ContextTypes.DEFAULT_TYPE, chat_id: int, user_id: int
) -> bool:
    cache: dict[tuple[int, int], float] = context.bot_data.setdefault("join_cache", {})
    now = time.monotonic()
    # Clean stale entries
    expired = [k for k, ts in cache.items() if now - ts > 25.0]
    for k in expired:
        cache.pop(k, None)

    key = (chat_id, user_id)
    if key in cache:
        return True
    cache[key] = now
    return False


async def _fetch_pfp_bytes(
    context: ContextTypes.DEFAULT_TYPE, user_id: int
) -> bytes | None:
    try:
        photos = await context.bot.get_user_profile_photos(user_id=user_id, limit=1)
        if not photos or photos.total_count == 0 or not photos.photos:
            return None
        largest = photos.photos[0][-1]
        tg_file = await context.bot.get_file(largest.file_id)
        bio = io.BytesIO()
        await tg_file.download_to_memory(bio)
        return bio.getvalue()
    except TelegramError as exc:
        logger.debug("Could not fetch profile photo for %s: %s", user_id, exc)
        return None


async def _delete_message_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    data = context.job.data or {}
    chat_id = data.get("chat_id")
    message_id = data.get("message_id")
    if chat_id and message_id:
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=message_id)
        except TelegramError as exc:
            logger.debug("Auto-delete skipped for %s/%s: %s", chat_id, message_id, exc)


async def _fallback_delete_later(
    bot: object, chat_id: int, message_id: int, delay: int
) -> None:
    await asyncio.sleep(delay)
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except TelegramError:
        pass


async def _send_welcome(
    context: ContextTypes.DEFAULT_TYPE,
    chat: Chat,
    user: User,
    via_invite: bool = False,
) -> None:
    db = context.bot_data["db"]
    db.upsert_chat(
        chat_id=chat.id,
        title=chat.title or str(chat.id),
        chat_type=chat.type,
        is_active=True,
    )

    settings = db.get_effective_chat_settings(chat.id)
    if not settings.get("welcome_enabled", True):
        return

    if chat.type == ChatType.CHANNEL and not settings.get("channel_welcome_enabled", True):
        return

    if user.is_bot and not settings.get("welcome_bots", False):
        return

    if user.id == context.bot.id:
        return

    if _should_skip_duplicate(context, chat.id, user.id):
        return

    display_name = user.full_name or user.first_name or "New Member"
    group_title = chat.title or "this chat"

    member_count: int | str = "?"
    try:
        member_count = await context.bot.get_chat_member_count(chat.id)
    except TelegramError:
        pass

    caption = format_welcome_caption(
        settings=settings,
        user_id=user.id,
        display_name=display_name,
        username=user.username,
        group_title=group_title,
        member_count=member_count,
        via_invite=via_invite,
    )

    sent_msg = None
    if settings.get("banner_enabled", True):
        pfp_bytes = (
            await _fetch_pfp_bytes(context, user.id)
            if settings.get("pfp_enabled", True)
            else None
        )
        char_asset = db.get_asset(settings.get("active_character_id"))
        bg_asset = db.get_asset(settings.get("active_background_id"))
        logo_asset = db.get_asset(settings.get("active_logo_id"))

        banner_io = await asyncio.to_thread(
            generate_welcome_banner,
            settings,
            display_name,
            group_title,
            pfp_bytes,
            char_asset["file_path"] if char_asset else None,
            bg_asset["file_path"] if bg_asset else None,
            logo_asset["file_path"] if logo_asset else None,
        )

        try:
            sent_msg = await context.bot.send_photo(
                chat_id=chat.id,
                photo=banner_io,
                caption=caption,
                parse_mode=ParseMode.HTML,
            )
        except TelegramError as exc:
            logger.warning("Failed to send welcome banner in %s: %s", chat.id, exc)
            return
    else:
        try:
            sent_msg = await context.bot.send_message(
                chat_id=chat.id,
                text=caption,
                parse_mode=ParseMode.HTML,
            )
        except TelegramError as exc:
            logger.warning("Failed to send welcome text in %s: %s", chat.id, exc)
            return

    db.record_welcome(chat.id)

    delete_after = int(settings.get("auto_delete_seconds", 0) or 0)
    if sent_msg and delete_after > 0:
        if context.job_queue is not None:
            context.job_queue.run_once(
                _delete_message_job,
                when=delete_after,
                data={"chat_id": chat.id, "message_id": sent_msg.message_id},
            )
        else:
            asyncio.create_task(
                _fallback_delete_later(context.bot, chat.id, sent_msg.message_id, delete_after)
            )


async def handle_new_chat_members(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    message = update.effective_message
    chat = update.effective_chat
    if not message or not chat or not message.new_chat_members:
        return

    db = context.bot_data["db"]
    settings = db.get_effective_chat_settings(chat.id)

    if settings.get("delete_service_message", False):
        try:
            await message.delete()
        except TelegramError:
            pass

    users: Iterable[User] = message.new_chat_members
    for member in users:
        await _send_welcome(context, chat, member, via_invite=False)


async def handle_chat_member_update(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    cm_update: ChatMemberUpdated | None = update.chat_member
    if not cm_update:
        return

    was_member = _is_member_status(cm_update.old_chat_member)
    is_member = _is_member_status(cm_update.new_chat_member)

    if not was_member and is_member:
        via_invite = cm_update.invite_link is not None
        await _send_welcome(
            context,
            cm_update.chat,
            cm_update.new_chat_member.user,
            via_invite=via_invite,
        )


async def handle_my_chat_member_update(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    my_update: ChatMemberUpdated | None = update.my_chat_member
    if not my_update:
        return

    chat = my_update.chat
    new_member = my_update.new_chat_member
    db = context.bot_data["db"]

    is_active = _is_member_status(new_member)
    is_admin = new_member.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER)
    can_delete = bool(getattr(new_member, "can_delete_messages", False))
    can_post = True
    if chat.type == ChatType.CHANNEL:
        can_post = bool(getattr(new_member, "can_post_messages", False)) or (
            new_member.status == ChatMemberStatus.OWNER
        )

    db.upsert_chat(
        chat_id=chat.id,
        title=chat.title or str(chat.id),
        chat_type=chat.type,
        is_admin=is_admin,
        can_delete=can_delete,
        can_post=can_post,
        is_active=is_active,
    )
    logger.info(
        "Updated bot membership for chat %s (%s): active=%s admin=%s",
        chat.id,
        chat.type,
        is_active,
        is_admin,
    )