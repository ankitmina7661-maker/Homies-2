# Homies Management Bot - notes filters part.
# Loaded automatically by main.py - do not run this file directly.
# ==================================================
# FILTERS / SAVED NOTES
# ==================================================

FILTER_TRIGGER_MAX_LEN = 100
FILTERS_PER_PAGE = 30
OPEN_QUOTES = "\"\u201c\u201e\u00ab"
CLOSE_QUOTES = "\"\u201d\u201c\u00bb"


def normalize_trigger(text):
    """Unicode-safe, case-insensitive key: NFC + lower() + collapsed whitespace.

    lower() leaves Devanagari/Hindi untouched; NFC makes visually identical
    strings compare equal.
    """
    text = unicodedata.normalize("NFC", text or "")
    return " ".join(text.lower().split())


def command_arguments_text(msg):
    """Raw text after the command (keeps the user's spacing/newlines in the reply)."""
    text = msg.text or ""
    for ent in (getattr(msg, "entities", None) or ()):
        if ent.type == "bot_command" and ent.offset == 0:
            return text[ent.length:].strip()
    parts = text.split(None, 1)
    return parts[1].strip() if len(parts) > 1 else ""


def text_or_reply(msg):
    """Text typed after the command; when nothing is typed, the text of the replied-to message."""
    typed = command_arguments_text(msg)
    if typed:
        return typed
    replied = getattr(msg, "reply_to_message", None)
    if replied is not None:
        return (replied.text or replied.caption or "").strip()
    return ""


def split_trigger(args_text):
    """Return (trigger, rest, quoted). Raises ValueError when a quote is never closed."""
    args_text = args_text.strip()
    if not args_text:
        return "", "", False
    if args_text[0] in OPEN_QUOTES:
        end_index = -1
        for i in range(1, len(args_text)):
            if args_text[i] in CLOSE_QUOTES:
                end_index = i
                break
        if end_index == -1:
            raise ValueError("unclosed quote")
        return args_text[1:end_index].strip(), args_text[end_index + 1:].strip(), True
    parts = args_text.split(None, 1)
    return parts[0], (parts[1].strip() if len(parts) > 1 else ""), False


FILTER_ADD_USAGE = (
    "Usage:\n"
    "/filter <trigger> <reply>\n"
    "/filter \"multi word trigger\" <reply>\n"
    "or reply to a message/media with /filter <trigger>"
)


def extract_reply_payload(replied):
    reply_type, file_id, caption, reply_text = "text", "", "", (replied.text or "")
    if replied.sticker:
        reply_type, file_id = "sticker", replied.sticker.file_id
    elif replied.photo:
        reply_type, file_id, caption = "photo", replied.photo[-1].file_id, (replied.caption or "")
    elif replied.animation:
        reply_type, file_id, caption = "animation", replied.animation.file_id, (replied.caption or "")
    elif replied.video:
        reply_type, file_id, caption = "video", replied.video.file_id, (replied.caption or "")
    elif replied.document:
        reply_type, file_id, caption = "document", replied.document.file_id, (replied.caption or "")
    elif replied.audio:
        reply_type, file_id, caption = "audio", replied.audio.file_id, (replied.caption or "")
    elif replied.voice:
        reply_type, file_id = "voice", replied.voice.file_id
    elif replied.video_note:
        reply_type, file_id = "video_note", replied.video_note.file_id
    elif replied.caption:
        reply_type, caption = "text", replied.caption
    return reply_type, file_id, caption, reply_text


