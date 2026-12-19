# Homies Management Bot - night mode part.
# Loaded automatically by main.py - do not run this file directly.
# ==================================================
# NIGHT MODE  (chat closes at night, opens again in the morning)
# ==================================================

NIGHT_START_HOUR = _env_int("NIGHT_START_HOUR", 1) % 24     # chat closes at this hour (01:00)
NIGHT_END_HOUR = _env_int("NIGHT_END_HOUR", 6) % 24         # chat opens at this hour (06:00)
def _night_offset_minutes():
    """Lenient parser: accepts 330, +330, 5:30, +05:30; anything else -> default (never crashes)."""
    raw = os.environ.get("NIGHT_UTC_OFFSET_MINUTES", "").strip().replace(" ", "")
    if not raw:
        return FORM_UTC_OFFSET_MINUTES
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        sign = -1 if raw.startswith("-") else 1
        hh, _, mm = raw.lstrip("+-").partition(":")
        return sign * (int(hh) * 60 + int(mm or 0))
    except ValueError:
        log.warning("NIGHT_UTC_OFFSET_MINUTES=%r is not valid; using %d.", raw, FORM_UTC_OFFSET_MINUTES)
        return FORM_UTC_OFFSET_MINUTES


NIGHT_UTC_OFFSET_MINUTES = _night_offset_minutes()  # 330 = IST
NIGHT_CHECK_SECONDS = 30

_NIGHT_SEND_FIELDS = (
    "can_send_messages", "can_send_audios", "can_send_documents", "can_send_photos", "can_send_videos",
    "can_send_video_notes", "can_send_voice_notes", "can_send_polls", "can_send_other_messages",
    "can_add_web_page_previews",
)
_NIGHT_DEFAULT_OPEN = dict(
    {name: True for name in _NIGHT_SEND_FIELDS},
    can_change_info=False, can_invite_users=True, can_pin_messages=False,
)
_NIGHT_ALREADY_CLOSED = "__already_closed__"
_NIGHT_RETRY_AT = {}
_NIGHT_WARNED = set()


def night_local_now():
    return datetime.now(timezone.utc) + timedelta(minutes=NIGHT_UTC_OFFSET_MINUTES)


def night_window_active(now=None):
    """True while the chat should be closed (start hour included, end hour excluded)."""
    if NIGHT_START_HOUR == NIGHT_END_HOUR:
        return False
    now = now or night_local_now()
    minutes = now.hour * 60 + now.minute
    start, end = NIGHT_START_HOUR * 60, NIGHT_END_HOUR * 60
    if start < end:
        return start <= minutes < end
    return minutes >= start or minutes < end


def night_clock(hour):
    return datetime(2000, 1, 1, hour).strftime("%I:%M %p")


