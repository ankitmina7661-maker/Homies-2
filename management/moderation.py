# Homies Management Bot - moderation part.
# Loaded automatically by main.py - do not run this file directly.
# ==================================================
# BASIC COMMANDS
# ==================================================

# --------------------------------------------------
# Custom /start message (set with /setstart)
# --------------------------------------------------

def startmsg_load():
    """Return the saved /start message as a dict, or None if nothing is saved."""
    try:
        with db() as con:
            con.execute("CREATE TABLE IF NOT EXISTS start_message(id INTEGER PRIMARY KEY, data TEXT)")
            row = con.execute("SELECT data FROM start_message WHERE id=1").fetchone()
        if row and row[0]:
            data = json.loads(row[0])
            if isinstance(data, dict) and data.get("type"):
                return data
    except Exception:
        logging.exception("start message load failed")
    return None


def startmsg_save(data):
    with db() as con:
        con.execute("CREATE TABLE IF NOT EXISTS start_message(id INTEGER PRIMARY KEY, data TEXT)")
        con.execute(
            "INSERT OR REPLACE INTO start_message(id, data) VALUES (1, ?)",
            (json.dumps(data),),
        )


def startmsg_from_message(reply):
    """Turn the replied message into something that can be saved (None if unsupported)."""
    if reply.photo:
        return {"type": "photo", "file_id": reply.photo[-1].file_id, "text": reply.caption_html or ""}
    if reply.animation:
        return {"type": "animation", "file_id": reply.animation.file_id, "text": reply.caption_html or ""}
    if reply.video:
        return {"type": "video", "file_id": reply.video.file_id, "text": reply.caption_html or ""}
    if reply.document:
        return {"type": "document", "file_id": reply.document.file_id, "text": reply.caption_html or ""}
    if reply.sticker:
        return {"type": "sticker", "file_id": reply.sticker.file_id, "text": ""}
    if reply.text:
        return {"type": "text", "file_id": "", "text": reply.text_html}
    return None


async def startmsg_send(bot, chat_id, data, reply_markup=None):
    """Send the message saved with /setstart (with the menu buttons under it)."""
    kind = data.get("type")
    file_id = data.get("file_id")
    text = data.get("text") or ""
    if kind == "text":
        await bot.send_message(chat_id, text or "-", parse_mode="HTML", reply_markup=reply_markup)
    elif kind == "photo":
        await bot.send_photo(chat_id, file_id, caption=text or None, parse_mode="HTML", reply_markup=reply_markup)
    elif kind == "animation":
        await bot.send_animation(chat_id, file_id, caption=text or None, parse_mode="HTML", reply_markup=reply_markup)
    elif kind == "video":
        await bot.send_video(chat_id, file_id, caption=text or None, parse_mode="HTML", reply_markup=reply_markup)
    elif kind == "document":
        await bot.send_document(chat_id, file_id, caption=text or None, parse_mode="HTML", reply_markup=reply_markup)
    elif kind == "sticker":
        await bot.send_sticker(chat_id, file_id, reply_markup=reply_markup)
    else:
        raise ValueError("unknown start message type")


# --------------------------------------------------
# /start and /help: picture + coloured buttons (Help menu with pages)
# --------------------------------------------------

_MENU_PHOTO_IDS = {}      # picture file name -> Telegram file_id (after the first upload)
_BTN_STYLE_OK = [True]    # coloured (green) buttons; switched off automatically if Telegram rejects them


def _cap(label):
    """'Add to Group' -> 'Aᴅᴅ ᴛᴏ Gʀᴏᴜᴘ' (first letter big, rest small caps)."""
    return " ".join((w[:1].upper() + sc(w[1:].lower())) if w else w for w in label.split(" "))


def _btn(label, data=None, url=None):
    kwargs = {}
    if _BTN_STYLE_OK[0]:
        kwargs["api_kwargs"] = {"style": "success"}
    if url:
        return InlineKeyboardButton(label, url=url, **kwargs)
    return InlineKeyboardButton(label, callback_data=data, **kwargs)


def _menu_photo(kind):
    """(file name, file_id or bytes) of the menu picture, or (None, None) if the JPG is not in the repo."""
    base = os.path.dirname(os.path.abspath(__file__))
    names = [HELP_PHOTO, START_PHOTO] if kind == "help" else [START_PHOTO]
    for name in names:
        cached = _MENU_PHOTO_IDS.get(name)
        if cached:
            return name, cached
        path = os.path.join(base, name)
        if os.path.isfile(path):
            try:
                with open(path, "rb") as fh:
                    return name, fh.read()
            except OSError:
                continue
    return None, None


def _menu_cache(name, sent):
    try:
        if name and sent is not None and getattr(sent, "photo", None):
            _MENU_PHOTO_IDS[name] = sent.photo[-1].file_id
    except Exception:
        pass


def _start_caption(user):
    bot_name = _html.escape(BOT_NAME, quote=False)
    if user is not None:
        who = '<a href="tg://user?id=%d">%s</a>' % (user.id, _html.escape(user.first_name or "friend", quote=False))
    else:
        who = "friend"
    text = (
        "<blockquote>👑 Hello — %s.\n"
        "I am <b>%s</b>. All in one group manager. The silent guardian of your realm. "
        "Where chaos fades and order reigns. Simply add me, and let the magic unfold..</blockquote>"
    ) % (who, bot_name)
    return sc_html(text)


def _start_keyboard(bot_username):
    add_url = (
        "https://t.me/%s?startgroup=true&admin=change_info+delete_messages+invite_users"
        "+restrict_members+pin_messages+promote_members+manage_video_chats" % bot_username
    )
    return InlineKeyboardMarkup([
        [_btn("🚀 " + _cap("Support"), url=SUPPORT_URL), _btn("📡 " + _cap("Help"), data="hm:help:0")],
        [_btn("⚡ " + _cap("Add to Group"), url=add_url)],
        [_btn("💻 " + _cap("Source Code"), url=SOURCE_CODE_URL)],
    ])


