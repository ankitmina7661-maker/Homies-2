# Homies Management Bot - extra tools part.
# Loaded automatically by main.py - do not run this file directly.
# =========================================================
# OPTIONAL: VOICE CHAT INVITATION NOTICE
# =========================================================

_bg_tasks = set()
GROUP_ANONYMOUS_BOT_ID = 1087968824


def schedule_delete(context, chat_id, message_id, delay):
    """Delete a message after `delay` seconds; each message has its own timer."""
    if delay is None or delay <= 0:
        return
    task = asyncio.create_task(jr_delete_later(context, chat_id, message_id, delay))
    _bg_tasks.add(task)  # keep a strong reference so the task is not garbage collected
    task.add_done_callback(_bg_tasks.discard)


def vc_mark_event(chat_id, message_id, kind):
    """True if this service message is new; False if it was already handled (survives restarts)."""
    try:
        with db() as con:
            cur = con.execute(
                "INSERT OR IGNORE INTO vc_seen(chat_id, message_id, kind, seen_at) VALUES (?, ?, ?, ?)",
                (chat_id, message_id, kind, int(time.time())),
            )
            return cur.rowcount == 1
    except sqlite3.Error:
        log.exception("Video chat dedupe table unavailable")
        return True


def vc_person_label(user):
    name = (user.full_name or "").strip() or ("User %s" % user.id)
    if user.username:
        name += " (@%s)" % user.username
    return name


def vc_card(dot, title, rows):
    lines = "\n".join("◎ %s : %s" % (sc(label), value) for label, value in rows)
    return "%s ✦ <b>%s</b> ✦\n<blockquote>%s</blockquote>" % (dot, sc(title), lines)


def vc_person_rows(message, who_label):
    """Name and username of whoever caused this service message (no pings: username is in <code>)."""
    user = message.from_user
    if user and user.id == GROUP_ANONYMOUS_BOT_ID:
        return [(who_label, "Anonymous admin")]
    if user:
        name = _html.escape((user.full_name or "").strip() or ("User %s" % user.id))
        username = "<code>@%s</code>" % _html.escape(user.username) if user.username else "No username"
        return [(who_label, name), ("Username", username)]
    if message.sender_chat and message.sender_chat.title:
        return [(who_label, _html.escape(message.sender_chat.title))]
    return [(who_label, "Someone")]


def vc_inviter_label(message):
    user = message.from_user
    if user and user.id == GROUP_ANONYMOUS_BOT_ID:
        return "An anonymous admin"
    if user:
        return vc_person_label(user)
    if message.sender_chat and message.sender_chat.title:
        return message.sender_chat.title
    return "Someone"


def join_names(names):
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def format_duration(total_seconds):
    """1 hour 25 minutes / 45 seconds / 2 days 3 hours ..."""
    total = int(total_seconds)
    if total < 0:
        return None
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, seconds = divmod(rem, 60)
    parts = []
    for value, unit in ((days, "day"), (hours, "hour"), (minutes, "minute"), (seconds, "second")):
        if value:
            parts.append("%d %s%s" % (value, unit, "" if value == 1 else "s"))
    return " ".join(parts) if parts else "0 seconds"


def vc_message_timestamp(message):
    date = getattr(message, "date", None)
    if date is not None:
        try:
            return int(date.timestamp())
        except (OverflowError, OSError, ValueError):
            pass
    return int(time.time())


async def jr_service_message_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    """'<inviter> invited <users> to video chat.' (from the real service message only)."""
    message = update.effective_message
    chat = update.effective_chat
    if not message or not chat or chat.type == "private":
        return

    invited = getattr(message, "video_chat_participants_invited", None)
    if not invited:
        return
    users = list(getattr(invited, "users", None) or [])
    if not users:
        return
    if not vc_mark_event(chat.id, message.message_id, "invited"):
        return

    text = "%s invited %s to video chat." % (
        vc_inviter_label(message),
        join_names([vc_person_label(u) for u in users]),
    )
    try:
        notice = await fx_reply(message, text)
        schedule_delete(context, notice.chat_id, notice.message_id, jr_VC_NOTICE_DELETE_SECONDS)
    except TelegramError:
        jr_logger.exception("Could not send video-chat invitation notice")


async def vc_started_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    chat = update.effective_chat
    if not message or not chat or chat.type == "private":
        return
    if not getattr(message, "video_chat_started", None):
        return
    if not vc_mark_event(chat.id, message.message_id, "started"):
        return

    try:
        with db() as con:
            con.execute(
                "INSERT INTO vc_state(chat_id, started_at) VALUES (?, ?) "
                "ON CONFLICT(chat_id) DO UPDATE SET started_at=excluded.started_at",
                (chat.id, vc_message_timestamp(message)),
            )
    except sqlite3.Error:
        log.exception("Could not store video chat start time")

    try:
        await message.reply_text(
            vc_card("🟢", "Video Chat Started", vc_person_rows(message, "Started by")),
            parse_mode="HTML",
        )
    except TelegramError:
        jr_logger.exception("Could not send video-chat started notice")


async def vc_ended_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    chat = update.effective_chat
    if not message or not chat or chat.type == "private":
        return
    ended = getattr(message, "video_chat_ended", None)
    if not ended:
        return
    if not vc_mark_event(chat.id, message.message_id, "ended"):
        return

    # 1) Telegram's own duration (seconds), 2) end - stored start, 3) no duration at all.
    duration = getattr(ended, "duration", None)
    if isinstance(duration, bool) or not isinstance(duration, int) or duration < 0:
        duration = None

    started_at = None
    try:
        with db() as con:
            row = con.execute("SELECT started_at FROM vc_state WHERE chat_id=?", (chat.id,)).fetchone()
            if row:
                started_at = row["started_at"]
            con.execute("DELETE FROM vc_state WHERE chat_id=?", (chat.id,))
    except sqlite3.Error:
        log.exception("Could not read video chat start time")

    if duration is None and started_at is not None:
        diff = vc_message_timestamp(message) - int(started_at)
        if diff >= 0:
            duration = diff

    rows = vc_person_rows(message, "Ended by")
    if duration is not None:
        rows.append(("Duration", format_duration(duration)))
    try:
        await message.reply_text(vc_card("🔴", "Video Chat Ended", rows), parse_mode="HTML")
    except TelegramError:
        jr_logger.exception("Could not send video-chat ended notice")


# =========================================================
# CALLBACK ROUTER
# =========================================================

MUSIC_CALLBACK_PREFIXES = ("play_", "vcplay_", "settings_", "autoplay_")


async def jr_callback_router(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    if not query or not query.data:
        return

    data = query.data

    # Buttons that belong to the music bot (Go process, same bot token): stay silent
    # so the music bot can answer them itself.
    if data.startswith(MUSIC_CALLBACK_PREFIXES):
        return

    if data.startswith("design_"):
        await jr_design_callback(query, context, data)
        return

    if data.startswith("req_accept:") or data.startswith("req_decline:"):
        await jr_request_callback(query, context, data)
        return

    await query.answer("Unknown button.")


# =========================================================
# ERROR HANDLER
# =========================================================

async def jr_error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE,
):
    jr_logger.error(
        "Unhandled error while processing update",
        exc_info=context.error,
    )




# ==================================================
# AUTO-DELETE ACCEPTED COMMANDS
# ==================================================

COMMAND_DELETE_SECONDS = _env_int("COMMAND_DELETE_SECONDS", 5)
_KNOWN_COMMANDS = set()