async def add_filter(update, context):
    if not await require_authorized(update, context):
        return
    msg = update.effective_message
    chat = update.effective_chat
    args_text = command_arguments_text(msg)
    if not args_text:
        await fx_reply(msg, FILTER_ADD_USAGE)
        return
    try:
        first, rest, quoted = split_trigger(args_text)
    except ValueError:
        await fx_reply(msg, "❌ Closing quote is missing.\n\n" + FILTER_ADD_USAGE)
        return

    replied = msg.reply_to_message
    if replied and not quoted:
        # Existing behaviour: when replying to a message, the whole argument is the trigger.
        first = args_text
    trigger = normalize_trigger(first)
    if not trigger:
        await fx_reply(msg, "❌ The trigger is empty.\n\n" + FILTER_ADD_USAGE)
        return
    if trigger.startswith("/"):
        await fx_reply(msg, "❌ A trigger cannot start with '/', because commands are never matched by filters.")
        return
    if len(trigger) > FILTER_TRIGGER_MAX_LEN:
        await fx_reply(msg, "❌ The trigger is too long (max %d characters)." % FILTER_TRIGGER_MAX_LEN)
        return

    if replied:
        reply_type, file_id, caption, reply_text = extract_reply_payload(replied)
        if reply_type == "text" and not reply_text and not caption:
            await fx_reply(msg, "The replied message type is not supported by filters.")
            return
    else:
        if not rest:
            await fx_reply(msg, "❌ Please provide the reply text.\n\n" + FILTER_ADD_USAGE)
            return
        reply_text = rest
        reply_type, file_id, caption = "text", "", ""

    try:
        with db() as con:
            existed = con.execute(
                "SELECT 1 FROM filters WHERE chat_id=? AND keyword=?",
                (chat.id, trigger),
            ).fetchone()
            con.execute(
                "INSERT INTO filters(chat_id, keyword, reply, reply_type, file_id, caption) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(chat_id, keyword) DO UPDATE SET reply=excluded.reply, reply_type=excluded.reply_type, file_id=excluded.file_id, caption=excluded.caption",
                (chat.id, trigger, reply_text, reply_type, file_id, caption),
            )
    except sqlite3.Error:
        log.exception("Could not save filter")
        await fx_reply(msg, "❌ Could not save the filter (database error).")
        return
    verb = "updated" if existed else "saved"
    await fx_reply(msg, "Filter '%s' %s successfully." % (trigger, verb))
    await log_event(context, update.effective_chat.id, "🟡", "Filter", update.effective_user, None,
                    "%s a filter" % verb, "Trigger : " + _html.escape(trigger, quote=False))


async def remove_filter(update, context):
    if not await require_authorized(update, context):
        return
    msg = update.effective_message
    chat = update.effective_chat
    args_text = command_arguments_text(msg)
    stop_usage = "Usage: /stop <trigger>\nMulti-word: /stop \"good morning\""
    if not args_text:
        await fx_reply(msg, stop_usage)
        return
    try:
        first, rest, quoted = split_trigger(args_text)
    except ValueError:
        await fx_reply(msg, "❌ Closing quote is missing.\n" + stop_usage)
        return
    if quoted:
        if rest:
            await fx_reply(msg, "❌ Unexpected text after the quoted trigger.\n" + stop_usage)
            return
        trigger = normalize_trigger(first)
    else:
        trigger = normalize_trigger(args_text)  # existing behaviour: whole argument is the trigger
    if not trigger:
        await fx_reply(msg, stop_usage)
        return

    try:
        with db() as con:
            rows = con.execute("SELECT keyword FROM filters WHERE chat_id=?", (chat.id,)).fetchall()
            matches = [r["keyword"] for r in rows if normalize_trigger(r["keyword"]) == trigger]
            for keyword in matches:
                con.execute("DELETE FROM filters WHERE chat_id=? AND keyword=?", (chat.id, keyword))
    except sqlite3.Error:
        log.exception("Could not remove filter")
        await fx_reply(msg, "❌ Could not remove the filter (database error).")
        return
    if matches:
        await fx_reply(msg, "✅ Filter '%s' removed." % trigger)
        await log_event(context, update.effective_chat.id, "🟡", "Filter", update.effective_user, None,
                        "removed a filter", "Trigger : " + _html.escape(trigger, quote=False))
    else:
        await fx_reply(msg, "❌ No filter named '%s' exists in this chat." % trigger)