def night_zone_label():
    off = NIGHT_UTC_OFFSET_MINUTES
    if off == 330:
        return "IST"
    return "UTC%s%02d:%02d" % ("+" if off >= 0 else "-", abs(off) // 60, abs(off) % 60)


def night_state(chat_id):
    """(locked, saved_text) of a group."""
    with db() as con:
        row = con.execute("SELECT locked, saved FROM night_state WHERE chat_id=?", (chat_id,)).fetchone()
    return (bool(row["locked"]), row["saved"]) if row else (False, "")


def night_set_state(chat_id, locked, saved=""):
    with db() as con:
        con.execute(
            "INSERT OR REPLACE INTO night_state(chat_id, locked, saved) VALUES (?, ?, ?)",
            (chat_id, 1 if locked else 0, saved),
        )


def _perms_dict(perms):
    """ChatPermissions -> {flag: bool} for every flag Telegram reports."""
    try:
        data = perms.to_dict()
    except Exception:
        data = {}
    if not data:
        data = {name: getattr(perms, name, None) for name in _NIGHT_SEND_FIELDS}
    return _perm_flags_supported({key: value for key, value in data.items() if isinstance(value, bool)})


def _night_is_closed(flags):
    return not any(flags.get(name) for name in _NIGHT_SEND_FIELDS)


def _perm_flags_supported(flags):
    """Keep only the flags this python-telegram-bot version accepts (old ones like can_send_media_messages were removed)."""
    try:
        import inspect
        allowed = set(inspect.signature(ChatPermissions.__init__).parameters)
        allowed = {name for name in allowed if name.startswith("can_")}
    except (TypeError, ValueError):
        allowed = set()
    if not allowed:
        return dict(flags)
    return {key: value for key, value in flags.items() if key in allowed}


async def _night_apply(bot, chat_id, flags):
    perms = ChatPermissions(**_perm_flags_supported(flags))
    try:
        await bot.set_chat_permissions(chat_id, perms, use_independent_chat_permissions=True)
    except TypeError:
        await bot.set_chat_permissions(chat_id, perms)


async def _night_notice(bot, chat_id, text):
    try:
        await bot.send_message(chat_id, fx_format(text, "HTML"), parse_mode="HTML")
    except TelegramError as exc:
        log.warning("Night mode notice failed: %s", exc)


async def _night_problem(bot, chat_id, exc):
    """Handle a Telegram error while changing the permissions of a group."""
    text = str(exc).lower()
    if any(word in text for word in ("chat not found", "was kicked", "not a member", "bot is not", "deactivated")):
        log.warning("Night mode: switching off for %s (%s)", chat_id, exc)
        set_setting(chat_id, "night", "0")
        night_set_state(chat_id, False)
        return
    log.warning("Night mode could not change %s: %s", chat_id, exc)
    _NIGHT_RETRY_AT[chat_id] = time.monotonic() + 600
    if chat_id not in _NIGHT_WARNED:
        _NIGHT_WARNED.add(chat_id)
        await _night_notice(
            bot, chat_id,
            "❌ Night Mode problem\nI could not change the chat permissions.\nMake me an admin with the 'Ban users' right.",
        )


async def night_lock(bot, chat_id):
    try:
        chat = await bot.get_chat(chat_id)
        current = getattr(chat, "permissions", None)
        saved = _perms_dict(current) if current is not None else dict(_NIGHT_DEFAULT_OPEN)
        if _night_is_closed(saved):
            # An admin already closed the chat: leave it alone, and do not open it in the morning.
            night_set_state(chat_id, True, _NIGHT_ALREADY_CLOSED)
            return True
        closed = dict(saved)
        for name in _NIGHT_SEND_FIELDS:
            closed[name] = False
        await _night_apply(bot, chat_id, closed)
    except TelegramError as exc:
        await _night_problem(bot, chat_id, exc)
        return False
    night_set_state(chat_id, True, json.dumps(saved))
    await log_event(BotContext(bot), chat_id, "🔒", "Chat closed", "bot", None, "closed the chat (night mode)")
    await _night_notice(
        bot, chat_id,
        "🔒 Night Mode\nThe chat is closed for the night.\nIt opens again at %s (%s).\nAdmins can still write. Good night!"
        % (night_clock(NIGHT_END_HOUR), night_zone_label()),
    )
    return True


async def night_unlock(bot, chat_id, announce):
    _, saved_text = night_state(chat_id)
    if saved_text == _NIGHT_ALREADY_CLOSED:
        night_set_state(chat_id, False)
        return True
    try:
        saved = json.loads(saved_text) if saved_text else {}
    except ValueError:
        saved = {}
    if not isinstance(saved, dict) or _night_is_closed(saved):
        saved = dict(_NIGHT_DEFAULT_OPEN)
    try:
        chat = await bot.get_chat(chat_id)
        current = getattr(chat, "permissions", None)
        # Only open the chat if it is still the way night mode left it (an admin may have changed it).
        still_closed = current is None or _night_is_closed(_perms_dict(current))
        if still_closed:
            await _night_apply(bot, chat_id, saved)
    except TelegramError as exc:
        await _night_problem(bot, chat_id, exc)
        return False
    night_set_state(chat_id, False)
    if announce and still_closed:
        await log_event(BotContext(bot), chat_id, "🔓", "Chat opened", "bot", None, "opened the chat (night mode)")
        await _night_notice(bot, chat_id, "🔓 Good Morning\nThe chat is open again.\nHave a wonderful day!")
    return True


async def night_sync_chat(bot, chat_id, enabled, active):
    """Bring one group in line with the clock. Only acts when something has to change."""
    locked, _ = night_state(chat_id)
    if enabled and active and not locked:
        return await night_lock(bot, chat_id)
    if locked and not (enabled and active):
        return await night_unlock(bot, chat_id, announce=enabled)
    return True


async def night_tick(bot):
    active = night_window_active()
    if not active:
        _NIGHT_WARNED.clear()
    with db() as con:
        enabled = {r["chat_id"] for r in con.execute("SELECT chat_id FROM settings WHERE key='night' AND value='1'")}
        locked = {r["chat_id"] for r in con.execute("SELECT chat_id FROM night_state WHERE locked=1")}
    now = time.monotonic()
    for chat_id in sorted(enabled | locked):
        wanted = chat_id in enabled and active
        if wanted == (chat_id in locked):
            continue
        if _NIGHT_RETRY_AT.get(chat_id, 0) > now:
            continue
        await night_sync_chat(bot, chat_id, chat_id in enabled, active)
        await asyncio.sleep(0.2)


async def night_loop(bot):
    await asyncio.sleep(10)
    while True:
        try:
            await night_tick(bot)
        except Exception:
            log.exception("Night mode check failed")
        await asyncio.sleep(NIGHT_CHECK_SECONDS)


async def _post_init(app):
    app.bot_data["night_task"] = asyncio.get_running_loop().create_task(night_loop(app.bot))


async def _post_shutdown(app):
    task = app.bot_data.get("night_task")
    if task:
        task.cancel()
        try:
            await task
        except BaseException:
            pass


async def nightmode_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat:
        return
    if chat.type == "private":
        await fx_reply(msg, "❌ This command only works in groups.")
        return
    if not await require_admin(update, context):
        return
    arg = context.args[0].lower() if context.args else ""
    times = "%s to %s (%s)" % (night_clock(NIGHT_START_HOUR), night_clock(NIGHT_END_HOUR), night_zone_label())
    if arg == "on":
        if not await bot_can_restrict(chat, context):
            await fx_reply(
                msg,
                "❌ Night mode needs me to be an admin with the 'Ban users' right.\nMake me admin, then send /nightmode on again.",
            )
            return
        set_setting(chat.id, "night", "1")
        await fx_reply(
            msg,
            "✅ Night mode ON\nThe chat closes and opens every day: %s.\nAdmins can still write while it is closed." % times,
        )
        await night_sync_chat(context.bot, chat.id, True, night_window_active())
        await log_event(context, chat.id, "🔵", "Night mode", update.effective_user, None, "turned night mode ON", "Time : " + times)
    elif arg == "off":
        set_setting(chat.id, "night", "0")
        await night_sync_chat(context.bot, chat.id, False, night_window_active())
        await fx_reply(msg, "✅ Night mode OFF")
        await log_event(context, chat.id, "🔵", "Night mode", update.effective_user, None, "turned night mode OFF")
    else:
        state = "ON" if get_setting(chat.id, "night", "0") == "1" else "OFF"
        await fx_reply(msg, "Usage: /nightmode on or /nightmode off\nCurrent : %s\nTime : %s" % (state, times))


async def track_bot_membership(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Keeps the broadcast list of groups and channels up to date."""
    change = update.my_chat_member
    if not change or change.chat.type == "private":
        return
    status = change.new_chat_member.status
    if status in ("member", "administrator", "creator"):
        remember_chat(change.chat)
    elif status in ("left", "kicked"):
        forget_chat(change.chat.id)


# ==================================================
# /repeat  (admins only)
# ==================================================

REPEAT_TIMES = 5


async def repeat_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if not msg or not chat:
        return
    # Only the IDs listed in OWNER_ID / MANAGER_IDS may use this command.
    if not user or not jr_is_bot_manager(user.id):
        await fx_reply(msg, "❌ Only the bot owner can use this command.")
        return

    text = text_or_reply(msg)
    if not text:
        await fx_reply(msg, "Usage: /repeat your word or sentence  (or reply to a message with /repeat)")
        return

    output = " ".join([text] * REPEAT_TIMES)
    if len(output) > 4096:
        await fx_reply(msg, f"❌ That text is too long to repeat {REPEAT_TIMES} times.")
        return

    thread_id = msg.message_thread_id if getattr(msg, "is_topic_message", False) else None
    try:
        await context.bot.send_message(chat.id, output, message_thread_id=thread_id)
    except TelegramError as exc:
        await fx_reply(msg, f"❌ Could not send: {exc}")


# ==================================================
# MAIN
# ==================================================

def main():
    if not BOT_TOKEN:
        raise SystemExit(
            "BOT_TOKEN is not set. Set the BOT_TOKEN environment variable "
            "or put BOT_TOKEN=<token> in a bot.env file next to this script."
        )
    init_db()
    jr_init_db()
    builder = Application.builder().token(BOT_TOKEN).concurrent_updates(64)
    # Faster Telegram connection; each option is skipped if this library version lacks it.
    for option, value in (("connection_pool_size", 16), ("pool_timeout", 10.0), ("connect_timeout", 10.0)):
        method = getattr(builder, option, None)
        if method:
            try:
                builder = method(value)
            except Exception:
                pass
    # Starts the night-mode clock when the bot starts (skipped if this library version lacks the hooks).
    for option, callback in (("post_init", _post_init), ("post_shutdown", _post_shutdown)):
        method = getattr(builder, option, None)
        if method:
            try:
                builder = method(callback)
            except Exception:
                log.warning("Could not register %s; night mode will not run.", option)
    app = builder.build()

    commands = {
        "start": start, "help": help_command, "id": id_command, "myid": jr_myid,
        "rules": rules, "setrules": setrules, "setgoodbye": setgoodbye,
        "ban": ban, "sban": sban, "unban": unban, "kick": kick, "mute": mute,
        "tmute": timed_mute, "tban": timed_ban, "unmute": unmute, "warn": warn,
        "warns": warns, "resetwarns": resetwarns, "purge": purge, "pin": pin,
        "pinloud": pinloud, "promote": promote, "admin": admin_command, "demote": demote,
        "adminlist": adminlist, "lock": lock_command, "unlock": unlock_command,
        "antilink": antilink, "flood": flood, "blacklist": blacklist_add,
        "unblacklist": blacklist_remove, "blacklistlist": blacklist_list,
        "filter": add_filter, "stop": remove_filter, "filters": filters_list,
        "stopall": stopall_filters, "captcha": captcha_command,
        "save": save_note, "get": get_note, "notes": notes_list, "report": report,
        "setlog": setlog, "logs": logs, "settings": settings,
        "panel": jr_panel, "stats": jr_stats, "design": jr_design_command,
        "setdm": jr_setdm, "testdm": jr_testdm, "requestlogs": jr_logs_command,
        "broadcast": jr_broadcast, "joinban": jr_ban_command, "joinunban": jr_unban_command,
        "mclean": mclean_command, "aclean": aclean_command, "dedit": dedit_command,
        "form": form_command, "abuse": abuse_command, "biolink": biolink_command, "biocheck": biocheck_command,
        "welcome": welcome_command, "nightmode": nightmode_command,
        "approve": approve_command, "free": unapprove_command, "unapprove": unapprove_command,
        "approved": approved_command, "approval": approval_command,
        "unapproveall": unapproveall_command, "unpin": unpin_command, "del": del_command,
        "repeat": repeat_command, "setpack": setpack_command, "setemoji": setemoji_command,
        "chat": chat_command,
        "oinfo": oinfo_command,
        "ochat": ochat_command,
        "setstart": setstart_command,
    }
    for name, callback in commands.items():
        app.add_handler(CommandHandler(name, with_command_sticker(name, callback)))
    _KNOWN_COMMANDS.update(name.lower() for name in commands)
    app.add_handler(TypeHandler(Update, remember_update), group=-4)
    app.add_handler(
        MessageHandler(
            filters.UpdateType.MESSAGE & filters.ChatType.GROUPS & ~filters.StatusUpdate.ALL, bio_guard
        ),
        group=-3,
    )
    # group -2 runs first (chat registry + /mclean, /aclean); group -1 runs alongside the normal handlers.
    app.add_handler(
        MessageHandler(filters.UpdateType.MESSAGE & filters.ChatType.GROUPS, pre_handler),
        group=-2,
    )
    app.add_handler(MessageHandler(filters.COMMAND, auto_delete_command), group=-1)
    # Separate groups so these never replace the normal moderation handler.
    app.add_handler(
        MessageHandler(
            filters.UpdateType.MESSAGE & filters.ChatType.GROUPS & (filters.TEXT | filters.CAPTION),
            admin_report_handler,
        ),
        group=3,
    )
    app.add_handler(
        MessageHandler(filters.UpdateType.EDITED_MESSAGE & filters.ChatType.GROUPS, dedit_handler),
        group=4,
    )
    app.add_handler(ChatMemberHandler(track_bot_membership, ChatMemberHandler.MY_CHAT_MEMBER), group=2)
    app.add_handler(
        MessageHandler(
            filters.UpdateType.MESSAGE & filters.ChatType.PRIVATE & ~filters.COMMAND & ~filters.StatusUpdate.ALL,
            chat_message_handler,
        ),
        group=6,
    )

    app.add_handler(CallbackQueryHandler(captcha_callback, pattern=r"^captcha:"))
    app.add_handler(CallbackQueryHandler(admin_permission_callback, pattern=r"^adminperm:"))
    app.add_handler(CallbackQueryHandler(filters_page_callback, pattern=r"^flt:"))
    app.add_handler(CallbackQueryHandler(chat_callback, pattern=r"^chat(?:pick|page|pin|cancel):"))
    app.add_handler(CallbackQueryHandler(help_menu_callback, pattern=r"^hm:"))
    app.add_handler(CallbackQueryHandler(ochat_callback, pattern=r"^oc:"))
    app.add_handler(CallbackQueryHandler(oinfo_callback, pattern=r"^oinfo(?:pick|page|link|back):"))
    app.add_handler(CallbackQueryHandler(jr_callback_router))
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, new_members))
    app.add_handler(ChatMemberHandler(left_member, ChatMemberHandler.CHAT_MEMBER))
    app.add_handler(ChatMemberHandler(track_native_ban, ChatMemberHandler.CHAT_MEMBER), group=1)
    app.add_handler(ChatMemberHandler(welcome_on_join, ChatMemberHandler.CHAT_MEMBER), group=5)
    app.add_handler(ChatMemberHandler(log_member_changes, ChatMemberHandler.CHAT_MEMBER), group=7)
    app.add_handler(ChatJoinRequestHandler(jr_on_join_request))
    app.add_handler(MessageHandler(filters.StatusUpdate.VIDEO_CHAT_PARTICIPANTS_INVITED, jr_service_message_handler))
    for attr, handler in (("VIDEO_CHAT_STARTED", vc_started_handler), ("VIDEO_CHAT_ENDED", vc_ended_handler)):
        status_filter = getattr(filters.StatusUpdate, attr, None)
        if status_filter is None:
            log.warning("python-telegram-bot is too old for %s; that notice is disabled.", attr)
            continue
        app.add_handler(MessageHandler(status_filter, handler))
    app.add_handler(MessageHandler(
        (filters.TEXT | filters.CAPTION | filters.Sticker.ALL | filters.PHOTO | filters.VIDEO |
         filters.Document.ALL | filters.AUDIO | filters.VOICE | filters.ANIMATION | filters.VIDEO_NOTE) & ~filters.COMMAND,
        moderate_message,
    ))
    app.add_error_handler(error_handler)
    app.add_error_handler(jr_error_handler)
    log.info("%s starting...", BOT_NAME)
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=False)