async def auto_delete_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Delete the command message a few seconds after the bot accepts it (groups only)."""
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat or chat.type == "private" or not msg.text:
        return
    first = msg.text.split(None, 1)[0]
    if not first.startswith("/"):
        return
    name, _, target_bot = first[1:].partition("@")
    if target_bot and target_bot.lower() != (context.bot.username or "").lower():
        return  # addressed to another bot
    if name.lower() not in _KNOWN_COMMANDS:
        return  # not one of this bot's commands
    schedule_delete(context, chat.id, msg.message_id, COMMAND_DELETE_SECONDS)


# ==================================================
# /mclean and /aclean  (delete new messages for 1-120 seconds)
# ==================================================

CLEAN_MAX_SECONDS = 120
ADMIN_STATUSES = ("administrator", "creator", "owner")
_CLEAN_MODE = {}  # chat_id -> (deadline, "m" members only | "a" everyone)
_CLEAN_CONTROL_RE = re.compile(r"^/(?:mclean|aclean)(?:@\w+)?(?:\s|$)", re.I)


async def bot_can_delete(context, chat_id):
    try:
        me = await context.bot.get_chat_member(chat_id, context.bot.id)
        return me.status == "creator" or (
            me.status == "administrator" and getattr(me, "can_delete_messages", False)
        )
    except TelegramError:
        return False


async def _clean_command(update, context, kind):
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat:
        return
    name = "mclean" if kind == "m" else "aclean"
    if chat.type == "private":
        await fx_reply(msg, "❌ This command only works in groups.")
        return
    if not await require_admin(update, context):
        return

    arg = context.args[0].lower() if context.args else ""
    if arg in ("off", "stop", "0"):
        if _CLEAN_MODE.pop(chat.id, None) is not None:
            await fx_reply(msg, "✅ Clean mode turned off.")
            await log_event(context, chat.id, "🟤", "Clean mode", update.effective_user, None, "turned /%s OFF" % name)
        else:
            await fx_reply(msg, "Clean mode is not active.")
        return

    if not arg.isdigit():
        await fx_reply(msg, f"Usage: /{name} SECONDS (1-{CLEAN_MAX_SECONDS}) or /{name} off")
        return
    seconds = int(arg)
    if seconds < 1 or seconds > CLEAN_MAX_SECONDS:
        await fx_reply(msg, f"❌ Choose a time between 1 and {CLEAN_MAX_SECONDS} seconds.")
        return

    if not await bot_can_delete(context, chat.id):
        await fx_reply(msg, "❌ I need the 'Delete messages' permission to use clean mode.")
        return

    _CLEAN_MODE[chat.id] = (time.monotonic() + seconds, kind)
    await log_event(context, chat.id, "🟤", "Clean mode", update.effective_user, None,
                    "turned /%s ON" % name, "Time : %d sec" % seconds)
    if kind == "m":
        await fx_reply(
            msg,
            f"🧹 Member clean mode ON for {seconds} seconds\n"
            "New messages from members are deleted. Admin messages stay.",
        )
    else:
        await fx_reply(
            msg,
            f"🧹 Full clean mode ON for {seconds} seconds\n"
            "All new messages are deleted, admin messages too. Admin commands still work.",
        )


async def mclean_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _clean_command(update, context, "m")


async def aclean_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _clean_command(update, context, "a")


async def pre_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Runs first for every group message: remembers the chat and applies /mclean and /aclean."""
    chat = update.effective_chat
    msg = update.message
    if not chat or not msg or chat.type == "private":
        return
    remember_chat(chat)
    remember_message_users(msg)
    dedit_remember(chat, msg)

    mode = _CLEAN_MODE.get(chat.id)
    if mode is None:
        return
    deadline, kind = mode
    if time.monotonic() >= deadline:
        _CLEAN_MODE.pop(chat.id, None)
        return

    # Service messages (joins, pins...) are left alone so captcha and welcome keep working.
    if not msg.text and msg.effective_attachment is None:
        return
    text = msg.text or ""
    # The clean commands themselves stay, so an admin can always switch the mode off.
    if text and _CLEAN_CONTROL_RE.match(text):
        return

    user = update.effective_user
    anonymous = bool(msg.sender_chat and msg.sender_chat.id == chat.id)

    if kind == "m":
        if anonymous or not user:
            return
        if OWNER_ID and user.id == OWNER_ID:
            return
        try:
            status = await member_status(context, chat.id, user.id)
        except TelegramError:
            return
        if status in ADMIN_STATUSES:
            return
    elif text.startswith("/"):
        # Full mode: admin commands still run (they are auto-deleted a few seconds later anyway).
        if anonymous or (user and OWNER_ID and user.id == OWNER_ID):
            return
        if user:
            try:
                if await member_status(context, chat.id, user.id) in ADMIN_STATUSES:
                    return
            except TelegramError:
                pass

    if await safe_delete(context, chat.id, msg.message_id):
        raise ApplicationHandlerStop


# ==================================================
# @admin  ->  silent report to all admins
# ==================================================

REPORT_COOLDOWN_SECONDS = 60
_ADMIN_TAG_RE = re.compile(r"(?<![\w@])@admin(?!\w)", re.I)
_REPORT_LAST = {}


async def admin_report_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    chat = update.effective_chat
    user = update.effective_user
    if not msg or not chat or not user or chat.type == "private":
        return
    text = msg.text or msg.caption or ""
    if not text or not _ADMIN_TAG_RE.search(text):
        return
    if msg.sender_chat and msg.sender_chat.id == chat.id:
        return  # anonymous admin

    now = time.monotonic()
    key = (chat.id, user.id)
    last = _REPORT_LAST.get(key)
    if last is not None and now - last < REPORT_COOLDOWN_SECONDS:
        return
    if len(_REPORT_LAST) > 2000:
        for old_key in [k for k, v in _REPORT_LAST.items() if now - v >= REPORT_COOLDOWN_SECONDS]:
            _REPORT_LAST.pop(old_key, None)
        if len(_REPORT_LAST) > 2000:
            _REPORT_LAST.clear()
    _REPORT_LAST[key] = now

    try:
        admins = await context.bot.get_chat_administrators(chat.id)
    except TelegramError as exc:
        log.warning("Could not list admins for @admin report: %s", exc)
        return
    ids = [a.user.id for a in admins if not a.user.is_bot and a.user.id != user.id]
    if not ids:
        return

    # Each admin is mentioned through an invisible character: they get a notification, nothing shows.
    body = "🟢 ✦ <b>" + sc("Reported") + "</b> ✦\n<blockquote>◎ " + sc("Reported to admins") + "</blockquote>"
    for i in range(0, len(ids), 40):
        hidden = "".join('<a href="tg://user?id=%d">\u200b</a>' % uid for uid in ids[i:i + 40])
        try:
            await msg.reply_text(body + hidden, parse_mode="HTML")
        except TelegramError:
            try:
                await context.bot.send_message(chat.id, body + hidden, parse_mode="HTML")
            except TelegramError as exc:
                log.warning("@admin report failed: %s", exc)
                return


# ==================================================
# /dedit  (edited messages are deleted after 30 seconds)
# ==================================================

DEDIT_SECONDS = 30
DEDIT_EDIT_FRESH_SECONDS = 120  # an edit older than this is not a new edit (for example a reaction)
_DEDIT_PENDING = set()
_DEDIT_ON_CACHE = {}      # chat_id -> (enabled, checked_at)
_DEDIT_TABLE_READY = [False]
_DEDIT_INSERTS = [0]


def _dedit_enabled(chat_id):
    item = _DEDIT_ON_CACHE.get(chat_id)
    now = time.monotonic()
    if item and now - item[1] < 60:
        return item[0]
    value = get_setting(chat_id, "dedit", "0") == "1"
    _DEDIT_ON_CACHE[chat_id] = (value, now)
    return value


def _dedit_table():
    if not _DEDIT_TABLE_READY[0]:
        with db() as con:
            con.execute(
                "CREATE TABLE IF NOT EXISTS dedit_fp(chat_id INTEGER NOT NULL, message_id INTEGER NOT NULL, "
                "fp TEXT NOT NULL, ts INTEGER NOT NULL, PRIMARY KEY(chat_id, message_id))"
            )
        _DEDIT_TABLE_READY[0] = True


def _dedit_fingerprint(msg):
    """What the message contains: its text, caption and media. A change here is a real edit."""
    parts = [msg.text or "", msg.caption or ""]
    for attr in ("photo", "video", "animation", "document", "audio", "voice", "video_note", "sticker"):
        obj = getattr(msg, attr, None)
        if obj:
            if isinstance(obj, (list, tuple)):
                obj = obj[-1]
            parts.append("%s:%s" % (attr, getattr(obj, "file_unique_id", "")))
            break
    return hashlib.sha1("\x1f".join(parts).encode("utf-8", "ignore")).hexdigest()[:24]


def dedit_remember(chat, msg):
    """Called for every new group message: remembers what it said, so a later edit can be compared."""
    try:
        if not _dedit_enabled(chat.id):
            return
        _dedit_table()
        with db() as con:
            con.execute(
                "INSERT OR REPLACE INTO dedit_fp(chat_id, message_id, fp, ts) VALUES (?, ?, ?, ?)",
                (chat.id, msg.message_id, _dedit_fingerprint(msg), int(time.time())),
            )
            _DEDIT_INSERTS[0] += 1
            if _DEDIT_INSERTS[0] % 500 == 0:
                con.execute("DELETE FROM dedit_fp WHERE ts < ?", (int(time.time()) - 3 * 86400,))
    except Exception:
        log.exception("Dedit could not remember a message")