async def stopall_filters(update, context):
    if not await require_authorized(update, context):
        return
    msg = update.effective_message
    chat = update.effective_chat
    try:
        with db() as con:
            cur = con.execute("DELETE FROM filters WHERE chat_id=?", (chat.id,))
            count = cur.rowcount
    except sqlite3.Error:
        log.exception("Could not remove all filters")
        await fx_reply(msg, "❌ Could not remove the filters (database error).")
        return
    if count:
        await fx_reply(msg, "✅ Removed all %d filter(s) of this chat." % count)
        await log_event(context, chat.id, "🟡", "Filters", update.effective_user, None,
                        "removed all filters", "Count : %d" % count)
    else:
        await fx_reply(msg, "There are no filters in this chat.")


def build_filters_page(chat_id, page):
    with db() as con:
        rows = con.execute(
            "SELECT keyword FROM filters WHERE chat_id=? ORDER BY keyword",
            (chat_id,),
        ).fetchall()
    total = len(rows)
    if total == 0:
        return "No filters have been saved in this chat.", None
    pages = (total + FILTERS_PER_PAGE - 1) // FILTERS_PER_PAGE
    page = min(max(page, 0), pages - 1)
    chunk = rows[page * FILTERS_PER_PAGE:(page + 1) * FILTERS_PER_PAGE]
    header = "📋 Filters in this chat — total: %d" % total
    if pages > 1:
        header += " (page %d/%d)" % (page + 1, pages)
    text = header + "\n\n" + "\n".join("• <code>" + _html.escape(r["keyword"]) + "</code>" for r in chunk)
    keyboard = None
    if pages > 1:
        buttons = []
        if page > 0:
            buttons.append(InlineKeyboardButton("⬅️ Prev", callback_data="flt:%d" % (page - 1)))
        if page < pages - 1:
            buttons.append(InlineKeyboardButton("Next ➡️", callback_data="flt:%d" % (page + 1)))
        keyboard = InlineKeyboardMarkup([buttons])
    return text, keyboard


async def filters_list(update, context):
    try:
        text, keyboard = build_filters_page(update.effective_chat.id, 0)
    except sqlite3.Error:
        log.exception("Could not list filters")
        await fx_reply(update.effective_message, "❌ Could not read the filters (database error).")
        return
    await fx_reply(update.effective_message, text, parse_mode="HTML", reply_markup=keyboard)


async def filters_page_callback(update, context):
    query = update.callback_query
    if not query or not query.message:
        return
    try:
        page = int((query.data or "").split(":", 1)[1])
    except (IndexError, ValueError):
        await query.answer()
        return
    try:
        text, keyboard = build_filters_page(query.message.chat_id, page)
        await query.answer()
        await query.edit_message_text(fx_format(text, "HTML"), parse_mode="HTML", reply_markup=keyboard)
    except (TelegramError, sqlite3.Error) as exc:
        log.warning("Filter page update failed: %s", exc)


async def send_filter_reply(context, chat_id, msg, row):
    kind = row["reply_type"] or "text"
    try:
        if kind == "sticker":
            await context.bot.send_sticker(chat_id, row["file_id"], reply_to_message_id=msg.message_id)
        elif kind == "photo":
            await context.bot.send_photo(chat_id, row["file_id"], caption=row["caption"] or None, reply_to_message_id=msg.message_id)
        elif kind == "animation":
            await context.bot.send_animation(chat_id, row["file_id"], caption=row["caption"] or None, reply_to_message_id=msg.message_id)
        elif kind == "video":
            await context.bot.send_video(chat_id, row["file_id"], caption=row["caption"] or None, reply_to_message_id=msg.message_id)
        elif kind == "document":
            await context.bot.send_document(chat_id, row["file_id"], caption=row["caption"] or None, reply_to_message_id=msg.message_id)
        elif kind == "audio":
            await context.bot.send_audio(chat_id, row["file_id"], caption=row["caption"] or None, reply_to_message_id=msg.message_id)
        elif kind == "voice":
            await context.bot.send_voice(chat_id, row["file_id"], reply_to_message_id=msg.message_id)
        elif kind == "video_note":
            await context.bot.send_video_note(chat_id, row["file_id"], reply_to_message_id=msg.message_id)
        else:
            await msg.reply_text(row["reply"] or row["caption"])
    except TelegramError as exc:
        log.warning("Filter response failed: %s", exc)


