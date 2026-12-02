import logging
import sys
from telegram import BotCommand, Update
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from bot.config import load_config
from bot.database import Database
from bot.health_server import HealthServer
from bot.handlers import admin, admin_inputs, welcome


def setup_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        level=level,
        stream=sys.stdout,
    )
    # CRITICAL: Prevent httpx/httpcore from logging Telegram API URLs that contain BOT_TOKEN
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger = logging.getLogger("bot.errors")
    err_text = str(context.error)
    token = context.bot.token if context.bot else ""
    if token and token in err_text:
        err_text = err_text.replace(token, "[REDACTED_TOKEN]")
    logger.error("Unhandled exception during update: %s", err_text)


def main() -> None:
    config = load_config()
    setup_logging(config.log_level)
    logger = logging.getLogger("bot.main")

    db = Database(config.db_path)
    db.init_db()

    health_server = HealthServer(port=config.port) if config.enable_health_server else None

    async def post_init(application: Application) -> None:
        application.bot_data["config"] = config
        application.bot_data["db"] = db
        application.bot_data["join_cache"] = {}
        application.bot_data["start_time"] = __import__("time").time()

        if health_server is not None:
            await health_server.start()

        try:
            await application.bot.set_my_commands(
                [
                    BotCommand("start", "Open bot menu / Admin Panel"),
                    BotCommand("admin", "Open Anime Welcome Admin Panel"),
                    BotCommand("id", "Show your Telegram ID or current chat ID"),
                    BotCommand("help", "Show setup and permission guide"),
                ]
            )
        except Exception as exc:
            logger.warning("Could not set bot commands: %s", exc)

        logger.info("Anime Welcome Bot initialized and polling started.")

    async def post_shutdown(application: Application) -> None:
        if health_server is not None:
            await health_server.stop()
        db.close()
        logger.info("Anime Welcome Bot shut down cleanly.")

    application = (
        ApplicationBuilder()
        .token(config.bot_token)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    # Admin & utility commands
    application.add_handler(CommandHandler("start", admin.cmd_start))
    application.add_handler(CommandHandler("admin", admin.cmd_admin))
    application.add_handler(CommandHandler("help", admin.cmd_help))
    application.add_handler(CommandHandler("id", admin.cmd_id))

    # Inline button callbacks for the Admin Panel
    application.add_handler(CallbackQueryHandler(admin.handle_callback))

    # Admin private-chat text and media inputs (uploading characters, themes, titles, etc.)
    application.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE
            & ~filters.COMMAND
            & (filters.TEXT | filters.PHOTO | filters.Document.ALL),
            admin_inputs.handle_admin_input,
        )
    )

    # Group/Supergroup standard new member join service messages
    application.add_handler(
        MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome.handle_new_chat_members)
    )

    # Invite-link joins, join-request approvals, and Channel subscriber updates
    application.add_handler(
        ChatMemberHandler(welcome.handle_chat_member_update, ChatMemberHandler.CHAT_MEMBER)
    )

    # Track when the bot itself is added, promoted, demoted, or removed
    application.add_handler(
        ChatMemberHandler(welcome.handle_my_chat_member_update, ChatMemberHandler.MY_CHAT_MEMBER)
    )

    application.add_error_handler(error_handler)

    application.run_polling(
        allowed_updates=[
            Update.MESSAGE,
            Update.CALLBACK_QUERY,
            Update.CHAT_MEMBER,
            Update.MY_CHAT_MEMBER,
        ],
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()