def _dedit_lookup(chat_id, message_id):
    _dedit_table()
    with db() as con:
        row = con.execute(
            "SELECT fp FROM dedit_fp WHERE chat_id=? AND message_id=?", (chat_id, message_id)
        ).fetchone()
    return row["fp"] if row else None


async def dedit_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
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
    if arg == "on":
        if not await bot_can_delete(context, chat.id):
            await fx_reply(msg, "❌ I need the 'Delete messages' permission to use Dedit mode.")
            return
        set_setting(chat.id, "dedit", "1")
        _DEDIT_ON_CACHE[chat.id] = (True, time.monotonic())
        await fx_reply(
            msg,
            f"✅ Dedit mode ON\nEdited messages will be deleted after {DEDIT_SECONDS} seconds.",
        )
        await log_event(context, chat.id, "🔴", "Dedit", update.effective_user, None, "turned dedit ON")
    elif arg == "off":
        set_setting(chat.id, "dedit", "0")
        _DEDIT_ON_CACHE[chat.id] = (False, time.monotonic())
        await fx_reply(msg, "✅ Dedit mode OFF")
        await log_event(context, chat.id, "🔴", "Dedit", update.effective_user, None, "turned dedit OFF")
    else:
        state = "ON" if get_setting(chat.id, "dedit", "0") == "1" else "OFF"
        await fx_reply(msg, f"Usage: /dedit on or /dedit off\nCurrent : {state}")


async def _dedit_finish(context, chat_id, message_id, notice_id, key):
    try:
        await asyncio.sleep(DEDIT_SECONDS)
        await safe_delete(context, chat_id, message_id)
        if notice_id:
            await safe_delete(context, chat_id, notice_id)
    finally:
        _DEDIT_PENDING.discard(key)


async def dedit_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.edited_message
    chat = update.effective_chat
    if not msg or not chat or chat.type == "private":
        return
    if not _dedit_enabled(chat.id):
        return
    user = update.effective_user
    if user and user.is_bot and user.id != GROUP_ANONYMOUS_BOT_ID:
        return
    # A reaction also arrives as an "edited message" update, but it carries no new edit time.
    # Only a real edit has an edit_date from the last moments.
    edited_at = getattr(msg, "edit_date", None)
    if not edited_at or datetime.now(timezone.utc) - edited_at > timedelta(seconds=DEDIT_EDIT_FRESH_SECONDS):
        return
    key = (chat.id, msg.message_id)
    if key in _DEDIT_PENDING:
        return
    # Delete only when the text / caption / media really changed. A reaction, a link preview or a
    # button update arrives as an "edited message" too, but the content stays the same.
    try:
        old_fp = _dedit_lookup(chat.id, msg.message_id)
    except Exception:
        log.exception("Dedit lookup failed")
        return
    if old_fp is None:
        return  # the original was never seen, so nobody can say it was edited: leave it alone
    if old_fp == _dedit_fingerprint(msg):
        return
    if msg.date and datetime.now(timezone.utc) - msg.date > timedelta(hours=47):
        return  # Telegram does not let bots delete messages older than 48 hours
    if not await bot_can_delete(context, chat.id):
        return

    _DEDIT_PENDING.add(key)
    anonymous = bool(msg.sender_chat and msg.sender_chat.id == chat.id)
    if anonymous or not user or user.id == GROUP_ANONYMOUS_BOT_ID:
        who = "Anonymous admin"
    else:
        who = user_tag(user)
    text = fx_format(
        f"✏️ Dedit Mode ON\n{who}\nEdited message deleted in {DEDIT_SECONDS} sec.", "HTML"
    )
    notice_id = None
    try:
        notice = await msg.reply_text(text, parse_mode="HTML")
        notice_id = notice.message_id
    except TelegramError:
        try:
            notice = await context.bot.send_message(chat.id, text, parse_mode="HTML")
            notice_id = notice.message_id
        except TelegramError:
            pass

    await log_event(context, chat.id, "🟡", "Edited message", "bot", user, "will delete the edited message of",
                    "Reason : message was edited (%d sec)" % DEDIT_SECONDS)
    task = asyncio.create_task(_dedit_finish(context, chat.id, msg.message_id, notice_id, key))
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)


# ==================================================
# /form  (promotion form that is posted and pinned)
# ==================================================

FORM_UTC_OFFSET_MINUTES = _env_int("FORM_UTC_OFFSET_MINUTES", 330)  # 330 = IST (UTC+05:30)


def _form_name(user, fallback_id):
    name = (getattr(user, "full_name", "") or "").strip() if user is not None else ""
    return _html.escape(name or ("User %s" % fallback_id))


def _form_username(user):
    username = getattr(user, "username", None) if user is not None else None
    return "<code>@%s</code>" % _html.escape(username) if username else "No username"


def build_promotion_form(target, target_id_value, promoter, labels):
    offset = FORM_UTC_OFFSET_MINUTES
    now = datetime.now(timezone(timedelta(minutes=offset)))
    zone = "UTC%s%02d:%02d" % ("+" if offset >= 0 else "-", abs(offset) // 60, abs(offset) % 60)
    rows = [
        ("Name", _form_name(target, target_id_value)),
        ("Username", _form_username(target)),
        ("User ID", "<code>%s</code>" % target_id_value),
        ("Promoted by", _form_name(promoter, getattr(promoter, "id", "")) ),
        ("Promoter username", _form_username(promoter)),
        ("Promoter ID", "<code>%s</code>" % getattr(promoter, "id", "")),
        ("Date", now.strftime("%d %b %Y")),
        ("Time", now.strftime("%I:%M %p") + " (" + zone + ")"),
    ]
    body = "\n".join("◎ %s : %s" % (sc(label), value) for label, value in rows)
    powers = "\n".join("└┈➤ " + sc(label) for label in labels) or "└┈➤ " + sc("No optional powers")
    tag = "blockquote expandable" if len(labels) > 8 else "blockquote"
    return (
        "🟣 ✦ <b>%s</b> ✦\n<blockquote>%s</blockquote>\n"
        "🛡 <b>%s</b>\n<%s>%s</blockquote>"
    ) % (sc("Admin Promotion Form"), body, sc("Powers"), tag, powers)


async def post_promotion_form(context, chat_id, target, target_id_value, promoter, labels):
    """Send the form and pin it. Never raises: a missing pin right must not break the promotion."""
    try:
        if get_setting(chat_id, "promo_form", "1") != "1":
            return
        text = build_promotion_form(target, target_id_value, promoter, labels)
        sent = await context.bot.send_message(chat_id, text, parse_mode="HTML")
    except Exception as exc:
        log.warning("Promotion form could not be sent: %s", exc)
        return
    try:
        await context.bot.pin_chat_message(chat_id, sent.message_id, disable_notification=True)
    except TelegramError as exc:
        log.warning("Promotion form could not be pinned: %s", exc)


async def form_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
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
    if arg == "on":
        set_setting(chat.id, "promo_form", "1")
        await log_event(context, chat.id, "🟣", "Promotion form", update.effective_user, None, "turned the promotion form ON")
        await fx_reply(
            msg,
            "✅ Promotion form ON\nA form is posted and pinned whenever an admin is promoted through this bot.",
        )
    elif arg == "off":
        set_setting(chat.id, "promo_form", "0")
        await fx_reply(msg, "✅ Promotion form OFF")
        await log_event(context, chat.id, "🟣", "Promotion form", update.effective_user, None, "turned the promotion form OFF")
    else:
        state = "ON" if get_setting(chat.id, "promo_form", "1") == "1" else "OFF"
        await fx_reply(msg, f"Usage: /form on or /form off\nCurrent : {state}")


# ==================================================
# GAALI (ABUSIVE WORDS) FILTER
# ==================================================

BIO_CACHE_SECONDS = _env_int("BIO_CACHE_SECONDS", 0)  # 0 = check the bio on every message
NOTICE_COOLDOWN_SECONDS = 30

_ABUSE_TERMS = [
    # Hinglish
    "madarchod", "madarchodd", "maderchod", "madrchod", "mderchod", "behenchod", "bhenchod", "behnchod", "bhnchod",
    "benchod", "bahenchod", "behanchod", "chutiya", "chutia", "chutiye", "chutiyapa", "chutiyaa", "chut", "chutad",
    "chutmarike", "gandu", "gaandu", "gand", "gaand", "gandmara", "lund", "lauda", "lawda", "loda", "lode", "lavda",
    "bhosdike", "bhosdika", "bhosdi", "bhosda", "bhosadike", "bhosadi", "bsdk", "bkl", "mkc", "mc", "bc",
    "randi", "randwa", "raand", "rand", "harami", "haramzada", "haramzade", "haramkhor", "kamina", "kamine",
    "kutta", "kutte", "kutti", "kuttiya", "saala kutta", "kutte ki aulad", "suar", "suwar", "sorry ke bachche",
    "tatti", "hijra", "hijda", "chakka", "jhatu", "jhaatu", "jhant", "tatte", "tatta", "lavde", "laude",
    "teri maa ki", "teri maa ka", "teri behen ki", "teri behen ka", "maa ki chut", "maa chod", "maachod",
    "behen ke lund", "bhadwa", "bhadwe", "bhadva", "bhadve", "dalla", "dalle", "gandfat", "gandphat", "randikhana",
    "chodu", "chod", "chodna", "chodunga", "chodenge", "chudai", "chudayi", "chudasi", "chuda", "chudi",
    "bakchod", "bakchodi", "bakland", "nalayak", "nikamma", "ullu ka pattha", "pagal kutta",
    # English
    "fuck", "fucker", "fucking", "fucked", "motherfucker", "mf", "shit", "bullshit", "bitch", "bastard", "asshole",
    "dick", "dickhead", "pussy", "cunt", "whore", "slut", "prostitute", "nigger", "nigga", "retard", "moron", "idiot",
    "stupid", "wtf", "stfu", "dumbass", "jackass", "bloody hell", "son of a bitch", "piss off", "screw you",
    # Devanagari
    "मादरचोद", "मादरजात", "बहनचोद", "भेनचोद", "बहन के लंड", "चूतिया", "चुतिया", "चूतिये", "चूत", "चुत", "गांडू", "गाँडू",
    "गांड", "गाँड", "लंड", "लौड़ा", "लौडा", "लोड़ा", "भोसड़ी", "भोसड़ीके", "भोसडीके", "भोसड़ा", "रंडी", "रांड", "हरामी",
    "हरामज़ादा", "हरामजादा", "हरामखोर", "कमीना", "कमीने", "कुत्ता", "कुत्ते", "कुत्ती", "सुअर", "टट्टी", "हिजड़ा", "हिजड़े",
    "चक्का", "झाटू", "झांट", "भड़वा", "भड़वे", "चोदू", "चोद", "चुदाई", "बकचोद", "बकचोदी", "बकलंड", "तेरी माँ की", "तेरी मां की",
    "तेरी बहन की", "माँ चोद", "मां चोद", "निकम्मा", "नालायक", "साला कुत्ता",
]


def _extra_terms(name):
    return [t.strip().lower() for t in os.environ.get(name, "").split(",") if t.strip()]


def _term_pattern(term):
    parts = []
    for ch in term:
        parts.append(r"\s+" if ch == " " else re.escape(ch) + "+")
    return "".join(parts)


def _build_term_regex(terms):
    ordered = sorted(set(terms), key=len, reverse=True)
    return re.compile(r"(?<![\w])(?:" + "|".join(_term_pattern(t) for t in ordered) + r")(?![\w])")


_ABUSE_RE = _build_term_regex(_ABUSE_TERMS + _extra_terms("EXTRA_GALI_WORDS"))
_ZERO_WIDTH_RE = re.compile("[​-‏‪-‮⁠﻿]")
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})
_SPACED_RE = re.compile(r"(?<!\w)(?:\w[\s.\-_*]+){2,}\w(?!\w)")