async def reply_to_filter(update, context):
    """Send the saved reply when the whole message equals a trigger (case-insensitive)."""
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if not msg or not chat or chat.type == "private":
        return
    if user and user.id == context.bot.id:
        return  # never react to the bot's own messages
    wanted = normalize_trigger(msg.text or msg.caption or "")
    if not wanted:
        return
    try:
        with db() as con:
            rows = con.execute(
                "SELECT keyword, reply, reply_type, file_id, caption FROM filters WHERE chat_id=?",
                (chat.id,),
            ).fetchall()
    except sqlite3.Error:
        log.exception("Could not read filters")
        return
    for row in rows:
        if normalize_trigger(row["keyword"]) == wanted:
            await send_filter_reply(context, chat.id, msg, row)
            return


# ==================================================
# CAPTCHA ON / OFF
# ==================================================

def captcha_enabled(chat_id):
    # Default is ON so that groups keep the behaviour they had before this setting existed.
    return get_setting(chat_id, "captcha", "1") != "0"


async def captcha_command(update, context):
    msg = update.effective_message
    chat = update.effective_chat
    if chat.type == "private":
        await fx_reply(msg, "This command only works in groups.")
        return
    if not await require_authorized(update, context):
        return
    arg = (context.args[0].lower() if context.args else "")
    if arg not in ("on", "off"):
        status = "ON" if captcha_enabled(chat.id) else "OFF"
        await fx_reply(msg, "Captcha is currently %s.\nUsage: /captcha on | /captcha off" % status)
        return
    try:
        set_setting(chat.id, "captcha", "1" if arg == "on" else "0")
    except sqlite3.Error:
        log.exception("Could not save captcha setting")
        await fx_reply(msg, "❌ Could not save the captcha setting (database error).")
        return
    if arg == "on":
        await fx_reply(msg, "✅ Captcha is now ON. New members will get the verification button.")
    else:
        await fx_reply(msg, "✅ Captcha is now OFF. New members will not be asked to verify.")
    await log_event(context, chat.id, "🟠", "Captcha", update.effective_user, None, "turned captcha %s" % arg.upper())


async def save_note(update, context):
    if not await require_admin(update, context):
        return
    msg = update.effective_message
    name = ""
    content = ""

    if msg.reply_to_message and context.args:
        name = context.args[0].lower()
        replied = msg.reply_to_message
        content = replied.text or replied.caption or ""
    elif len(context.args) >= 2:
        name = context.args[0].lower()
        content = " ".join(context.args[1:])
    else:
        await fx_reply(msg, 
            "Usage: /save name content, or reply to a message with /save name."
        )
        return

    if not content:
        await fx_reply(msg, "❌ This message does not contain supported content to save.")
        return

    with db() as con:
        con.execute(
            "INSERT INTO notes(chat_id, name, content) VALUES (?, ?, ?) "
            "ON CONFLICT(chat_id, name) DO UPDATE SET content=excluded.content",
            (update.effective_chat.id, name, content),
        )
    await fx_reply(msg, f"✅ Note '{name}' saved.")
    await log_event(context, update.effective_chat.id, "🟤", "Note", update.effective_user, None,
                    "saved a note", "Note : " + _html.escape(name, quote=False))