# (key, button title, colour dot, command lines)
HELP_SECTIONS = [
    ("mod", "Moderation", "🔴", [
        "/ban /sban /unban /kick — reply, user ID or @username",
        "/mute /tmute /unmute /tban",
        "/pin /pinloud /unpin",
        "/del — delete the replied message",
    ]),
    ("promote", "Promote", "🟣", [
        "/promote — pick the powers from a list, then promote",
        "/admin /demote /adminlist",
        "/form on|off — post and pin a form when an admin is promoted",
    ]),
    ("locks", "Locks", "🟠", [
        "/lock /unlock — lock message types",
        "/antilink on|off — delete links",
        "/flood — flood limit",
        "/settings — see the group settings",
    ]),
    ("captcha", "Captcha", "🟠", [
        "/captcha on|off — new-member verification button",
    ]),
    ("welcome", "Welcome", "🟢", [
        "/welcome on|off — premium welcome card with the new member's picture",
        "/setgoodbye — goodbye message",
    ]),
    ("filters", "Filters", "🟡", [
        "/filter /stop /stopall /filters — text and reply-based media filters",
        'Multi-word trigger: /filter "good morning" Hello!',
    ]),
    ("notes", "Notes", "🟤", [
        "/save /get /notes",
    ]),
    ("rules", "Rules", "🟣", [
        "/rules — show the group rules",
        "/setrules — set them (or reply to a message)",
    ]),
    ("warns", "Warns", "🟡", [
        "/warn /warns /resetwarns",
        "The user is banned after %d warnings" % WARN_LIMIT,
    ]),
    ("clean", "Cleaning", "🟤", [
        "/purge — reply to a message to purge from that point",
        "/mclean 1-120 — delete members' new messages (/mclean off)",
        "/aclean 1-120 — delete all new messages, admins too (/aclean off)",
    ]),
    ("night", "Night Mode", "🔵", [
        "/nightmode on|off — close the chat from 1 AM to 6 AM, open it again at 6 AM",
    ]),
    ("approve", "Approval", "🟢", [
        "/approve /free (or /unapprove) — approved users skip link, flood, lock and blacklist rules",
        "/approved /approval /unapproveall",
    ]),
    ("spam", "Anti-Spam", "🔴", [
        "/blacklist /unblacklist /blacklistlist",
        "/abuse on|off — delete abusive words (admins too)",
        "/biolink on|off — delete messages of members with a Telegram link in their bio",
        "/biocheck — show the bio the bot reads for a user",
    ]),
    ("dedit", "Edit Guard", "🔴", [
        "/dedit on|off — an edited message is deleted after 30 seconds",
        "Only a real text, caption or media edit counts. Reactions and other updates are ignored.",
    ]),
    ("join", "Join Requests", "🔵", [
        "/myid /panel /stats",
        "/design /setdm /testdm — set separately for each group by its admins",
        "/requestlogs /joinban /joinunban — bot managers only",
    ]),
    ("owner", "Owner Tools", "🟢", [
        "/broadcast — bot managers: DMs, groups and channels (or reply to a message)",
        "/chat — bot owner, in private: post a message in a group",
        "/oinfo — bot owner, in private: chats, bot powers, links",
        "/ochat — bot owner, in private: use the bot as your own ID in any group (promote, unmute, link ...) or act on anyone by @username / ID (ban, unban, mute, promote ...)",
        "/repeat word — send the word 5 times",
    ]),
    ("style", "Stickers", "🟣", [
        "/setpack link — sticker pack for command stickers (bot owner)",
        "/setemoji link — premium emoji pack (bot owner, /setemoji off to stop)",
        "/setstart — reply to a message or photo to use it as the /start message",
    ]),
    ("info", "Info & Logs", "🔵", [
        "/id — your ID and the chat ID",
        "/id @username — that user's, channel's or group's ID",
        "Reply + /id — ID of that person; for a channel message, the channel's ID",
        "/setlog CHAT_ID | @channel | here | off — log every action as @admin [id] banned @user [id]",
        "/setlog test /logs /report /settings",
        "Write @admin in a message to report it to all admins",
    ]),
    ("mplay", "Music Play", "🎵", [
        "/play — gaana ya link play karo",
        "/vplay — voice chat me video play karo",
        "/fplay — queue ke aage force play",
        "/fvplay — force video play",
        "/queue — music queue dekho",
        "/remove — queue se gaana hatao",
        "/mix — queue shuffle karo",
    ]),
    ("mctrl", "Music Control", "🎧", [
        "/skip — agla gaana",
        "/pause — gaana pause karo",
        "/resume — gaana resume karo",
        "/stop — gaana band karo",
        "/end — playback khatam karo",
        "/seek — gaane me aage jao",
        "/loop — loop on/off",
        "/autoplay — autoplay on/off",
        "/vmute — voice chat audio mute",
        "/vunmute — voice chat audio unmute",
    ]),
    ("madmin", "Music Admin", "🎛", [
        "/join — assistant ko group me bulao",
        "/link — assistant ko link se join karao",
        "/reload — admin cache refresh",
        "/auth — user ko music control do",
        "/removeauth — music control hatao",
        "/authlist — auth users ki list",
        "/msettings — music settings",
        "/vclog — voice chat log on/off",
    ]),
    ("plist", "Playlists", "📀", [
        "/cplist — playlist banao",
        "/addtoplist — playlist me gaana jodo",
        "/rmplist — playlist se gaana hatao",
        "/plistinfo — playlist ki info",
        "/myplist — meri playlists",
        "/deleteplaylist — playlist delete karo",
    ]),
    ("minfo", "Music Info", "📻", [
        "/mstart — music ka original menu",
        "/musichelp — music help",
        "/ping — bot ki speed dekho",
        "/mstats — music statistics",
        "/privacy — privacy policy",
    ]),
]
_HELP_BY_KEY = {key: (title, dot, lines) for key, title, dot, lines in HELP_SECTIONS}
_HELP_PER_PAGE = 6
HELP_PAGES = max(1, -(-len(HELP_SECTIONS) // _HELP_PER_PAGE))


def _help_page_caption(page):
    return "<blockquote>%s (%d/%d)</blockquote>" % (sc("Pick a section to see every command"), page + 1, HELP_PAGES)


def _help_page_keyboard(page):
    chunk = HELP_SECTIONS[page * _HELP_PER_PAGE:(page + 1) * _HELP_PER_PAGE]
    buttons = [_btn(_cap(title), data="hm:sec:%s:%d" % (key, page)) for key, title, _dot, _lines in chunk]
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    rows.append([
        _btn("◂ " + _cap("Previous"), data="hm:help:%d" % ((page - 1) % HELP_PAGES)),
        _btn(_cap("Next") + " ▸", data="hm:help:%d" % ((page + 1) % HELP_PAGES)),
    ])
    rows.append([_btn("🏠 " + _cap("Main Menu"), data="hm:main")])
    return InlineKeyboardMarkup(rows)


def _help_section_caption(key):
    title, dot, lines = _HELP_BY_KEY[key]
    return _help_block(dot, title, lines)


def _help_section_keyboard(page):
    return InlineKeyboardMarkup([[
        _btn("◂ " + _cap("Back"), data="hm:help:%d" % page),
        _btn("🏠 " + _cap("Main Menu"), data="hm:main"),
    ]])


async def _menu_send(bot, chat_id, kind, caption, build_markup):
    """Send a picture menu (or a text menu when the JPG is not in the repo yet)."""
    for _attempt in (1, 2):
        markup = build_markup()
        name, photo = _menu_photo(kind)
        try:
            if photo is not None:
                sent = await bot.send_photo(chat_id, photo, caption=caption, parse_mode="HTML", reply_markup=markup)
                _menu_cache(name, sent)
            else:
                await bot.send_message(chat_id, caption, parse_mode="HTML", reply_markup=markup)
            return
        except BadRequest as exc:
            if _BTN_STYLE_OK[0]:
                log.warning("Coloured buttons rejected (%s); using normal buttons.", exc)
                _BTN_STYLE_OK[0] = False
                continue
            raise


async def send_start_menu(context, chat_id, user):
    bot = context.bot
    saved = startmsg_load()      # a message saved with /setstart replaces the default picture and text
    for _attempt in (1, 2, 3):
        markup = _start_keyboard(bot.username)
        if saved:
            try:
                await startmsg_send(bot, chat_id, saved, markup)
                return
            except BadRequest as exc:
                if _BTN_STYLE_OK[0]:
                    _BTN_STYLE_OK[0] = False
                    continue
                logging.exception("custom start message failed")
                saved = None
                continue
            except Exception:
                logging.exception("custom start message failed")
                saved = None
                continue
        name, photo = _menu_photo("start")
        caption = _start_caption(user)
        try:
            if photo is not None:
                sent = await bot.send_photo(chat_id, photo, caption=caption, parse_mode="HTML", reply_markup=markup)
                _menu_cache(name, sent)
            else:
                await bot.send_message(chat_id, caption, parse_mode="HTML", reply_markup=markup)
            return
        except BadRequest as exc:
            if _BTN_STYLE_OK[0]:
                log.warning("Coloured buttons rejected (%s); using normal buttons.", exc)
                _BTN_STYLE_OK[0] = False
                continue
            raise


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if user:
        jr_save_user(user)
        if jr_is_banned(user.id):
            await fx_reply(msg, "Access to this bot has been restricted.")
            return
        try:
            bc_unmark_dead(user.id)   # the user is reachable again for /broadcast
        except Exception:
            pass
    if not chat:
        return
    await send_start_menu(context, chat.id, user)


async def help_command(update, context):
    chat = update.effective_chat
    if not chat:
        return
    await _menu_send(context.bot, chat.id, "help", _help_page_caption(0), lambda: _help_page_keyboard(0))


async def _menu_edit(query, kind, caption, build_markup, change_photo):
    msg = query.message
    is_text = getattr(msg, "text", None) is not None
    for _attempt in (1, 2):
        markup = build_markup()
        try:
            if is_text:
                await query.edit_message_text(caption, parse_mode="HTML", reply_markup=markup)
                return
            name, photo = _menu_photo(kind) if change_photo else (None, None)
            if photo is not None:
                res = await query.edit_message_media(
                    InputMediaPhoto(photo, caption=caption, parse_mode="HTML"), reply_markup=markup
                )
                _menu_cache(name, res)
            else:
                await query.edit_message_caption(caption=caption, parse_mode="HTML", reply_markup=markup)
            return
        except BadRequest as exc:
            if "not modified" in str(exc).lower():
                return
            if _BTN_STYLE_OK[0]:
                log.warning("Coloured buttons rejected (%s); using normal buttons.", exc)
                _BTN_STYLE_OK[0] = False
                continue
            log.warning("Help menu could not be edited: %s", exc)
            return


async def help_menu_callback(update, context):
    query = update.callback_query
    if not query or not query.data or not query.message:
        return
    parts = query.data.split(":")
    action = parts[1] if len(parts) > 1 else ""
    try:
        await query.answer()
    except TelegramError:
        pass
    try:
        if action == "main":
            chat_id = query.message.chat_id
            await send_start_menu(context, chat_id, query.from_user)
            try:
                await query.message.delete()
            except TelegramError:
                pass
        elif action == "help":
            page = int(parts[2]) % HELP_PAGES
            await _menu_edit(query, "help", _help_page_caption(page), lambda: _help_page_keyboard(page), True)
        elif action == "sec":
            key, page = parts[2], int(parts[3]) % HELP_PAGES
            if key in _HELP_BY_KEY:
                await _menu_edit(query, "help", _help_section_caption(key), lambda: _help_section_keyboard(page), False)
    except (ValueError, IndexError):
        pass


async def setstart_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Reply to a message or image with /setstart to make it the /start message."""
    msg = update.effective_message
    user = update.effective_user
    if not msg or not user:
        return
    if not (user.id == OWNER_ID or jr_is_bot_manager(user.id)):
        await fx_reply(msg, "❌ Only the bot owner can use /setstart.")
        return
    reply = msg.reply_to_message
    if not reply:
        await fx_reply(msg, "Reply to a message or image with /setstart to set it as the /start message.")
        return
    try:
        data = startmsg_from_message(reply)
    except Exception:
        logging.exception("start message read failed")
        data = None
    if not data:
        await fx_reply(msg, "❌ This message type is not supported. Use a text, photo, video, GIF, document or sticker.")
        return
    try:
        startmsg_save(data)
    except Exception as exc:
        logging.exception("start message save failed")
        await fx_reply(msg, f"❌ Could not save the start message: {exc}")
        return
    await fx_reply(msg, "✅ Start message saved. Send /start to check it.")


def _id_origin(msg):
    """(chat, user) a forwarded message came from (works with old and new python-telegram-bot)."""
    origin = getattr(msg, "forward_origin", None)
    if origin is not None:
        chat = getattr(origin, "chat", None) or getattr(origin, "sender_chat", None)
        return chat, getattr(origin, "sender_user", None)
    return getattr(msg, "forward_from_chat", None), getattr(msg, "forward_from", None)


def _id_lines(obj, title=None):
    """Lines that describe a user, bot, group or channel with its ID."""
    esc = lambda t: _html.escape(str(t), quote=False)
    kind = str(getattr(obj, "type", "") or "")
    kind = str(getattr(getattr(obj, "type", None), "value", kind))
    uname = getattr(obj, "username", None)
    if kind in ("channel", "group", "supergroup"):
        label = {"channel": "📢 Channel", "group": "👥 Group", "supergroup": "👥 Group"}[kind]
        lines = ["%s : %s" % (title or label, esc(getattr(obj, "title", "") or "-"))]
    else:
        name = getattr(obj, "full_name", None) or getattr(obj, "first_name", None) or "-"
        lines = ["%s : %s" % (title or ("🤖 Bot" if getattr(obj, "is_bot", False) else "👤 User"), esc(name))]
    if uname:
        lines.append("Username : @%s" % esc(uname))
    lines.append("ID : <code>%s</code>" % obj.id)
    return lines


async def id_command(update, context):
    """/id  -> your ID and this chat's ID
    /id @username (or username) -> that user's / channel's / group's ID
    reply + /id -> the ID of the person (or channel) who wrote that message, and of the forward source."""
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if not msg:
        return
    reply = msg.reply_to_message
    lines = []

    if reply is not None:
        sender_chat = getattr(reply, "sender_chat", None)
        if sender_chat is not None:
            if chat is not None and sender_chat.id == chat.id:
                lines += _id_lines(sender_chat, "🕶 Anonymous admin of")
            else:
                lines += _id_lines(sender_chat)      # a channel (or linked channel) wrote it
        elif reply.from_user is not None:
            remember_user(reply.from_user)
            lines += _id_lines(reply.from_user)
        fchat, fuser = _id_origin(reply)
        if fchat is not None and not (sender_chat is not None and fchat.id == sender_chat.id):
            lines.append("")
            lines += _id_lines(fchat, "↪ Forwarded from")
        elif fuser is not None and not (reply.from_user is not None and fuser.id == reply.from_user.id):
            lines.append("")
            lines += _id_lines(fuser, "↪ Forwarded from")
        if not lines:
            await fx_reply(msg, "❌ Could not read the sender of that message.")
            return
    elif context.args or any(getattr(e, "type", "") == "text_mention" for e in (msg.entities or ())):
        if context.args:
            value = context.args[0].strip()
            if not value.startswith("@") and not value.lstrip("-").isdigit():
                context.args[0] = "@" + value          # /id username works without the @
        target = await get_target(update, context)
        if target is None or not getattr(target, "id", None):
            await fx_reply(
                msg,
                "❌ I could not find that username.\n"
                "A user is found only after the bot has seen them (they wrote in a group where I am). "
                "Public channels and groups are always found. You can also reply to their message with /id.",
            )
            return
        remember_user(target) if hasattr(target, "is_bot") else None
        lines += _id_lines(target)
    else:
        if user is not None:
            lines += _id_lines(user, "👤 You")
        if chat is not None and chat.type != "private":
            lines.append("")
            lines += _id_lines(chat, "👥 This chat")
        elif chat is not None:
            pass

    body = "🆔 Telegram ID\n" + "\n".join(l for l in lines if l is not None)
    await fx_reply(msg, body.replace("\n\n", "\n"), parse_mode="HTML")


async def rules(update, context):
    text = get_setting(update.effective_chat.id, "rules", "")
    if text:
        await update.effective_message.reply_text(
            fx_frame("🟣", sc("Group Rules"), _html.escape(text)), parse_mode="HTML"
        )
    else:
        await fx_reply(update.effective_message, "📜 No rules have been set for this group yet.")


async def setrules(update, context):
    if not await require_admin(update, context):
        return
    rules_text = text_or_reply(update.effective_message)
    if not rules_text:
        await fx_reply(update.effective_message, 
            "Usage: /setrules Your group rules  (or reply to a message with /setrules)"
        )
        return
    set_setting(update.effective_chat.id, "rules", rules_text)
    await fx_reply(update.effective_message, "✅ Group rules saved.")
    await log_event(context, update.effective_chat.id, "🟣", "Rules", update.effective_user, None, "changed the group rules")


async def setgoodbye(update, context):
    if not await require_admin(update, context):
        return
    text = text_or_reply(update.effective_message)
    if not text:
        await fx_reply(update.effective_message, 
            "Usage: /setgoodbye Goodbye {name}  (or reply to a message with /setgoodbye)"
        )
        return
    set_setting(update.effective_chat.id, "goodbye", text)
    await fx_reply(update.effective_message, "✅ Goodbye message saved.")
    await log_event(context, update.effective_chat.id, "🟣", "Goodbye", update.effective_user, None, "changed the goodbye message")


# ==================================================
# BAN / KICK / MUTE
# ==================================================

async def ban(update, context):
    if not await require_admin(update, context):
        return

    chat = update.effective_chat
    actor = update.effective_user
    msg = update.effective_message
    target = await get_target(update, context)

    if not await check_target(update, context, target):
        return

    try:
        note_ban_actor(chat.id, target_id(target), actor)
        await context.bot.ban_chat_member(chat.id, target_id(target))
        await fx_reply(msg, f"🔨 {target_name(target)} banned.")
        if actor:
            await record_ban(chat.id, actor.id, target_id(target), context)
        await log_event(context, chat.id, "🔴", "Banned", actor, target, "banned")
    except TelegramError as exc:
        await fx_reply(msg, f"❌ Ban failed: {exc}")


async def sban(update, context):
    if not await require_admin(update, context):
        return
    msg = update.effective_message
    chat = update.effective_chat
    target = await get_target(update, context)

    if not await check_target(update, context, target):
        return

    if msg.reply_to_message:
        await safe_delete(context, chat.id, msg.reply_to_message.message_id)

    try:
        note_ban_actor(chat.id, target_id(target), update.effective_user)
        await context.bot.ban_chat_member(chat.id, target_id(target))
        await safe_delete(context, chat.id, msg.message_id)
        if update.effective_user:
            await record_ban(chat.id, update.effective_user.id, target_id(target), context)
        await log_event(context, chat.id, "🔴", "Banned (silent)", update.effective_user, target, "silently banned")
    except TelegramError as exc:
        await fx_reply(msg, f"❌ Ban failed: {exc}")


async def unban(update, context):
    if not await require_admin(update, context):
        return
    msg = update.effective_message
    chat = update.effective_chat

    target = await get_target(update, context)
    if not target or not target_id(target):
        await fx_reply(msg, "❌ User not found. Reply to the user's message, or use /unban @username or /unban USER_ID.")
        return
    uid = target_id(target)
    try:
        await context.bot.unban_chat_member(chat.id, uid, only_if_banned=True)
        await fx_reply(msg, f"✅ User <code>{uid}</code> unbanned.", parse_mode="HTML")
        await log_event(context, chat.id, "🟢", "Unbanned", update.effective_user, target, "unbanned")
    except TelegramError as exc:
        await fx_reply(msg, f"❌ Unban failed: {exc}")


async def kick(update, context):
    if not await require_admin(update, context):
        return
    chat = update.effective_chat
    msg = update.effective_message
    target = await get_target(update, context)

    if not await check_target(update, context, target):
        return

    try:
        await context.bot.ban_chat_member(chat.id, target_id(target))
        await context.bot.unban_chat_member(
            chat.id, target_id(target), only_if_banned=True
        )
        await fx_reply(msg, f"👢 {target_name(target)} was kicked.")
        await log_event(context, chat.id, "🟠", "Kicked", update.effective_user, target, "kicked")
    except TelegramError as exc:
        await fx_reply(msg, f"❌ Kick failed: {exc}")


async def mute(update, context):
    if not await require_admin(update, context):
        return
    chat = update.effective_chat
    msg = update.effective_message
    target = await get_target(update, context)

    if not await check_target(update, context, target):
        return

    permissions = ChatPermissions(can_send_messages=False)
    try:
        await context.bot.restrict_chat_member(
            chat.id, target_id(target), permissions
        )
        await fx_reply(msg, f"🔇 {target_name(target)} muted.")
        await log_event(context, chat.id, "🟠", "Muted", update.effective_user, target, "muted")
    except TelegramError as exc:
        await fx_reply(msg, f"❌ Mute failed: {exc}")


async def timed_mute(update, context):
    if not await require_admin(update, context):
        return
    msg = update.effective_message
    chat = update.effective_chat
    target = await get_target(update, context)

    if not await check_target(update, context, target):
        return

    args = context.args[:]
    timed = [a for a in args if duration_seconds(a)]
    if timed:
        duration_text = timed[-1]
    elif msg.reply_to_message and args:
        duration_text = args[0]
    elif len(args) >= 2:
        duration_text = args[1]
    else:
        await fx_reply(msg, "Usage: /tmute 10m (reply) or /tmute @username 10m (a user ID also works)")
        return

    seconds = duration_seconds(duration_text)
    if not seconds:
        await fx_reply(msg, "Use a duration such as 30s, 15m, 2h, or 3d.")
        return

    until = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    try:
        await context.bot.restrict_chat_member(
            chat.id,
            target_id(target),
            ChatPermissions(can_send_messages=False),
            until_date=until,
        )
        await fx_reply(msg, 
            f"🔇 {target_name(target)} was muted for {duration_text}."
        )
        await log_event(context, chat.id, "🟠", "Muted", update.effective_user, target, "muted", "Duration : " + duration_text)
    except TelegramError as exc:
        await fx_reply(msg, f"❌ Timed mute failed: {exc}")


async def timed_ban(update, context):
    if not await require_admin(update, context):
        return
    msg = update.effective_message
    chat = update.effective_chat
    target = await get_target(update, context)

    if not await check_target(update, context, target):
        return

    timed = [a for a in context.args if duration_seconds(a)]
    if timed:
        duration_text = timed[-1]
    elif msg.reply_to_message and context.args:
        duration_text = context.args[0]
    elif len(context.args) >= 2:
        duration_text = context.args[1]
    else:
        await fx_reply(msg, "Usage: /tban 1h (reply) or /tban @username 1h (a user ID also works)")
        return

    seconds = duration_seconds(duration_text)
    if not seconds:
        await fx_reply(msg, "Use a duration such as 30s, 15m, 2h, or 3d.")
        return

    try:
        note_ban_actor(chat.id, target_id(target), update.effective_user)
        await context.bot.ban_chat_member(
            chat.id,
            target_id(target),
            until_date=datetime.now(timezone.utc) + timedelta(seconds=seconds),
        )
        await fx_reply(msg, 
            f"🔨 {target_name(target)} was banned for {duration_text}."
        )
        await log_event(context, chat.id, "🔴", "Banned", update.effective_user, target, "banned", "Duration : " + duration_text)
        if update.effective_user:
            await record_ban(chat.id, update.effective_user.id, target_id(target), context)
    except TelegramError as exc:
        await fx_reply(msg, f"❌ Timed ban failed: {exc}")


async def unmute(update, context):
    if not await require_admin(update, context):
        return
    chat = update.effective_chat
    msg = update.effective_message
    target = await get_target(update, context)

    if not await check_target(update, context, target):
        return

    permissions = ChatPermissions(
        can_send_messages=True,
        can_send_audios=True,
        can_send_documents=True,
        can_send_photos=True,
        can_send_videos=True,
        can_send_video_notes=True,
        can_send_voice_notes=True,
        can_send_polls=True,
        can_send_other_messages=True,
        can_add_web_page_previews=True,
    )
    try:
        await context.bot.restrict_chat_member(
            chat.id, target_id(target), permissions
        )
        await fx_reply(msg, f"🔊 {target_name(target)} unmuted.")
        await log_event(context, chat.id, "🟢", "Unmuted", update.effective_user, target, "unmuted")
    except TelegramError as exc:
        await fx_reply(msg, f"❌ Unmute failed: {exc}")


# ==================================================
# WARNINGS
# ==================================================

async def warn(update, context):
    if not await require_admin(update, context):
        return
    chat = update.effective_chat
    msg = update.effective_message
    target = await get_target(update, context)

    if not await check_target(update, context, target):
        return

    uid = target_id(target)
    with db() as con:
        con.execute(
            "INSERT INTO warns(chat_id, user_id, count) VALUES (?, ?, 1) "
            "ON CONFLICT(chat_id, user_id) DO UPDATE SET count=count+1",
            (chat.id, uid),
        )
        row = con.execute(
            "SELECT count FROM warns WHERE chat_id=? AND user_id=?",
            (chat.id, uid),
        ).fetchone()
        count = row["count"]

    if count >= WARN_LIMIT:
        try:
            await context.bot.restrict_chat_member(
                chat.id,
                uid,
                ChatPermissions(can_send_messages=False),
                until_date=datetime.now(timezone.utc) + timedelta(hours=1),
            )
            with db() as con:
                con.execute(
                    "DELETE FROM warns WHERE chat_id=? AND user_id=?",
                    (chat.id, uid),
                )
            await fx_reply(msg, 
                f"⚠️ {target_name(target)} was muted for 1 hour after {WARN_LIMIT} warnings."
            )
            await log_event(context, chat.id, "🟡", "Warn limit reached", update.effective_user, target, "warned",
                            f"Warnings : {WARN_LIMIT}/{WARN_LIMIT} - muted for 1 hour")
        except TelegramError as exc:
            await fx_reply(msg, 
                f"⚠️ Warnings: {count}/{WARN_LIMIT}. Mute failed: {exc}"
            )
    else:
        await fx_reply(msg, 
            f"⚠️ {target_name(target)} received a warning: {count}/{WARN_LIMIT}"
        )
        await log_event(context, chat.id, "🟡", "Warned", update.effective_user, target, "warned", f"Warnings : {count}/{WARN_LIMIT}")


async def warns(update, context):
    msg = update.effective_message
    chat = update.effective_chat
    target = await get_target(update, context)

    if not target:
        target = update.effective_user

    with db() as con:
        row = con.execute(
            "SELECT count FROM warns WHERE chat_id=? AND user_id=?",
            (chat.id, target_id(target)),
        ).fetchone()

    await fx_reply(msg, 
        f"⚠️ {target_name(target)}: {row['count'] if row else 0}/{WARN_LIMIT} warnings"
    )


async def resetwarns(update, context):
    if not await require_admin(update, context):
        return
    target = await get_target(update, context)

    if not target:
        await fx_reply(update.effective_message, "Reply to a message from the user.")
        return

    with db() as con:
        con.execute(
            "DELETE FROM warns WHERE chat_id=? AND user_id=?",
            (update.effective_chat.id, target_id(target)),
        )
    await fx_reply(update.effective_message, "✅ Warnings have been reset.")
    await log_event(context, update.effective_chat.id, "🟢", "Warnings reset", update.effective_user, target, "reset the warnings of")


# ==================================================
# PURGE / PIN / PROMOTE / ADMIN LIST
# ==================================================

async def purge(update, context):
    if not await require_admin(update, context):
        return
    msg = update.effective_message
    chat = update.effective_chat

    if not msg.reply_to_message:
        await fx_reply(msg, "❌ Reply to a message and use /purge.")
        return

    start_id = msg.reply_to_message.message_id
    end_id = msg.message_id

    if end_id - start_id > 500:
        await fx_reply(msg, "❌ You can purge up to 500 messages at a time.")
        return

    deleted = 0
    failed = 0
    for mid in range(start_id, end_id + 1):
        try:
            await context.bot.delete_message(chat.id, mid)
            deleted += 1
        except RetryAfter as exc:
            await __import__("asyncio").sleep(float(exc.retry_after))
            try:
                await context.bot.delete_message(chat.id, mid)
                deleted += 1
            except TelegramError:
                failed += 1
        except TelegramError:
            failed += 1

    await log_event(context, chat.id, "🟤", "Purge", update.effective_user, None, "purged messages",
                    f"Deleted : {deleted}, skipped : {failed}")
    status = await context.bot.send_message(
        chat.id, fx_format(f"🧹 Purge complete: {deleted} deleted, {failed} skipped."), parse_mode="HTML"
    )
    await __import__("asyncio").sleep(5)
    await safe_delete(context, chat.id, status.message_id)


async def pin(update, context):
    if not await require_admin(update, context):
        return
    msg = update.effective_message
    if not msg.reply_to_message:
        await fx_reply(msg, "Reply to a message and use /pin.")
        return
    try:
        await context.bot.pin_chat_message(
            update.effective_chat.id,
            msg.reply_to_message.message_id,
            disable_notification=True,
        )
        await fx_reply(msg, "📌 Message pinned.")
        await log_event(context, update.effective_chat.id, "🔵", "Pinned", update.effective_user, None, "pinned a message",
                        msg_link(update.effective_chat.id, msg.reply_to_message.message_id))
    except TelegramError as exc:
        await fx_reply(msg, f"❌ Pin failed: {exc}")


async def pinloud(update, context):
    if not await require_admin(update, context):
        return
    msg = update.effective_message
    if not msg.reply_to_message:
        await fx_reply(msg, "Reply to a message and use /pinloud.")
        return
    try:
        await context.bot.pin_chat_message(
            update.effective_chat.id,
            msg.reply_to_message.message_id,
            disable_notification=False,
        )
        await fx_reply(msg, "📣 Message pinned with notification.")
        await log_event(context, update.effective_chat.id, "🔵", "Pinned", update.effective_user, None, "pinned a message (with notification)",
                        msg_link(update.effective_chat.id, msg.reply_to_message.message_id))
    except TelegramError as exc:
        await fx_reply(msg, f"❌ Pin failed: {exc}")


async def promote(update, context):
    """/promote opens the same power-selection list as /admin; only chosen powers are granted."""
    await admin_command(update, context)


async def demote(update, context):
    if not await require_admin(update, context):
        return
    actor = update.effective_user
    chat_id = update.effective_chat.id
    try:
        actor_member = await context.bot.get_chat_member(chat_id, actor.id)
        if not (OWNER_ID and actor.id == OWNER_ID) and not (actor_member.status == "creator" or (actor_member.status == "administrator" and actor_member.can_promote_members)):
            await fx_reply(update.effective_message, "You need the 'Add New Administrators' permission to demote administrators.")
            return
    except TelegramError:
        await fx_reply(update.effective_message, "Could not verify your administrator permissions.")
        return
    target = await get_target(update, context)
    if not target:
        await fx_reply(update.effective_message, "Reply to an administrator's message, or use their @username or user ID.")
        return
    chat_id = update.effective_chat.id
    try:
        member = await context.bot.get_chat_member(chat_id, target_id(target))
        if member.status == "creator":
            await fx_reply(update.effective_message, "The group owner cannot be demoted.")
            return
        if member.status != "administrator":
            await fx_reply(update.effective_message, "That user is not currently an administrator.")
            return
        await context.bot.promote_chat_member(
            chat_id, target_id(target),
            can_manage_chat=False, can_change_info=False,
            can_post_messages=False, can_edit_messages=False,
            can_delete_messages=False, can_invite_users=False,
            can_restrict_members=False, can_pin_messages=False,
            can_promote_members=False, can_manage_video_chats=False,
            can_manage_topics=False, can_post_stories=False,
            can_edit_stories=False, can_delete_stories=False,
        )
        forget_member_status(chat_id, target_id(target))
        await fx_reply(update.effective_message, f"Administrator {target_name(target)} was demoted successfully.")
        await log_event(context, chat_id, "🟣", "Demoted", update.effective_user, target, "demoted")
    except TelegramError as exc:
        await fx_reply(update.effective_message, f"Demotion failed: {exc}. Check the bot's administrator rights and Telegram's role hierarchy.")


ADMIN_PERMISSION_LABELS = {
    "manage_chat": "Manage chat and view event log",
    "change_info": "Change group information",
    "delete_messages": "Delete messages",
    "manage_video_chats": "Manage video chats",
    "restrict_members": "Restrict members",
    "invite_users": "Invite users",
    "pin_messages": "Pin messages",
    "manage_topics": "Manage topics",
    "promote_members": "Add new administrators",
    "post_stories": "Post stories",
    "edit_stories": "Edit stories",
    "delete_stories": "Delete stories",
}
ADMIN_PERMISSION_SESSIONS = {}


def admin_permissions_keyboard(chat_id, target_id_value, actor_id):
    key = (chat_id, target_id_value, actor_id)
    selected = ADMIN_PERMISSION_SESSIONS.setdefault(key, set())
    rows = []
    items = list(ADMIN_PERMISSION_LABELS.items())
    for i in range(0, len(items), 2):
        row = []
        for permission, label in items[i:i+2]:
            mark = "✅" if permission in selected else "⬜"
            row.append(InlineKeyboardButton(f"{mark} {label}", callback_data=f"adminperm:toggle:{chat_id}:{target_id_value}:{permission}"))
        rows.append(row)
    rows.append([InlineKeyboardButton("✅ Confirm promotion", callback_data=f"adminperm:confirm:{chat_id}:{target_id_value}:go")])
    rows.append([InlineKeyboardButton("Clear all", callback_data=f"adminperm:clear:{chat_id}:{target_id_value}:go")])
    return InlineKeyboardMarkup(rows)


async def admin_command(update, context):
    if not await require_admin(update, context):
        return
    msg = update.effective_message
    actor = update.effective_user
    chat = update.effective_chat
    try:
        actor_member = await context.bot.get_chat_member(chat.id, actor.id)
        if not (OWNER_ID and actor.id == OWNER_ID) and not (actor_member.status == "creator" or (actor_member.status == "administrator" and actor_member.can_promote_members)):
            await fx_reply(msg, "You need the 'Add New Administrators' permission to use this command.")
            return
    except TelegramError:
        await fx_reply(msg, "Could not verify your administrator permissions.")
        return
    target = await get_target(update, context)
    if not target:
        if context.args:
            await fx_reply(
                msg,
                "❌ I could not identify %s. Reply to their message, pick them from the @ member list, or use their @username or user ID."
                % _html.escape(context.args[0]),
            )
        else:
            await fx_reply(msg, "Reply to a member's message with /admin, or use /admin @username or /admin USER_ID.")
        return
    if target.id == context.bot.id or target.id == actor.id:
        await fx_reply(msg, "Choose another member to promote.")
        return
    try:
        target_member = await context.bot.get_chat_member(chat.id, target.id)
        if target_member.status in ("administrator", "creator"):
            await fx_reply(msg, "That user is already an administrator or is the group owner.")
            return
    except TelegramError:
        await fx_reply(msg, "Could not find that member in this group.")
        return
    key = (chat.id, target.id, actor.id)
    ADMIN_PERMISSION_SESSIONS[key] = set()
    await fx_reply(
        msg,
        f"⬆️ Promote {user_link(target.id, _html.escape(target_name(target)))}\n"
        "Choose the powers to grant. Only the selected powers will be given.\n"
        "Tap a power to toggle ✅ / ⬜, then press Confirm.",
        parse_mode="HTML",
        reply_markup=admin_permissions_keyboard(chat.id, target.id, actor.id),
    )


async def admin_permission_callback(update, context):
    query = update.callback_query
    if not query or not query.data:
        return
    try:
        _, action, chat_id_text, target_id_text, permission = query.data.split(":")
        chat_id, target_uid = int(chat_id_text), int(target_id_text)
    except (ValueError, TypeError):
        await query.answer("Invalid admin panel action.", show_alert=True)
        return
    actor_id = query.from_user.id
    key = (chat_id, target_uid, actor_id)
    try:
        actor_member = await context.bot.get_chat_member(chat_id, actor_id)
        allowed = (OWNER_ID and actor_id == OWNER_ID) or actor_member.status == "creator" or (actor_member.status == "administrator" and actor_member.can_promote_members)
        if not allowed:
            await query.answer("You are not allowed to change admin permissions.", show_alert=True)
            return
    except TelegramError:
        await query.answer("Could not verify your permissions.", show_alert=True)
        return
    if action == "toggle":
        if permission not in ADMIN_PERMISSION_LABELS:
            await query.answer("Unknown permission.", show_alert=True)
            return
        selected = ADMIN_PERMISSION_SESSIONS.setdefault(key, set())
        if permission in selected:
            selected.remove(permission)
        else:
            selected.add(permission)
        await query.answer("Permission updated.")
        if query.message:
            await query.edit_message_reply_markup(reply_markup=admin_permissions_keyboard(chat_id, target_uid, actor_id))
        return
    if action == "clear":
        ADMIN_PERMISSION_SESSIONS[key] = set()
        await query.answer("All permissions cleared.")
        if query.message:
            await query.edit_message_reply_markup(reply_markup=admin_permissions_keyboard(chat_id, target_uid, actor_id))
        return
    if action == "confirm":
        selected = ADMIN_PERMISSION_SESSIONS.get(key, set())
        if not selected:
            await query.answer("Select at least one power first.", show_alert=True)
            return
        kwargs = {
            "can_manage_chat": "manage_chat" in selected,
            "can_change_info": "change_info" in selected,
            "can_delete_messages": "delete_messages" in selected,
            "can_manage_video_chats": "manage_video_chats" in selected,
            "can_restrict_members": "restrict_members" in selected,
            "can_promote_members": "promote_members" in selected,
            "can_invite_users": "invite_users" in selected,
            "can_pin_messages": "pin_messages" in selected,
            "can_manage_topics": "manage_topics" in selected,
            "can_post_stories": "post_stories" in selected,
            "can_edit_stories": "edit_stories" in selected,
            "can_delete_stories": "delete_stories" in selected,
        }
        try:
            await context.bot.promote_chat_member(chat_id, target_uid, **kwargs)
            forget_member_status(chat_id, target_uid)
            with db() as con:
                con.execute(
                    "INSERT OR REPLACE INTO bot_promoted(chat_id, user_id, promoted_by) VALUES (?, ?, ?)",
                    (chat_id, target_uid, query.from_user.id),
                )
            labels = [ADMIN_PERMISSION_LABELS[p] for p in ADMIN_PERMISSION_LABELS if p in selected]
            summary = ", ".join(labels) if labels else "No optional permissions selected"
            await query.answer("Promotion completed.", show_alert=True)
            target_user = None
            try:
                target_user = (await context.bot.get_chat_member(chat_id, target_uid)).user
                promoted_name = target_user.full_name
            except TelegramError:
                promoted_name = "User"
            await post_promotion_form(context, chat_id, target_user, target_uid, query.from_user, labels)
            await log_event(context, chat_id, "🟣", "Promoted", query.from_user, target_user or target_uid, "promoted", "Powers : " + summary)
            if query.message:
                power_lines = "\n".join("• " + _html.escape(label) for label in labels)
                await query.edit_message_text(
                    fx_format(
                        "✅ Promotion completed\n"
                        f"Promoted: {user_link(target_uid, _html.escape(promoted_name))}\n"
                        "Powers granted:\n" + power_lines,
                        "HTML",
                    ),
                    parse_mode="HTML",
                )
        except TelegramError as exc:
            await query.answer(f"Promotion failed: {exc}", show_alert=True)
        finally:
            ADMIN_PERMISSION_SESSIONS.pop(key, None)
        return
    await query.answer("Unknown action.", show_alert=True)


async def adminlist(update, context):
    chat = update.effective_chat
    try:
        admins = await context.bot.get_chat_administrators(chat.id)
        lines = ["👮 <b>Group Admins</b>"]
        for member in admins:
            user = member.user
            role = "Owner" if member.status == "creator" else "Admin"
            lines.append(f"• {user_link(user.id, user.full_name)} — {role}")
        await fx_reply(update.effective_message, 
            "\n".join(lines), parse_mode="HTML"
        )
    except TelegramError as exc:
        await fx_reply(update.effective_message, f"❌ {exc}")


# ==================================================
# LOCKS / ANTI-LINK / FLOOD / BLACKLIST
# ==================================================

LOCK_TYPES = {
    "links": "lock_links",
    "media": "lock_media",
    "stickers": "lock_stickers",
    "gifs": "lock_gifs",
    "forwards": "lock_forwards",
}


async def lock_command(update, context):
    if not await require_admin(update, context):
        return
    if not context.args or context.args[0].lower() not in LOCK_TYPES:
        await fx_reply(update.effective_message, 
            "Usage: /lock links|media|stickers|gifs|forwards"
        )
        return
    kind = context.args[0].lower()
    set_setting(update.effective_chat.id, LOCK_TYPES[kind], "1")
    await fx_reply(update.effective_message, f"🔒 {kind.title()} locked.")
    await log_event(context, update.effective_chat.id, "🟠", "Locked", update.effective_user, None, f"locked {kind}")


async def unlock_command(update, context):
    if not await require_admin(update, context):
        return
    if not context.args or context.args[0].lower() not in LOCK_TYPES:
        await fx_reply(update.effective_message, 
            "Usage: /unlock links|media|stickers|gifs|forwards"
        )
        return
    kind = context.args[0].lower()
    set_setting(update.effective_chat.id, LOCK_TYPES[kind], "0")
    await fx_reply(update.effective_message, f"🔓 {kind.title()} unlocked.")
    await log_event(context, update.effective_chat.id, "🟢", "Unlocked", update.effective_user, None, f"unlocked {kind}")


async def antilink(update, context):
    if not await require_admin(update, context):
        return
    value = context.args[0].lower() if context.args else ""
    if value not in ("on", "off"):
        await fx_reply(update.effective_message, "Usage: /antilink on|off")
        return
    set_setting(update.effective_chat.id, "antilink", "1" if value == "on" else "0")
    await fx_reply(update.effective_message, f"✅ Antilink {value}.")
    await log_event(context, update.effective_chat.id, "🔵", "Antilink", update.effective_user, None, f"turned antilink {value}")


async def flood(update, context):
    if not await require_admin(update, context):
        return
    value = context.args[0].lower() if context.args else ""
    if value not in ("on", "off"):
        await fx_reply(update.effective_message, "Usage: /flood on|off")
        return
    set_setting(update.effective_chat.id, "flood", "1" if value == "on" else "0")
    await fx_reply(update.effective_message, f"✅ Flood protection {value}.")
    await log_event(context, update.effective_chat.id, "🔵", "Flood", update.effective_user, None, f"turned flood protection {value}")


async def blacklist_add(update, context):
    if not await require_admin(update, context):
        return
    word = text_or_reply(update.effective_message).strip().lower()
    if not word:
        await fx_reply(update.effective_message, "Usage: /blacklist word  (or reply to a message with /blacklist)")
        return
    with db() as con:
        con.execute(
            "INSERT OR IGNORE INTO blacklist(chat_id, word) VALUES (?, ?)",
            (update.effective_chat.id, word),
        )
    await fx_reply(update.effective_message, f"🚫 Added to blacklist: {word}")
    await log_event(context, update.effective_chat.id, "🔴", "Blacklist", update.effective_user, None, "added a blacklist word", "Word : " + _html.escape(word, quote=False))


async def blacklist_remove(update, context):
    if not await require_admin(update, context):
        return
    word = text_or_reply(update.effective_message).strip().lower()
    if not word:
        await fx_reply(update.effective_message, "Usage: /unblacklist word  (or reply to a message with /unblacklist)")
        return
    with db() as con:
        con.execute(
            "DELETE FROM blacklist WHERE chat_id=? AND word=?",
            (update.effective_chat.id, word),
        )
    await fx_reply(update.effective_message, f"✅ Removed from blacklist: {word}")
    await log_event(context, update.effective_chat.id, "🟢", "Blacklist", update.effective_user, None, "removed a blacklist word", "Word : " + _html.escape(word, quote=False))


async def blacklist_list(update, context):
    with db() as con:
        rows = con.execute(
            "SELECT word FROM blacklist WHERE chat_id=? ORDER BY word",
            (update.effective_chat.id,),
        ).fetchall()
    text = "\n".join("• <code>" + _html.escape(row["word"]) + "</code>" for row in rows) or "The blacklist is empty."
    await fx_reply(update.effective_message, "🚫 Blacklist:\n" + text, parse_mode="HTML")