def normalize_for_filter(text):
    """Fancy fonts, zero-width characters, leet digits and s.p.a.c.e.d letters all become plain text."""
    t = unicodedata.normalize("NFKC", text)
    t = _ZERO_WIDTH_RE.sub("", t).lower().translate(_LEET)
    return _SPACED_RE.sub(lambda m: re.sub(r"[\s.\-_*]+", "", m.group(0)), t)


def abuse_text_hit(text):
    return bool(_ABUSE_RE.search(normalize_for_filter(text)))


# --------------------------------------------------
# Shared helpers for the two filters
# --------------------------------------------------

_NOTICE_LAST = {}


def sender_tag(msg, user):
    anonymous = bool(msg.sender_chat and msg.sender_chat.id == msg.chat_id)
    if anonymous or not user or user.id == GROUP_ANONYMOUS_BOT_ID:
        return "An anonymous admin"
    return user_tag(user)


async def send_filter_notice(context, chat_id, key, text):
    now = time.monotonic()
    last = _NOTICE_LAST.get(key)
    if last is not None and now - last < NOTICE_COOLDOWN_SECONDS:
        return
    if len(_NOTICE_LAST) > 2000:
        for old_key in [k for k, v in _NOTICE_LAST.items() if now - v >= NOTICE_COOLDOWN_SECONDS]:
            _NOTICE_LAST.pop(old_key, None)
        if len(_NOTICE_LAST) > 2000:
            _NOTICE_LAST.clear()
    _NOTICE_LAST[key] = now
    try:
        await context.bot.send_message(chat_id, fx_format(text, "HTML"), parse_mode="HTML")
    except TelegramError as exc:
        log.warning("Filter notice failed: %s", exc)


async def abuse_filter(update, context):
    """Delete messages with abusive words (gaali). Returns True if the message was deleted."""
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if not msg or not chat or chat.type == "private":
        return False
    if user and ((user.is_bot and user.id != GROUP_ANONYMOUS_BOT_ID) or user.id == 777000):
        return False
    if get_setting(chat.id, "abuse", "1") != "1":
        return False

    text = msg.text or msg.caption or ""
    if not text or not abuse_text_hit(text):
        return False

    if not await safe_delete(context, chat.id, msg.message_id):
        return False
    await log_event(context, chat.id, "🔴", "Message deleted", "bot", user, "deleted a message of", "Reason : abusive words")
    await send_filter_notice(
        context,
        chat.id,
        ("abuse", chat.id, user.id if user else 0),
        "🚫 Abusive Language\nA message from %s was deleted. Abusive words are not allowed." % sender_tag(msg, user),
    )
    return True


# --------------------------------------------------
# Telegram link in the sender's bio
# --------------------------------------------------

_BIO_CACHE = {}
_TG_LINK_RE = re.compile(
    r"(?i)(?:https?://)?(?:www\.)?(?:t|telegram)\.me/\S+|(?:https?://)?telegram\.dog/\S+|tg://\S+|\bjoinchat\b"
)


async def user_bio(context, user_id):
    now = time.monotonic()
    hit = _BIO_CACHE.get(user_id) if BIO_CACHE_SECONDS > 0 else None
    if hit and hit[0] > now:
        return hit[1]
    bio, ttl = "", 0
    try:
        info = await context.bot.get_chat(user_id)
        bio = getattr(info, "bio", None) or ""
        ttl = BIO_CACHE_SECONDS
    except TelegramError:
        pass
    if ttl <= 0:
        _BIO_CACHE.pop(user_id, None)
        return bio
    if len(_BIO_CACHE) >= 3000:
        for old_id in [k for k, v in _BIO_CACHE.items() if v[0] <= now]:
            _BIO_CACHE.pop(old_id, None)
        if len(_BIO_CACHE) >= 3000:
            _BIO_CACHE.clear()
    _BIO_CACHE[user_id] = (now + ttl, bio)
    return bio


async def bio_link_filter(update, context):
    """Delete the message of a member whose bio has a Telegram link. Returns True if deleted."""
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if not msg or not chat or not user or chat.type == "private" or user.is_bot:
        return False
    if msg.sender_chat or user.id == 777000:
        return False
    if get_setting(chat.id, "biolink", "1") != "1":
        return False
    bio = await user_bio(context, user.id)
    if not bio or not _TG_LINK_RE.search(bio):
        return False
    log.info("Bio link: user %s bio read by the bot = %r", user.id, bio[:120])
    if not await safe_delete(context, chat.id, msg.message_id):
        return False
    await log_event(context, chat.id, "🔴", "Message deleted", "bot", user, "deleted a message of", "Reason : Telegram link in bio")
    await send_filter_notice(
        context,
        chat.id,
        ("bio", chat.id, user.id),
        "🚫 Bio Link Detected\n%s has a link in their bio, so the message was deleted." % user_tag(user),
    )
    return True


async def _toggle_setting_command(update, context, name, key, on_text, off_text):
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
    if arg == "on":
        set_setting(chat.id, key, "1")
        await fx_reply(msg, on_text)
        await log_event(context, chat.id, "🔵", name.capitalize(), update.effective_user, None, "turned %s ON" % name)
    elif arg == "off":
        set_setting(chat.id, key, "0")
        await fx_reply(msg, off_text)
        await log_event(context, chat.id, "🔵", name.capitalize(), update.effective_user, None, "turned %s OFF" % name)
    else:
        state = "ON" if get_setting(chat.id, key, "1") == "1" else "OFF"
        await fx_reply(msg, f"Usage: /{name} on or /{name} off\nCurrent : {state}")