async def get_note(update, context):
    if not context.args:
        await fx_reply(update.effective_message, "Usage: /get name")
        return
    name = context.args[0].lower()
    with db() as con:
        row = con.execute(
            "SELECT content FROM notes WHERE chat_id=? AND name=?",
            (update.effective_chat.id, name),
        ).fetchone()
    if row:
        await update.effective_message.reply_text(
            fx_frame("🟤", sc("Note") + " : " + _html.escape(name), _html.escape(row["content"])),
            parse_mode="HTML",
        )
    else:
        await fx_reply(update.effective_message, "❌ Note not found.")


async def notes_list(update, context):
    with db() as con:
        rows = con.execute(
            "SELECT name FROM notes WHERE chat_id=? ORDER BY name",
            (update.effective_chat.id,),
        ).fetchall()
    text = "\n".join("• <code>" + _html.escape(row["name"]) + "</code>" for row in rows) or "No notes have been saved."
    await fx_reply(update.effective_message, "🗒 Notes:\n" + text, parse_mode="HTML")


# ==================================================
# REPORTS / LOGGING / SETTINGS
# ==================================================

async def report(update, context):
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if chat.type == "private":
        await fx_reply(msg, "Use this command in a group.")
        return

    log_chat = get_setting(chat.id, "log_chat", "")
    report_text = (
        f"🚨 <b>Report</b>\n"
        f"Group: {_html.escape(str(chat.title or chat.id))}\n"
        f"Reporter: {user_link(user.id, user.full_name)}\n"
    )
    if msg.reply_to_message and msg.reply_to_message.from_user:
        target = msg.reply_to_message.from_user
        report_text += f"Reported: {user_link(target.id, target.full_name)}\n"
    report_text += "Details: " + _html.escape(" ".join(context.args) or "No details")
    report_text = fx_format(report_text, "HTML")

    if log_chat:
        try:
            await context.bot.send_message(
                int(log_chat), report_text, parse_mode="HTML"
            )
            await fx_reply(msg, "✅ Report sent to the administrators.")
            return
        except (TelegramError, ValueError):
            pass

    try:
        admins = await context.bot.get_chat_administrators(chat.id)
        for admin in admins:
            if not admin.user.is_bot:
                try:
                    await context.bot.send_message(
                        admin.user.id, report_text, parse_mode="HTML"
                    )
                except TelegramError:
                    pass
        await fx_reply(msg, "✅ Tried to send the report to the administrators.")
    except TelegramError:
        await fx_reply(msg, "❌ Could not send the report. Configure the admin log chat.")