# ==================================================
#  /chat  (bot owner only, in the bot's private chat)
#  1. /chat shows every group the bot is in as buttons.
#  2. Tap a group, then send the bot any message.
#  3. The bot copies that message into the group exactly as you wrote it
#     (same formatting, photo, sticker ... anything) and then sends you a
#     second message with a Pin button, so you can pin it if you want.
# ==================================================

CHAT_PAGE_SIZE = 10


def _chat_is_owner(user_id):
    return bool(OWNER_ID) and user_id == OWNER_ID


def _chat_groups():
    """[(chat_id, title), ...] of the groups and supergroups the bot is in."""
    try:
        with db() as con:
            rows = con.execute(
                "SELECT chat_id, title FROM known_chats "
                "WHERE chat_type IN ('group', 'supergroup') ORDER BY title COLLATE NOCASE"
            ).fetchall()
    except sqlite3.Error:
        log.exception("Could not read the group list")
        return []
    return [(row["chat_id"], (row["title"] or "").strip() or str(row["chat_id"])) for row in rows]


def _chat_keyboard(page):
    """Returns (total groups, page, pages, keyboard)."""
    groups = _chat_groups()
    pages = max(1, math.ceil(len(groups) / CHAT_PAGE_SIZE))
    page = min(max(page, 0), pages - 1)
    chunk = groups[page * CHAT_PAGE_SIZE:(page + 1) * CHAT_PAGE_SIZE]
    rows = [[InlineKeyboardButton(title[:45], callback_data="chatpick:%d" % chat_id)] for chat_id, title in chunk]
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton("◀", callback_data="chatpage:%d" % (page - 1)))
        nav.append(InlineKeyboardButton("%d/%d" % (page + 1, pages), callback_data="chatpage:%d" % page))
        if page < pages - 1:
            nav.append(InlineKeyboardButton("▶", callback_data="chatpage:%d" % (page + 1)))
        rows.append(nav)
    return len(groups), page, pages, (InlineKeyboardMarkup(rows) if rows else None)


def _chat_title_html(title):
    return "<code>%s</code>" % _html.escape(title, quote=False)


async def chat_command(update, context):
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if not msg or not chat or not user:
        return
    if not _chat_is_owner(user.id):
        await fx_reply(msg, "❌ Only the bot owner can use this command.")
        return
    if chat.type != "private":
        await fx_reply(msg, "❌ Use /chat in the bot's private chat.")
        return
    context.user_data.pop("chat_target", None)
    total, _page, _pages, markup = _chat_keyboard(0)
    if not total:
        await fx_reply(msg, "❌ No groups found yet. A group is listed after the bot sees a message or event in it.")
        return
    await fx_reply(
        msg,
        "Choose a group\nGroups: %d\nTap a group, then send the message you want posted there." % total,
        reply_markup=markup,
    )


async def chat_callback(update, context):
    query = update.callback_query
    if not query or not query.data:
        return
    user = query.from_user
    if not user or not _chat_is_owner(user.id):
        await query.answer("Only the bot owner can use this.", show_alert=True)
        return
    action, _, value = query.data.partition(":")
    try:
        if action == "chatpage":
            total, _page, _pages, markup = _chat_keyboard(int(value))
            await query.answer()
            if markup is not None:
                try:
                    await query.edit_message_reply_markup(reply_markup=markup)
                except BadRequest:
                    pass  # same page tapped again
        elif action == "chatpick":
            chat_id = int(value)
            title = dict(_chat_groups()).get(chat_id)
            if title is None:
                await query.answer("That group is not in the list any more.", show_alert=True)
                return
            context.user_data["chat_target"] = chat_id
            await query.answer()
            text = fx_format(
                "✅ Group selected\nGroup: %s\nNow send the message you want posted there. "
                "Send /chat to choose another group." % _chat_title_html(title),
                "HTML",
            )
            cancel = InlineKeyboardMarkup([[InlineKeyboardButton("✖ Cancel", callback_data="chatcancel:0")]])
            await query.edit_message_text(text, parse_mode="HTML", reply_markup=cancel)
        elif action == "chatcancel":
            context.user_data.pop("chat_target", None)
            await query.answer("Cancelled.")
            await query.edit_message_text(fx_format("Cancelled. Send /chat to start again.", "HTML"), parse_mode="HTML")
        elif action == "chatpin":
            chat_id_text, _, message_text = value.rpartition(":")
            chat_id = int(chat_id_text)
            message_id = int(message_text)
            try:
                await context.bot.pin_chat_message(chat_id=chat_id, message_id=message_id)
            except TelegramError as exc:
                log.warning("Could not pin the message in %s: %s", chat_id, exc)
                await query.answer("Could not pin. The bot must be an admin with the Pin messages right.", show_alert=True)
                return
            await query.answer("Pinned.")
            title = dict(_chat_groups()).get(chat_id, str(chat_id))
            await query.edit_message_text(
                fx_format("📌 Message pinned\nGroup: %s" % _chat_title_html(title), "HTML"),
                parse_mode="HTML",
            )
        else:
            await query.answer("Unknown button.")
    except ValueError:
        await query.answer("Unknown button.")
    except BadRequest as exc:
        log.warning("/chat button could not update its message: %s", exc)
        try:
            await query.answer()
        except TelegramError:
            pass


async def chat_message_handler(update, context):
    """After a group was picked with /chat, copies the owner's next private message into it."""
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if not msg or not chat or not user or chat.type != "private":
        return
    pending_other = context.user_data.get("oc_other")
    if pending_other and _chat_is_owner(user.id) and (msg.text or getattr(msg, "forward_origin", None) or getattr(msg, "forward_from", None)):
        await oc_other_text(update, context, pending_other)
        return
    title_chat = context.user_data.get("oc_title")
    if title_chat and _chat_is_owner(user.id) and msg.text:
        context.user_data.pop("oc_title", None)
        new_title = msg.text.strip()[:16]
        try:
            await context.bot.set_chat_administrator_custom_title(title_chat, user.id, new_title)
            await fx_reply(msg, "✅ Your title in that group is now: %s" % _chat_title_html(new_title), parse_mode="HTML")
        except TelegramError as exc:
            await fx_reply(msg, "❌ Could not set the title: %s" % _chat_title_html(str(exc)), parse_mode="HTML")
        return
    target = context.user_data.get("chat_target")
    if not target or not _chat_is_owner(user.id):
        return
    context.user_data.pop("chat_target", None)
    title = dict(_chat_groups()).get(target, str(target))
    try:
        sent = await context.bot.copy_message(chat_id=target, from_chat_id=chat.id, message_id=msg.message_id)
    except TelegramError as exc:
        log.warning("/chat could not send the message to %s: %s", target, exc)
        await fx_reply(
            msg,
            "❌ Could not send the message\nGroup: %s\nReason: %s\nSend /chat to try again."
            % (_chat_title_html(title), _chat_title_html(str(exc))),
            parse_mode="HTML",
        )
        return
    pin = InlineKeyboardMarkup([[InlineKeyboardButton("📌 Pin", callback_data="chatpin:%d:%d" % (target, sent.message_id))]])
    await fx_reply(
        msg,
        "✅ Message sent\nGroup: %s\nTap Pin if you want it pinned there." % _chat_title_html(title),
        parse_mode="HTML",
        reply_markup=pin,
    )


# ==================================================
#  /oinfo  (bot owner only, in the bot's private chat)
#  Lists every group and channel the bot is in as buttons. Tapping one shows
#  whether the bot is an admin there and which admin powers it has, with a
#  "Generate link" button that gives the chat's link.
# ==================================================

OINFO_PAGE_SIZE = 10

_OINFO_POWERS = (
    ("can_manage_chat", "Manage chat"),
    ("can_change_info", "Change info"),
    ("can_post_messages", "Post messages"),
    ("can_edit_messages", "Edit messages"),
    ("can_delete_messages", "Delete messages"),
    ("can_invite_users", "Invite users / links"),
    ("can_restrict_members", "Ban / restrict members"),
    ("can_pin_messages", "Pin messages"),
    ("can_promote_members", "Add new admins"),
    ("can_manage_video_chats", "Manage video chats"),
    ("can_manage_topics", "Manage topics"),
    ("is_anonymous", "Anonymous admin"),
)