async def setlog(update, context):
    """/setlog CHAT_ID | @channelname | here | test | off
    You can also reply to a message forwarded from your log channel with /setlog.
    Every action is logged there as '@admin [id] banned @user [id]'."""
    if not await require_admin(update, context):
        return
    msg = update.effective_message
    chat = update.effective_chat
    arg = context.args[0].strip() if context.args else ""
    current = get_setting(chat.id, "log_chat", "")

    if arg.lower() in ("off", "remove", "stop", "clear"):
        if current:
            await log_event(context, chat.id, "🔵", "Logging", update.effective_user, None, "turned logging OFF")
        set_setting(chat.id, "log_chat", "")
        await fx_reply(msg, "✅ Logging turned off.")
        return

    if arg.lower() == "test":
        if not current:
            await fx_reply(msg, "❌ No log chat is set yet. Use /setlog CHAT_ID first.")
            return
        await log_event(context, chat.id, "🔵", "Test", update.effective_user, update.effective_user,
                        "sent a test log for", "This is how every log looks.")
        await fx_reply(msg, "✅ Test log sent to <code>%s</code>." % current, parse_mode="HTML")
        return

    value = None
    try:
        if not arg and msg.reply_to_message:
            # Reply to a message that came from (or was forwarded from) the log channel.
            replied = msg.reply_to_message
            origin_chat, _origin_user = _id_origin(replied)
            source = origin_chat or getattr(replied, "sender_chat", None)
            if source is not None and source.id != chat.id:
                value = source.id
        if value is None and not arg:
            if current:
                await fx_reply(
                    msg,
                    "Log chat : <code>%s</code>\n"
                    "• /setlog test - send a test log\n• /setlog CHAT_ID - change it\n• /setlog off - stop logging" % current,
                    parse_mode="HTML",
                )
            else:
                await fx_reply(
                    msg,
                    "Usage: /setlog CHAT_ID\n"
                    "• /setlog @channelusername\n"
                    "• /setlog here - log in this chat\n"
                    "• reply to a message forwarded from your log channel with /setlog\n"
                    "• /setlog test - send a test log\n"
                    "• /setlog off - stop logging\n"
                    "Add the bot as admin in the log chat first.\n"
                    "Logged: ban, unban, kick, mute, unmute, warn, promote, demote, purge, pin, locks, blacklist, "
                    "filters, notes, captcha, joins, leaves, join requests, settings and every automatic action of the bot. "
                    "Every log shows @username [id].",
                )
            return
        if value is None:
            if arg.lower() == "here":
                value = chat.id
            elif arg.startswith("@"):
                value = (await context.bot.get_chat(arg)).id
            else:
                value = int(arg)
    except (ValueError, TelegramError):
        await fx_reply(msg, "The chat ID must be numeric (or use @channelusername / here).")
        return
    try:
        await context.bot.send_message(
            value,
            fx_format("✅ Log chat connected\nActions of %s will be logged here." % _html.escape(chat.title or str(chat.id), quote=False), "HTML"),
            parse_mode="HTML",
        )
    except TelegramError as exc:
        await fx_reply(msg, f"❌ I could not send a message to that chat: {exc}\nAdd the bot there as admin and try again.")
        return
    set_setting(chat.id, "log_chat", str(value))
    await fx_reply(msg, f"✅ Log chat set: <code>{value}</code>\nSend /setlog test to see a sample log.", parse_mode="HTML")


async def logs(update, context):
    if not await require_admin(update, context):
        return
    value = get_setting(update.effective_chat.id, "log_chat", "")
    if not value:
        await fx_reply(update.effective_message, "Log chat ID: Not set\nUse /setlog CHAT_ID")
        return
    title = ""
    try:
        title = (await context.bot.get_chat(int(value))).title or ""
    except (TelegramError, ValueError):
        pass
    await fx_reply(
        update.effective_message,
        f"Log chat ID: <code>{value}</code>\nName: {_html.escape(title or 'unknown (is the bot still there?)', quote=False)}",
        parse_mode="HTML",
    )


async def settings(update, context):
    chat_id = update.effective_chat.id
    lines = ["⚙️ <b>Group Settings</b>"]
    for name in ("antilink", "flood"):
        lines.append(f"{name}: {get_setting(chat_id, name, '0')}")
    for name, key in LOCK_TYPES.items():
        lines.append(f"{name} lock: {get_setting(chat_id, key, '0')}")
    lines.append("captcha: " + ("on" if captcha_enabled(chat_id) else "off"))
    await fx_reply(update.effective_message, 
        "\n".join(lines), parse_mode="HTML"
    )


# ==================================================
# WELCOME / GOODBYE / CAPTCHA BUTTON
# ==================================================

_WELCOMED = {}  # (chat_id, user_id) -> time of the last welcome, so one join is never welcomed twice


def _welcome_first_time(chat_id, user_id):
    now = time.monotonic()
    for key in [k for k, t in _WELCOMED.items() if now - t > 120]:
        _WELCOMED.pop(key, None)
    if (chat_id, user_id) in _WELCOMED:
        return False
    _WELCOMED[(chat_id, user_id)] = now
    return True


async def welcome_user(context, chat, user, msg=None):
    chat_id = chat.id
    if user.is_bot and user.id == context.bot.id:
        return
    if not _welcome_first_time(chat_id, user.id):
        return
    await log_event(context, chat_id, "🟢", "Joined", user, None, "joined the group")

    keyboard = None
    if captcha_enabled(chat_id):
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton(
                "✅ I'm not a bot",
                callback_data=f"captcha:{chat_id}:{user.id}",
            )
        ]])

    if not welcome_enabled(chat_id):
        # Welcome is off, but the verification button (if /captcha is on) still needs a message.
        if keyboard is not None:
            await send_welcome(context, msg, chat_id, None, welcome_verify_text(user), keyboard)
        return

    caption = welcome_caption(user, chat.title)
    photo = None
    if not welcome_is_crowded(chat_id):
        photo = await build_welcome_photo(context, user)
    await send_welcome(context, msg, chat_id, photo, caption, keyboard)


async def new_members(update, context):
    msg = update.effective_message
    chat = update.effective_chat
    for user in msg.new_chat_members:
        await welcome_user(context, chat, user, msg)


async def welcome_on_join(update, context):
    """Backup for groups where Telegram sends no 'joined' service message (big groups, invite links, join requests)."""
    member = update.chat_member
    if not member:
        return
    old = member.old_chat_member
    new = member.new_chat_member
    if old.status in ("left", "kicked") and new.status in ("member", "restricted") and getattr(new, "is_member", True):
        await welcome_user(context, update.effective_chat, new.user)


async def left_member(update, context):
    member = update.chat_member
    if not member:
        return

    old = member.old_chat_member
    new = member.new_chat_member
    if old.status in ("member", "restricted") and new.status in ("left", "kicked"):
        user = new.user
        if new.status == "kicked":
            banner = None
            sender = member.from_user
            if sender and not sender.is_bot and sender.id != user.id:
                banner = sender
            else:
                banner = take_ban_actor(update.effective_chat.id, user.id)
            if banner is not None:
                try:
                    await context.bot.send_message(
                        update.effective_chat.id,
                        fx_format(f"🔨 {user_tag(banner)} banned {user_tag(user)}", "HTML"),
                        parse_mode="HTML",
                    )
                except TelegramError:
                    pass
                return
        await log_event(context, update.effective_chat.id, "🟠", "Left", user, None, "left the group")
        text = get_setting(
            update.effective_chat.id,
            "goodbye",
            "👋 {name} left the group.",
        )
        text = text.replace("{name}", user.full_name)
        text = text.replace("{chat}", update.effective_chat.title or "the group")
        try:
            await context.bot.send_message(update.effective_chat.id, text)
        except TelegramError:
            pass


async def captcha_callback(update, context):
    query = update.callback_query
    if not query:
        return
    data = query.data or ""
    parts = data.split(":")
    if len(parts) != 3 or parts[0] != "captcha":
        return

    try:
        chat_id = int(parts[1])
        user_id = int(parts[2])
    except ValueError:
        await query.answer()
        return

    if not query.from_user or query.from_user.id != user_id:
        await query.answer("This button is only for the new member.", show_alert=True)
        return

    await query.answer("Verification complete!")
    await log_event(context, chat_id, "🟢", "Verified", query.from_user, None, "passed the captcha")
    try:
        await query.edit_message_reply_markup(reply_markup=None)
        await fx_reply(query.message, 
            f"✅ Welcome {user_link(user_id, query.from_user.full_name)}!",
            parse_mode="HTML",
        )
    except TelegramError:
        pass


# ==================================================
# MESSAGE FILTERS / MODERATION
# ==================================================

URL_RE = re.compile(
    r"(?i)(https?://\S+|www\.\S+|t\.me/\S+|telegram\.me/\S+)"
)