def _oinfo_chats():
    """[(chat_id, title, chat_type), ...] for every group, supergroup and channel."""
    try:
        with db() as con:
            rows = con.execute(
                "SELECT chat_id, title, chat_type FROM known_chats "
                "WHERE chat_type IN ('group', 'supergroup', 'channel') "
                "ORDER BY (chat_type = 'channel'), title COLLATE NOCASE"
            ).fetchall()
    except sqlite3.Error:
        log.exception("Could not read the chat list")
        return []
    return [(r["chat_id"], (r["title"] or "").strip() or str(r["chat_id"]), r["chat_type"]) for r in rows]


def _oinfo_keyboard(page):
    """Returns (total chats, page, pages, keyboard)."""
    chats = _oinfo_chats()
    pages = max(1, math.ceil(len(chats) / OINFO_PAGE_SIZE))
    page = min(max(page, 0), pages - 1)
    chunk = chats[page * OINFO_PAGE_SIZE:(page + 1) * OINFO_PAGE_SIZE]
    rows = []
    for chat_id, title, chat_type in chunk:
        icon = "📢" if chat_type == "channel" else "👥"
        rows.append([InlineKeyboardButton("%s %s" % (icon, title[:40]), callback_data="oinfopick:%d:%d" % (chat_id, page))])
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton("◀", callback_data="oinfopage:%d" % (page - 1)))
        nav.append(InlineKeyboardButton("%d/%d" % (page + 1, pages), callback_data="oinfopage:%d" % page))
        if page < pages - 1:
            nav.append(InlineKeyboardButton("▶", callback_data="oinfopage:%d" % (page + 1)))
        rows.append(nav)
    return len(chats), page, pages, (InlineKeyboardMarkup(rows) if rows else None)


def _oinfo_list_text(total):
    return fx_format(
        "Choose a chat\nChats: %d\nTap a group or channel to see the bot's powers there and to get its link." % total,
        "HTML",
    )


async def _oinfo_details_text(bot, chat_id, title, chat_type, link=None):
    lines = [
        "🔎 Chat info",
        "Name: %s" % _chat_title_html(title),
        "Type: %s" % ("Channel" if chat_type == "channel" else "Group"),
    ]
    try:
        member = await bot.get_chat_member(chat_id, bot.id)
    except TelegramError as exc:
        lines.append("Status: ❌ Could not check, the bot may have been removed")
        lines.append("Reason: %s" % _chat_title_html(str(exc)))
    else:
        raw_status = getattr(member, "status", "")
        status = str(getattr(raw_status, "value", raw_status))
        if status.endswith("creator") or status.endswith("owner"):
            lines.append("Status: ✅ Owner, has every power")
        elif status.endswith("administrator"):
            lines.append("Status: ✅ Admin")
            lines.append("Powers:")
            for attr, label in _OINFO_POWERS:
                value = getattr(member, attr, None)
                if value is None:
                    continue
                lines.append("• %s %s" % ("✅" if value else "❌", label))
        elif status.endswith("restricted"):
            lines.append("Status: ❌ Not an admin (restricted member)")
        elif status.endswith("member"):
            lines.append("Status: ❌ Not an admin")
        else:
            lines.append("Status: ❌ Not in this chat any more")
    if link:
        lines.append("Link: %s" % link)
    return fx_format("\n".join(lines), "HTML")


def _oinfo_details_keyboard(chat_id, page):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔗 Generate link", callback_data="oinfolink:%d:%d" % (chat_id, page))],
        [InlineKeyboardButton("◀ Back", callback_data="oinfoback:%d" % page)],
    ])


async def _oinfo_get_link(bot, chat_id):
    """Public username link, else the chat's invite link, else a new invite link."""
    chat = await bot.get_chat(chat_id)
    username = getattr(chat, "username", None)
    if username:
        return "https://t.me/%s" % username
    existing = getattr(chat, "invite_link", None)
    if existing:
        return existing
    created = await bot.create_chat_invite_link(chat_id=chat_id)
    return created.invite_link


async def oinfo_command(update, context):
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if not msg or not chat or not user:
        return
    if not _chat_is_owner(user.id):
        await fx_reply(msg, "❌ Only the bot owner can use this command.")
        return
    if chat.type != "private":
        await fx_reply(msg, "❌ Use /oinfo in the bot's private chat.")
        return
    total, _page, _pages, markup = _oinfo_keyboard(0)
    if not total:
        await fx_reply(msg, "❌ No groups or channels found yet. A chat is listed after the bot sees a message or event in it.")
        return
    await fx_reply(
        msg,
        "Choose a chat\nChats: %d\nTap a group or channel to see the bot's powers there and to get its link." % total,
        reply_markup=markup,
    )


async def _oinfo_show_list(query, page):
    total, _page, _pages, markup = _oinfo_keyboard(page)
    await query.answer()
    if not total:
        await query.edit_message_text(
            fx_format("❌ No groups or channels found yet.", "HTML"), parse_mode="HTML"
        )
        return
    try:
        await query.edit_message_text(_oinfo_list_text(total), parse_mode="HTML", reply_markup=markup)
    except BadRequest:
        pass  # same page tapped again


async def oinfo_callback(update, context):
    query = update.callback_query
    if not query or not query.data:
        return
    user = query.from_user
    if not user or not _chat_is_owner(user.id):
        await query.answer("Only the bot owner can use this.", show_alert=True)
        return
    action, _, value = query.data.partition(":")
    parts = value.split(":")
    try:
        if action in ("oinfopage", "oinfoback"):
            await _oinfo_show_list(query, int(parts[0]))
        elif action in ("oinfopick", "oinfolink"):
            chat_id = int(parts[0])
            page = int(parts[1])
            known = {cid: (title, ctype) for cid, title, ctype in _oinfo_chats()}
            if chat_id not in known:
                await query.answer("That chat is not in the list any more.", show_alert=True)
                return
            title, chat_type = known[chat_id]
            link = None
            if action == "oinfolink":
                try:
                    link = await _oinfo_get_link(context.bot, chat_id)
                except TelegramError as exc:
                    log.warning("/oinfo could not get a link for %s: %s", chat_id, exc)
                    await query.answer(
                        "Could not generate a link. The bot must be an admin with the Invite users right.",
                        show_alert=True,
                    )
                    return
                if not link:
                    await query.answer("No link available for this chat.", show_alert=True)
                    return
            await query.answer()
            text = await _oinfo_details_text(context.bot, chat_id, title, chat_type, link)
            try:
                await query.edit_message_text(
                    text, parse_mode="HTML", reply_markup=_oinfo_details_keyboard(chat_id, page)
                )
            except BadRequest:
                pass  # nothing changed
        else:
            await query.answer("Unknown button.")
    except (ValueError, IndexError):
        await query.answer("Unknown button.")
    except BadRequest as exc:
        log.warning("/oinfo button could not update its message: %s", exc)


# ==================================================
#  /ochat  (bot owner only, in the bot's private chat)
#  Use the bot as your own ID: pick a group, then promote / demote / unmute / unban yourself,
#  get an invite link, open or close the chat, set your admin title, post a message ...
#  (the bot can only do what its own admin powers in that group allow)
# ==================================================

OC_PAGE_SIZE = 10
_OC_RIGHTS = (
    "can_manage_chat", "can_change_info", "can_delete_messages", "can_invite_users",
    "can_restrict_members", "can_pin_messages", "can_promote_members", "can_manage_video_chats",
    "can_manage_topics", "can_post_stories", "can_edit_stories", "can_delete_stories",
)


def _oc_full_permissions():
    return ChatPermissions(
        can_send_messages=True, can_send_audios=True, can_send_documents=True, can_send_photos=True,
        can_send_videos=True, can_send_video_notes=True, can_send_voice_notes=True,
        can_send_polls=True, can_send_other_messages=True, can_add_web_page_previews=True,
        can_invite_users=True, can_pin_messages=True, can_change_info=True,
    )


def _oc_status(member):
    raw = getattr(member, "status", "")
    return str(getattr(raw, "value", raw))


def _oc_list_keyboard(page):
    chats = _oinfo_chats()
    pages = max(1, math.ceil(len(chats) / OC_PAGE_SIZE))
    page = min(max(page, 0), pages - 1)
    chunk = chats[page * OC_PAGE_SIZE:(page + 1) * OC_PAGE_SIZE]
    rows = []
    for chat_id, title, chat_type in chunk:
        icon = "📢" if chat_type == "channel" else "👥"
        rows.append([InlineKeyboardButton("%s %s" % (icon, title[:40]), callback_data="oc:pick:%d:%d" % (chat_id, page))])
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton("◀", callback_data="oc:page:0:%d" % (page - 1)))
        nav.append(InlineKeyboardButton("%d/%d" % (page + 1, pages), callback_data="oc:page:0:%d" % page))
        if page < pages - 1:
            nav.append(InlineKeyboardButton("▶", callback_data="oc:page:0:%d" % (page + 1)))
        rows.append(nav)
    return len(chats), (InlineKeyboardMarkup(rows) if rows else None)


def _oc_panel_keyboard(chat_id, page):
    def b(label, act):
        return InlineKeyboardButton(label, callback_data="oc:%s:%d:%d" % (act, chat_id, page))
    return InlineKeyboardMarkup([
        [b("⬆ Promote me", "pro"), b("⬇ Demote me", "dem")],
        [b("🔊 Unmute me", "unm"), b("♻ Unban me", "unb")],
        [b("🏷 Set my title", "ttl"), b("🔗 Invite link", "lnk")],
        [b("🔓 Open chat", "opn"), b("🔒 Close chat", "cls")],
        [b("✉ Send message", "snd"), b("📋 Admins", "adm")],
        [b("👤 Other user (ban / mute / promote ...)", "oth")],
        [b("🔄 Refresh", "ref"), b("◀ Back", "back")],
    ])


async def _oc_panel_text(bot, chat_id, title, chat_type, extra=None):
    lines = [
        "🛠 Owner control",
        "Chat: %s" % _chat_title_html(title),
    ]
    try:
        bm = await bot.get_chat_member(chat_id, bot.id)
        status = _oc_status(bm)
        if status.endswith("administrator"):
            lines.append("Bot: ✅ Admin, add new admins: %s" % ("✅" if getattr(bm, "can_promote_members", False) else "❌"))
        else:
            lines.append("Bot: ❌ Not an admin")
    except TelegramError as exc:
        lines.append("Bot: ❌ Could not check (%s)" % _chat_title_html(str(exc)[:80]))
    try:
        om = await bot.get_chat_member(chat_id, OWNER_ID)
        status = _oc_status(om)
        if status.endswith("creator") or status.endswith("owner"):
            lines.append("You: 👑 Owner")
        elif status.endswith("administrator"):
            lines.append("You: ✅ Admin")
        elif status.endswith("restricted"):
            muted = getattr(om, "can_send_messages", True) is False
            lines.append("You: %s" % ("🔇 Muted" if muted else "⚠ Restricted"))
        elif status.endswith("member"):
            lines.append("You: Member")
        elif status.endswith("kicked") or status.endswith("banned"):
            lines.append("You: 🚫 Banned")
        else:
            lines.append("You: Not in this chat")
    except TelegramError:
        lines.append("You: Not in this chat")
    if extra:
        lines.extend(extra)
    return fx_format("\n".join(lines), "HTML")



# ---- /ochat: act on ANY user (you only send their @username or ID) ----
# act code -> (what the bot does, button, title for the log / result)
_OC_OTHER = {
    "ob":  ("ban",     "🔨 Ban",     "Banned"),
    "oub": ("unban",   "♻ Unban",    "Unbanned"),
    "om":  ("mute",    "🔇 Mute",    "Muted"),
    "oum": ("unmute",  "🔊 Unmute",  "Unmuted"),
    "op":  ("promote", "⬆ Promote",  "Promoted"),
    "od":  ("demote",  "⬇ Demote",   "Demoted"),
    "ok":  ("kick",    "👢 Kick",    "Kicked"),
}


def _oc_other_keyboard(chat_id, page):
    def b(act):
        return InlineKeyboardButton(_OC_OTHER[act][1], callback_data="oc:%s:%d:%d" % (act, chat_id, page))
    return InlineKeyboardMarkup([
        [b("ob"), b("oub")],
        [b("om"), b("oum")],
        [b("op"), b("od")],
        [b("ok")],
        [InlineKeyboardButton("◀ Back", callback_data="oc:pick:%d:%d" % (chat_id, page))],
    ])


async def _oc_resolve_user(bot, text, msg=None):
    """@username, username or numeric ID (or a forwarded message) -> user ID, or None."""
    if msg is not None:
        fchat, fuser = _id_origin(msg)
        if fuser is not None:
            return fuser.id
    parts = (text or "").strip().split()
    if not parts:
        return None
    word = parts[0]
    if word.lstrip("-").isdigit():
        return int(word)
    uid = lookup_username(word)
    if uid is not None:
        return uid
    try:
        return (await bot.get_chat("@" + word.lstrip("@"))).id
    except TelegramError:
        return None


async def _oc_fresh_invite(bot, chat_id):
    """Invite link that sends a join request (valid 24 hours). The invited person is accepted automatically;
    anyone else who uses the link goes through the normal Accept / Decline buttons."""
    try:
        created = await bot.create_chat_invite_link(
            chat_id=chat_id, creates_join_request=True, expire_date=int(time.time()) + 86400, name="Owner invite",
        )
        return created.invite_link
    except TelegramError:
        return await _oinfo_get_link(bot, chat_id)


async def oc_other_text(update, context, pending):
    """The owner sent the @username / ID after choosing an action in /ochat -> other user."""
    msg = update.effective_message
    user = update.effective_user
    bot = context.bot
    act, chat_id, page = pending
    context.user_data.pop("oc_other", None)
    action, _label, title = _OC_OTHER[act]
    uid = await _oc_resolve_user(bot, msg.text or "", msg)
    if uid is None:
        await fx_reply(
            msg,
            "❌ I could not find that user.\nSend the numeric ID, or the @username of someone I have seen before.",
        )
        context.user_data["oc_other"] = pending     # let the owner try again
        return
    if uid == bot.id:
        await fx_reply(msg, "❌ I cannot do that to myself.")
        return
    try:
        if action == "ban":
            await bot.ban_chat_member(chat_id, uid)
        elif action == "unban":
            await bot.unban_chat_member(chat_id, uid, only_if_banned=True)
        elif action == "mute":
            await bot.restrict_chat_member(chat_id, uid, ChatPermissions(can_send_messages=False))
        elif action == "unmute":
            await bot.restrict_chat_member(chat_id, uid, _oc_full_permissions())
        elif action == "kick":
            await bot.ban_chat_member(chat_id, uid)
            await bot.unban_chat_member(chat_id, uid, only_if_banned=True)
        elif action in ("promote", "demote"):
            bm = await bot.get_chat_member(chat_id, bot.id)
            if action == "promote" and not getattr(bm, "can_promote_members", False):
                await fx_reply(msg, "❌ The bot needs the 'Add new admins' power in that chat first.")
                return
            known = {cid: ctype for cid, _t, ctype in _oinfo_chats()}
            is_channel = known.get(chat_id) == "channel"
            on = action == "promote"
            kwargs = {attr: (bool(getattr(bm, attr, False)) if on else False) for attr in _OC_RIGHTS}
            if is_channel:
                kwargs["can_post_messages"] = bool(getattr(bm, "can_post_messages", False)) if on else False
                kwargs["can_edit_messages"] = bool(getattr(bm, "can_edit_messages", False)) if on else False
            await bot.promote_chat_member(chat_id, uid, is_anonymous=False, **kwargs)
    except TelegramError as exc:
        await fx_reply(msg, "❌ Could not do it: %s" % _chat_title_html(str(exc)[:200]), parse_mode="HTML")
        return

    if action == "unban":
        oc_preapprove(chat_id, uid)    # when this person asks to join, the bot accepts the request itself
    group = dict((cid, t) for cid, t, _c in _oinfo_chats()).get(chat_id, str(chat_id))
    who = log_who(await log_resolve(context, chat_id, uid))
    rows = [[InlineKeyboardButton("🔁 " + _label.split(" ", 1)[1] + " another", callback_data="oc:%s:%d:%d" % (act, chat_id, page))]]
    if action == "unban":
        rows.insert(0, [
            InlineKeyboardButton("📨 Send invite to them", callback_data="oc:inv:%d:%d" % (chat_id, uid)),
            InlineKeyboardButton("🔗 Get invite link", callback_data="oc:ilk:%d:%d" % (chat_id, uid)),
        ])
    rows.append([InlineKeyboardButton("◀ Panel", callback_data="oc:pick:%d:%d" % (chat_id, page))])
    await fx_reply(
        msg,
        "✅ %s\n%s\nChat : %s" % (title, who, _chat_title_html(group)),
        parse_mode="HTML", reply_markup=InlineKeyboardMarkup(rows),
    )
    await log_event(context, chat_id, "🟣", title, user, uid, {"ban": "banned", "unban": "unbanned", "mute": "muted", "unmute": "unmuted",
                                                   "promote": "promoted", "demote": "demoted", "kick": "kicked"}[action],
                    "Done from the bot owner's private panel")