async def moderate_message(update, context):
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user

    if not msg or not chat or not user or chat.type == "private":
        return

    # Abusive words are removed for everyone, admins included.
    if await abuse_filter(update, context):
        return

    # Group admins are exempt from the other moderation rules, but custom filters still answer them.
    if await is_admin(update, context):
        await reply_to_filter(update, context)
        return

    # Approved users skip the blacklist, link, lock and flood rules (abusive words are still removed above).
    if is_approved(chat.id, user.id):
        await reply_to_filter(update, context)
        return

    text = msg.text or msg.caption or ""
    lower_text = text.lower()

    # Blacklisted words.
    with db() as con:
        bad_words = con.execute(
            "SELECT word FROM blacklist WHERE chat_id=?",
            (chat.id,),
        ).fetchall()

    for row in bad_words:
        word = row["word"].lower()
        if word and word in lower_text:
            await safe_delete(context, chat.id, msg.message_id)
            await log_event(context, chat.id, "🔴", "Message deleted", "bot", user, "deleted a message of", "Reason : blacklisted word")
            return

    # Anti-link / link lock.
    link_locked = get_setting(chat.id, "lock_links", "0") == "1"
    anti_link = get_setting(chat.id, "antilink", "0") == "1"

    if (link_locked or anti_link) and URL_RE.search(text):
        # Channel links are allowed; other links are removed. When antilink is enabled, mute the sender.
        channel_link = bool(re.search(r"(?i)(?:https?://)?t\.me/(?:s/[A-Za-z0-9_]+|[A-Za-z0-9_]+/\d+)(?:[?][^\s]*)?", text))
        if channel_link:
            pass
        else:
            await safe_delete(context, chat.id, msg.message_id)
            if anti_link:
                try:
                    await context.bot.restrict_chat_member(chat.id, user.id, ChatPermissions(can_send_messages=False), until_date=datetime.now(timezone.utc) + timedelta(minutes=10))
                    await context.bot.send_message(chat.id, fx_format("🔇 A member was muted for posting a prohibited link."), parse_mode="HTML")
                    await log_event(context, chat.id, "🟠", "Muted", "bot", user, "muted", "Reason : prohibited link (10 min)")
                except TelegramError as exc:
                    log.warning("Anti-link mute failed: %s", exc)
            return

    # Media, stickers, GIFs and forwards.
    if get_setting(chat.id, "lock_media", "0") == "1":
        if any([
            msg.photo, msg.video, msg.document, msg.audio,
            msg.voice, msg.video_note,
        ]):
            await safe_delete(context, chat.id, msg.message_id)
            return

    if get_setting(chat.id, "lock_stickers", "0") == "1" and msg.sticker:
        await safe_delete(context, chat.id, msg.message_id)
        return

    if get_setting(chat.id, "lock_gifs", "0") == "1" and msg.animation:
        await safe_delete(context, chat.id, msg.message_id)
        return

    if get_setting(chat.id, "lock_forwards", "0") == "1":
        if getattr(msg, "forward_origin", None):
            await safe_delete(context, chat.id, msg.message_id)
            return

    # Flood protection.
    if get_setting(chat.id, "flood", "0") == "1":
        key = (chat.id, user.id)
        now = time.monotonic()
        q = user_messages[key]
        q.append(now)
        while q and now - q[0] > FLOOD_SECONDS:
            q.popleft()

        if len(q) > FLOOD_LIMIT and key not in flood_locks:
            flood_locks.add(key)
            try:
                await context.bot.restrict_chat_member(
                    chat.id,
                    user.id,
                    ChatPermissions(can_send_messages=False),
                    until_date=datetime.now(timezone.utc) + timedelta(minutes=1),
                )
                await fx_reply(msg, 
                    f"🚫 {user_link(user.id, user.full_name)} was muted for 1 minute for flooding.",
                    parse_mode="HTML",
                )
                await log_event(context, chat.id, "🟠", "Muted", "bot", user, "muted", "Reason : flooding (1 min)")
            except TelegramError:
                pass
            finally:
                q.clear()
                flood_locks.discard(key)
            return

    # Saved keyword filters (text or media replies).
    await reply_to_filter(update, context)


# ==================================================
# ERROR HANDLER
# ==================================================

async def error_handler(update, context):
    error = context.error
    if isinstance(error, Forbidden):
        log.warning("Telegram permission error: %s", error)
    else:
        log.exception("Unhandled bot error", exc_info=error)