async def ochat_command(update, context):
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if not msg or not chat or not user:
        return
    if not _chat_is_owner(user.id):
        await fx_reply(msg, "❌ Only the bot owner can use this command.")
        return
    if chat.type != "private":
        await fx_reply(msg, "❌ Use /ochat in the bot's private chat.")
        return
    context.user_data.pop("oc_title", None)
    total, markup = _oc_list_keyboard(0)
    if not total:
        await fx_reply(msg, "❌ No chats found yet. A chat is listed after the bot sees a message or event in it.")
        return
    await fx_reply(msg, "Choose a chat\nChats: %d\nTap a chat to use the bot as your own ID there." % total, reply_markup=markup)


async def _oc_show_panel(query, bot, chat_id, page, extra=None):
    known = {cid: (title, ctype) for cid, title, ctype in _oinfo_chats()}
    title, chat_type = known.get(chat_id, (str(chat_id), "supergroup"))
    text = await _oc_panel_text(bot, chat_id, title, chat_type, extra)
    try:
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=_oc_panel_keyboard(chat_id, page))
    except BadRequest as exc:
        if "not modified" not in str(exc).lower():
            log.warning("/ochat panel could not update: %s", exc)


async def ochat_callback(update, context):
    query = update.callback_query
    if not query or not query.data:
        return
    user = query.from_user
    if not user or not _chat_is_owner(user.id):
        await query.answer("Only the bot owner can use this.", show_alert=True)
        return
    parts = query.data.split(":")
    try:
        act, chat_id, page = parts[1], int(parts[2]), int(parts[3])
    except (IndexError, ValueError):
        await query.answer("Unknown button.")
        return
    bot = context.bot
    known = {cid: (title, ctype) for cid, title, ctype in _oinfo_chats()}
    chat_type = known.get(chat_id, ("", "supergroup"))[1]

    try:
        if act == "page":
            total, markup = _oc_list_keyboard(page)
            await query.answer()
            if markup is not None:
                try:
                    await query.edit_message_reply_markup(reply_markup=markup)
                except BadRequest:
                    pass
            return
        if act == "back":
            total, markup = _oc_list_keyboard(page)
            await query.answer()
            await query.edit_message_text(
                fx_format("Choose a chat\nChats: %d\nTap a chat to use the bot as your own ID there." % total, "HTML"),
                parse_mode="HTML", reply_markup=markup,
            )
            return
        if chat_id not in known:
            await query.answer("That chat is not in the list any more.", show_alert=True)
            return

        extra = None
        if act in ("pick", "ref"):
            context.user_data.pop("oc_other", None)
            await query.answer()
        elif act == "pro":
            bm = await bot.get_chat_member(chat_id, bot.id)
            if not getattr(bm, "can_promote_members", False):
                await query.answer("The bot needs the 'Add new admins' power in that chat first.", show_alert=True)
                return
            kwargs = {attr: bool(getattr(bm, attr, False)) for attr in _OC_RIGHTS}
            if chat_type == "channel":
                kwargs["can_post_messages"] = bool(getattr(bm, "can_post_messages", False))
                kwargs["can_edit_messages"] = bool(getattr(bm, "can_edit_messages", False))
            await bot.promote_chat_member(chat_id, user.id, is_anonymous=False, **kwargs)
            await query.answer("✅ You are an admin now (with every power the bot has).", show_alert=True)
        elif act == "dem":
            kwargs = {attr: False for attr in _OC_RIGHTS}
            if chat_type == "channel":
                kwargs["can_post_messages"] = False
                kwargs["can_edit_messages"] = False
            await bot.promote_chat_member(chat_id, user.id, **kwargs)
            await query.answer("✅ You are not an admin any more.", show_alert=True)
        elif act == "unm":
            await bot.restrict_chat_member(chat_id, user.id, _oc_full_permissions())
            await query.answer("✅ You can send messages again.", show_alert=True)
        elif act == "unb":
            await bot.unban_chat_member(chat_id, user.id, only_if_banned=True)
            await query.answer("✅ Unbanned. Use the invite link to join again.", show_alert=True)
        elif act == "lnk":
            link = await _oinfo_get_link(bot, chat_id)
            await query.answer()
            extra = ["Link: %s" % link]
        elif act == "opn":
            await bot.set_chat_permissions(chat_id, _oc_full_permissions())
            await query.answer("✅ Chat opened for everyone.", show_alert=True)
        elif act == "cls":
            await bot.set_chat_permissions(chat_id, ChatPermissions(can_send_messages=False))
            await query.answer("✅ Chat closed. Admins can still write.", show_alert=True)
        elif act == "adm":
            admins = await bot.get_chat_administrators(chat_id)
            await query.answer()
            names = []
            for member in admins[:25]:
                u = member.user
                label = ("@" + u.username) if u.username else (u.full_name or str(u.id))
                names.append("• %s%s" % (_html.escape(label, quote=False), " 👑" if _oc_status(member).endswith(("creator", "owner")) else ""))
            extra = ["Admins: %d" % len(admins)] + names
        elif act == "oth":
            context.user_data.pop("oc_other", None)
            await query.answer()
            await query.edit_message_text(
                fx_format("👤 Other user\nChoose what to do, then send me their @username or ID.\n"
                          "They do not need to be in this bot's chat. You do not need to be in the group either.", "HTML"),
                parse_mode="HTML", reply_markup=_oc_other_keyboard(chat_id, page),
            )
            return
        elif act in _OC_OTHER:
            context.user_data.pop("chat_target", None)
            context.user_data.pop("oc_title", None)
            context.user_data["oc_other"] = (act, chat_id, page)
            await query.answer()
            cancel = InlineKeyboardMarkup([[InlineKeyboardButton("✖ Cancel", callback_data="oc:oth:%d:%d" % (chat_id, page))]])
            await query.edit_message_text(
                fx_format("%s\nSend the @username or numeric ID of the person now.\n"
                          "You can also forward one of their messages." % _OC_OTHER[act][1], "HTML"),
                parse_mode="HTML", reply_markup=cancel,
            )
            return
        elif act in ("inv", "ilk"):
            target_uid = page          # the last number of these two buttons is the user's ID
            oc_preapprove(chat_id, target_uid)
            link = await _oc_fresh_invite(bot, chat_id)
            if act == "ilk":
                await query.answer()
                await query.message.reply_text(
                    fx_format("🔗 Invite link (24 hours)\n%s\nThat person's join request is accepted automatically." % link, "HTML"), parse_mode="HTML",
                )
                return
            try:
                title = dict((cid, t) for cid, t, _c in _oinfo_chats()).get(chat_id, "the group")
                await bot.send_message(
                    target_uid,
                    fx_format("📨 You can join %s again\nTap the link: %s" % (_chat_title_html(title), link), "HTML"),
                    parse_mode="HTML", disable_web_page_preview=True,
                )
                await query.answer("✅ Invite sent to that user.", show_alert=True)
            except TelegramError:
                await query.answer("The user has not started this bot, so I cannot message them. Use 'Get invite link' and send it yourself.", show_alert=True)
            return
        elif act == "ttl":
            context.user_data.pop("chat_target", None)
            context.user_data["oc_title"] = chat_id
            await query.answer()
            cancel = InlineKeyboardMarkup([[InlineKeyboardButton("✖ Cancel", callback_data="oc:ref:%d:%d" % (chat_id, page))]])
            await query.edit_message_text(
                fx_format("🏷 Admin title\nSend the title now (up to 16 characters).\nWorks when you are an admin promoted by this bot.", "HTML"),
                parse_mode="HTML", reply_markup=cancel,
            )
            return
        elif act == "snd":
            context.user_data.pop("oc_title", None)
            context.user_data["chat_target"] = chat_id
            await query.answer()
            cancel = InlineKeyboardMarkup([[InlineKeyboardButton("✖ Cancel", callback_data="chatcancel:0")]])
            await query.edit_message_text(
                fx_format("✉ Send message\nNow send the message you want posted there.", "HTML"),
                parse_mode="HTML", reply_markup=cancel,
            )
            return
        else:
            await query.answer("Unknown button.")
            return
        if act == "ref":
            context.user_data.pop("oc_title", None)
        await _oc_show_panel(query, bot, chat_id, page, extra)
    except TelegramError as exc:
        log.warning("/ochat action %s failed in %s: %s", act, chat_id, exc)
        try:
            await query.answer("❌ " + str(exc)[:180], show_alert=True)
        except TelegramError:
            pass
