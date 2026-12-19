# Homies Management Bot - join requests part.
# Loaded automatically by main.py - do not run this file directly.
# =========================================================
# JOIN REQUEST, AUTO-DM, DESIGN, BROADCAST AND STATS MODULE
# =========================================================

# Shared database and manager configuration for the join-request module.
jr_DB_NAME = DB_FILE
jr_ADMIN_IDS = {OWNER_ID} if OWNER_ID else set()
# Optional extra bot managers: MANAGER_IDS=111,222
for _mid in os.environ.get("MANAGER_IDS", "").replace(" ", "").split(","):
    if _mid.lstrip("-").isdigit():
        jr_ADMIN_IDS.add(int(_mid))
# Seconds before the video-chat invitation notice is deleted (0 or less = keep it).
jr_VC_NOTICE_DELETE_SECONDS = _env_int("VC_NOTICE_DELETE_SECONDS", 5)
jr_logger = logging.getLogger("homies_join_requests")

# =========================================================
# 10 NOTIFICATION DESIGNS
# =========================================================

def _jr_card(dot, title, intro, footer, sep, icons=("👤", "🆔", "🔗", "💬")):
    text = (
        f"{dot} ✦ <b>{title}</b> ✦\n"
        f"{intro}"
        "<blockquote>"
        f"{icons[0]} Name : {{name}}\n"
        f"{icons[1]} User ID : <code>{{user_id}}</code>\n"
        f"{icons[2]} Username : {{username}}\n"
        f"{icons[3]} Group : {{chat_title}}"
        "</blockquote>\n"
        f"{sep}\n{footer}"
    )
    return sc_html(text)


jr_DESIGNS = [
    {"name": "Classic", "text": _jr_card(
        "🔵", "New Join Request", "", "Choose an action below.", "•┈┈┈┈•⌖•┈┈┈┈•")},
    {"name": "Premium", "text": _jr_card(
        "🟡", "👑 Premium Join Request", "A new member is waiting for approval.\n",
        "✦ Review and decide below ✦", "━━━━━ ✦ ━━━━━", ("🙍", "🆔", "🔗", "🏠"))},
    {"name": "Minimal", "text": _jr_card(
        "⚪", "Join Request", "", "Approve or decline.", "──────────", ("▫️", "▫️", "▫️", "▫️"))},
    {"name": "Modern", "text": _jr_card(
        "🟣", "Member Request Received", "", "⚙️ Select an action", "┈┈┈┈ ⌁ ┈┈┈┈", ("👤", "🆔", "🔗", "🏠"))},
    {"name": "Security", "text": _jr_card(
        "🔴", "🛡 Join Security Check", "A user is waiting to join the group.\n",
        "Review the request before deciding.", "▰▰▰▰▰▰▰▰▰▰", ("👤", "🆔", "🔗", "📍"))},
    {"name": "Emoji", "text": _jr_card(
        "🟥🟧🟨🟩🟦🟪", "New Request!", "", "👇 Choose below", "✨✨✨✨✨✨", ("🙋", "🆔", "🔗", "🏡"))},
    {"name": "Professional", "text": _jr_card(
        "🟤", "Group Access Review", "Status : Pending\n",
        "Action is required from a group administrator.", "▬▬▬▬▬▬▬▬", ("👤", "🆔", "🔗", "📍"))},
    {"name": "Neon", "text": _jr_card(
        "🟢", "⚡ New Access Request ⚡", "", "⚡ Waiting for admin decision...", "◢◤◢◤◢◤◢◤", ("👤", "🆔", "🔗", "🌐"))},
    {"name": "Friendly", "text": _jr_card(
        "🟠", "Someone Wants To Join!", "Say hello to the new face 👋\n",
        "An admin can approve or decline below.", "·˚ ༘ ♡ ⋆｡˚", ("🙋", "🆔", "🔗", "🏡"))},
    {"name": "Detailed", "text": _jr_card(
        "💠", "Join Request Details", "Status : Pending\n",
        "Select Accept or Decline to process this request.", "━━━━━ ⌖ ━━━━━", ("👤", "🆔", "🔗", "💬"))},
]


# =========================================================
# DATABASE
# =========================================================

def jr_db_connection():
    conn = sqlite3.connect(jr_DB_NAME, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def jr_init_db():
    with jr_db_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                first_name TEXT DEFAULT '',
                username TEXT DEFAULT '',
                started_at TEXT DEFAULT ''
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS join_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS request_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER,
                chat_title TEXT DEFAULT '',
                user_id INTEGER,
                username TEXT DEFAULT '',
                action TEXT DEFAULT '',
                actor_id INTEGER DEFAULT 0,
                created_at TEXT DEFAULT ''
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS banned_users (
                user_id INTEGER PRIMARY KEY,
                reason TEXT DEFAULT '',
                created_at TEXT DEFAULT ''
            )
        """)

        conn.execute(
            "INSERT OR IGNORE INTO join_settings(key, value) VALUES(?, ?)",
            ("active_design", "0"),
        )
        conn.execute(
            "INSERT OR IGNORE INTO join_settings(key, value) VALUES(?, ?)",
            ("dm_template", ""),
        )


def jr_get_setting(key, default=""):
    with jr_db_connection() as conn:
        row = conn.execute(
            "SELECT value FROM join_settings WHERE key = ?",
            (key,),
        ).fetchone()
    return row["value"] if row else default


def jr_set_setting(key, value):
    with jr_db_connection() as conn:
        conn.execute("""
            INSERT INTO join_settings(key, value)
            VALUES(?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """, (key, str(value)))


def jr_get_chat_setting(chat_id, key, default=""):
    """Per-group value, falling back to the global default."""
    if chat_id:
        value = jr_get_setting("%s:%s" % (key, chat_id), None)
        if value is not None:
            return value
    return jr_get_setting(key, default)


def jr_set_chat_setting(chat_id, key, value):
    jr_set_setting("%s:%s" % (key, chat_id) if chat_id else key, value)


def jr_scope_chat_id(update):
    chat = update.effective_chat
    return chat.id if chat and chat.type != "private" else 0


def jr_save_user(user):
    if not user:
        return

    with jr_db_connection() as conn:
        conn.execute("""
            INSERT INTO users(user_id, first_name, username, started_at)
            VALUES(?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                first_name = excluded.first_name,
                username = excluded.username
        """, (
            user.id,
            user.first_name or "",
            user.username or "",
            datetime.now(timezone.utc).isoformat(),
        ))


def jr_is_banned(user_id):
    with jr_db_connection() as conn:
        row = conn.execute(
            "SELECT user_id FROM banned_users WHERE user_id = ?",
            (user_id,),
        ).fetchone()
    return row is not None


def jr_ban_user(user_id, reason=""):
    with jr_db_connection() as conn:
        conn.execute("""
            INSERT OR REPLACE INTO banned_users(user_id, reason, created_at)
            VALUES(?, ?, ?)
        """, (
            user_id,
            reason,
            datetime.now(timezone.utc).isoformat(),
        ))


def jr_unban_user(user_id):
    with jr_db_connection() as conn:
        cur = conn.execute(
            "DELETE FROM banned_users WHERE user_id = ?",
            (user_id,),
        )
        return cur.rowcount > 0


def jr_log_action(chat_id, chat_title, user_id, username, action, actor_id=0):
    with jr_db_connection() as conn:
        conn.execute("""
            INSERT INTO request_logs(
                chat_id, chat_title, user_id, username,
                action, actor_id, created_at
            )
            VALUES(?, ?, ?, ?, ?, ?, ?)
        """, (
            chat_id,
            chat_title or "",
            user_id,
            username or "",
            action,
            actor_id,
            datetime.now(timezone.utc).isoformat(),
        ))


# =========================================================
# HELPERS
# =========================================================

def jr_is_bot_manager(user_id):
    return user_id in jr_ADMIN_IDS


def jr_username_text(user):
    if user.username:
        return "@" + user.username
    return "Not set"


def jr_get_design_index(chat_id=0):
    try:
        value = int(jr_get_chat_setting(chat_id, "active_design", "0"))
        return value % len(jr_DESIGNS)
    except (TypeError, ValueError):
        return 0


def jr_render_design(index, user, chat_title):
    design = jr_DESIGNS[index]
    values = {
        "name": _html.escape(user.full_name or "Unknown"),
        "user_id": user.id,
        "username": _html.escape(jr_username_text(user)),
        "chat_title": _html.escape(chat_title or "Unknown group"),
    }
    return design["text"].format(**values)


def jr_design_keyboard(index):
    previous_index = (index - 1) % len(jr_DESIGNS)
    next_index = (index + 1) % len(jr_DESIGNS)

    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "⬅️ Previous",
                callback_data=f"design_prev:{index}",
            ),
            InlineKeyboardButton(
                f"{index + 1}/{len(jr_DESIGNS)}",
                callback_data="design_info",
            ),
            InlineKeyboardButton(
                "Next ➡️",
                callback_data=f"design_next:{index}",
            ),
        ],
        [
            InlineKeyboardButton(
                "✅ Use This Design",
                callback_data=f"design_use:{index}",
            ),
        ],
    ])


def jr_request_keyboard(chat_id, user_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✅ Accept",
                callback_data=f"req_accept:{chat_id}:{user_id}",
            ),
            InlineKeyboardButton(
                "❌ Decline",
                callback_data=f"req_decline:{chat_id}:{user_id}",
            ),
        ],
    ])


async def jr_safe_reply(update, text, **kwargs):
    target = update.message or update.effective_message
    if target:
        await fx_reply(target, text, **kwargs)


async def jr_is_group_admin(context, chat_id, user_id):
    """
    Allow any administrator or owner/creator.
    Do NOT require the clicking human admin to have can_invite_users.
    """
    try:
        status = await member_status(context, chat_id, user_id)
        return status in ("administrator", "creator")
    except TelegramError:
        jr_logger.exception(
            "Could not verify admin status for user %s in chat %s",
            user_id,
            chat_id,
        )
        return False


async def jr_can_configure(update, context):
    """Bot managers anywhere; group admins inside their own group."""
    user = update.effective_user
    chat = update.effective_chat
    if not user:
        return False
    if jr_is_bot_manager(user.id):
        return True
    if chat and chat.type != "private":
        return await jr_is_group_admin(context, chat.id, user.id)
    return False


async def jr_delete_later(context, chat_id, message_id, delay):
    await asyncio.sleep(delay)
    try:
        await context.bot.delete_message(
            chat_id=chat_id,
            message_id=message_id,
        )
    except TelegramError:
        pass


# =========================================================
# START / HELP / USER REGISTRATION
# =========================================================

async def jr_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user:
        jr_save_user(user)

    text = (
        "👋 <b>Join Request Management Bot</b>\n\n"
        "Manage join requests and send administrator notifications. "
        "\n\n"
        "Use /help to view available commands."
    )

    if user and jr_is_bot_manager(user.id):
        text += "\n\nAdmin panel: /panel"

    await jr_safe_reply(update, text, parse_mode="HTML")


async def jr_myid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user:
        await jr_safe_reply(
            update,
            f"Your Telegram user ID: <code>{user.id}</code>",
            parse_mode="HTML",
        )


async def jr_help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "📖 <b>Bot Commands</b>\n\n"
        "/start - Start bot\n"
        "/myid - Show your Telegram ID\n"
        "/help - Show this help\n\n"
        "<b>Bot manager commands</b>\n"
        "/panel - Admin panel\n"
        "/stats - Statistics\n"
        "/design - Browse 10 designs\n"
        "/setdm YOUR MESSAGE - Set auto-DM template\n"
        "/testdm - Test your DM template\n"
        "/logs - Recent request logs\n"
        "/broadcast YOUR MESSAGE - Broadcast to users, groups and channels (or reply to a message)\n"
        "/joinban @username or USER_ID - Add user to bot blocklist\n"
        "/joinunban @username or USER_ID - Remove user from bot blocklist\n\n"
        "<b>Template placeholders</b>\n"
        "{name}, {username}, {user_id}"
    )
    await jr_safe_reply(update, text, parse_mode="HTML")


# =========================================================
# ADMIN PANEL / STATS
# =========================================================

async def jr_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not jr_is_bot_manager(user.id):
        await jr_safe_reply(update, "❌ You are not authorized.")
        return

    text = (
        "🛠️ <b>Admin Panel</b>\n\n"
        f"Active design: <b>{jr_get_design_index() + 1}/"
        f"{len(jr_DESIGNS)} — {jr_DESIGNS[jr_get_design_index()]['name']}</b>\n"
        f"Auto-DM: <b>{'Configured' if (jr_get_setting('dm_template') or jr_get_setting('dm_media_id')) else 'Not configured'}</b>\n\n"
        "Use /help to view all commands."
    )
    await jr_safe_reply(update, text, parse_mode="HTML")


async def jr_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not jr_is_bot_manager(user.id):
        await jr_safe_reply(update, "❌ You are not authorized.")
        return

    with jr_db_connection() as conn:
        users_count = conn.execute(
            "SELECT COUNT(*) AS n FROM users"
        ).fetchone()["n"]

        requests_count = conn.execute(
            "SELECT COUNT(*) AS n FROM request_logs"
        ).fetchone()["n"]

        accepted_count = conn.execute(
            "SELECT COUNT(*) AS n FROM request_logs WHERE action = 'accepted'"
        ).fetchone()["n"]

        declined_count = conn.execute(
            "SELECT COUNT(*) AS n FROM request_logs WHERE action = 'declined'"
        ).fetchone()["n"]

        banned_count = conn.execute(
            "SELECT COUNT(*) AS n FROM banned_users"
        ).fetchone()["n"]

    text = (
        "📊 <b>Bot Statistics</b>\n\n"
        f"👥 Users who started bot: {users_count}\n"
        f"📝 Total logged actions: {requests_count}\n"
        f"✅ Accepted: {accepted_count}\n"
        f"❌ Declined: {declined_count}\n"
        f"🚫 Bot blocklist: {banned_count}"
    )
    await jr_safe_reply(update, text, parse_mode="HTML")


# =========================================================
# DESIGN SELECTOR
# =========================================================

async def jr_design_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not await jr_can_configure(update, context):
        await jr_safe_reply(update, "❌ Only group admins or bot managers can use this command.")
        return

    index = jr_get_design_index(jr_scope_chat_id(update))
    text = (
        f"🎨 <b>Notification Design {index + 1}/{len(jr_DESIGNS)}</b>\n"
        f"Style: <b>{jr_DESIGNS[index]['name']}</b>\n\n"
        "Use Next/Previous to browse all designs. "
        "Tap Use This Design to activate one."
        + ("\n\nScope: this group only." if jr_scope_chat_id(update) else "\n\nScope: default for all groups.")
    )

    await jr_safe_reply(
        update,
        text,
        parse_mode="HTML",
        reply_markup=jr_design_keyboard(index),
    )


async def jr_design_callback(query, context, data):
    user = query.from_user
    chat = query.message.chat if query.message else None
    scope = chat.id if chat and chat.type != "private" else 0
    allowed = jr_is_bot_manager(user.id) or bool(
        scope and await jr_is_group_admin(context, scope, user.id)
    )
    if not allowed:
        await query.answer("Only group admins or bot managers can change designs.", show_alert=True)
        return

    if data == "design_info":
        await query.answer(f"{len(jr_DESIGNS)} designs available.")
        return

    try:
        action, number = data.split(":")
        index = int(number) % len(jr_DESIGNS)
    except (ValueError, TypeError):
        await query.answer("Invalid design.")
        return

    if action == "design_prev":
        index = (index - 1) % len(jr_DESIGNS)
    elif action == "design_next":
        index = (index + 1) % len(jr_DESIGNS)
    elif action == "design_use":
        jr_set_chat_setting(scope, "active_design", index)
        await query.answer(
            f"Design {index + 1} activated.",
            show_alert=True,
        )
        if query.message:
            await query.edit_message_text(
                fx_format(
                    f"✅ Active design: <b>{jr_DESIGNS[index]['name']}</b>\n"
                    f"Design {index + 1}/{len(jr_DESIGNS)} will be used for "
                    + ("new join-request notifications in this group." if scope
                       else "new join-request notifications (default for all groups)."),
                    "HTML",
                ),
                parse_mode="HTML",
            )
        return
    else:
        await query.answer("Unknown action.")
        return

    text = (
        f"🎨 <b>Notification Design {index + 1}/{len(jr_DESIGNS)}</b>\n"
        f"Style: <b>{jr_DESIGNS[index]['name']}</b>\n\n"
        "Browse with Previous/Next, or activate it."
    )

    await query.answer()
    if query.message:
        await query.edit_message_text(
            fx_format(text, "HTML"),
            parse_mode="HTML",
            reply_markup=jr_design_keyboard(index),
        )


# =========================================================
# AUTO-DM TEMPLATE
# =========================================================

def _dm_replied_content(msg):
    """(media_type, file_id, html_text) of the replied-to message; formatting and links are kept."""
    replied = getattr(msg, "reply_to_message", None)
    if replied is None:
        return "", "", ""
    media_type, file_id = "", ""
    if getattr(replied, "photo", None):
        media_type, file_id = "photo", replied.photo[-1].file_id
    elif getattr(replied, "video", None):
        media_type, file_id = "video", replied.video.file_id
    elif getattr(replied, "animation", None):
        media_type, file_id = "animation", replied.animation.file_id
    elif getattr(replied, "document", None):
        media_type, file_id = "document", replied.document.file_id
    html_text = getattr(replied, "caption_html", None) or getattr(replied, "text_html", None)
    if not html_text:
        html_text = _html.escape(replied.text or replied.caption or "")
    return media_type, file_id, (html_text or "").strip()


async def jr_setdm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not await jr_can_configure(update, context):
        await jr_safe_reply(update, "❌ Only group admins or bot managers can use this command.")
        return

    msg = update.effective_message
    typed = command_arguments_text(msg)
    media_type, media_id, replied_html = _dm_replied_content(msg)
    if typed:
        template, html_mode = typed, False
    else:
        template, html_mode = replied_html, True
    if not template and not media_id:
        await jr_safe_reply(
            update,
            "Usage:\n"
            "/setdm Welcome {name}! Your ID is {user_id}. Username: {username}\n"
            "Or reply to a message (text, photo, video or GIF with a caption) with /setdm: "
            "it is sent exactly like that, with its picture and formatting.",
        )
        return

    # Validate placeholders before saving.
    try:
        template.format(
            name="Example",
            username="@example",
            user_id=12345,
        )
    except (KeyError, ValueError, IndexError) as exc:
        await jr_safe_reply(update, f"❌ Invalid template: {exc}")
        return

    scope = jr_scope_chat_id(update)
    jr_set_chat_setting(scope, "dm_template", template)
    jr_set_chat_setting(scope, "dm_html", "1" if html_mode else "0")
    jr_set_chat_setting(scope, "dm_media_type", media_type)
    jr_set_chat_setting(scope, "dm_media_id", media_id)
    extra = (" with %s" % media_type) if media_id else ""
    await jr_safe_reply(update, "✅ Auto-DM template saved%s (" % extra + ("this group only" if scope else "default for all groups") + ").")


def jr_dm_config(chat_id):
    """Template, HTML flag and media of the auto-DM. All parts are read from the same scope (group or global)."""
    scope = chat_id if (chat_id and jr_get_setting("dm_template:%s" % chat_id, None) is not None) else 0
    def get(key):
        return jr_get_setting("%s:%s" % (key, scope) if scope else key, "")
    return {
        "template": get("dm_template"),
        "html": get("dm_html") == "1",
        "media_type": get("dm_media_type"),
        "media_id": get("dm_media_id"),
    }


async def jr_send_dm(context, target_id_value, chat_id, user, fallback_name):
    cfg = jr_dm_config(chat_id)
    if not cfg["template"] and not cfg["media_id"]:
        return False
    values = {
        "name": user.full_name or fallback_name,
        "username": jr_username_text(user),
        "user_id": user.id,
    }
    if cfg["html"]:
        values = {k: _html.escape(str(v)) for k, v in values.items()}
    text = cfg["template"].format(**values) if cfg["template"] else ""
    parse_mode = "HTML" if cfg["html"] else None
    media_id = cfg["media_id"]
    sender = {
        "photo": ("send_photo", "photo"), "video": ("send_video", "video"),
        "animation": ("send_animation", "animation"), "document": ("send_document", "document"),
    }.get(cfg["media_type"])
    if media_id and sender:
        method = getattr(context.bot, sender[0])
        if text and len(text) <= 1000:
            await method(target_id_value, **{sender[1]: media_id}, caption=text, parse_mode=parse_mode)
            return True
        await method(target_id_value, **{sender[1]: media_id})
    if text:
        await context.bot.send_message(chat_id=target_id_value, text=text, parse_mode=parse_mode)
    return True


async def jr_testdm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not await jr_can_configure(update, context):
        await jr_safe_reply(update, "❌ Only group admins or bot managers can use this command.")
        return

    cfg = jr_dm_config(jr_scope_chat_id(update))
    if not cfg["template"] and not cfg["media_id"]:
        await jr_safe_reply(
            update,
            "No auto-DM template set. Use /setdm YOUR MESSAGE",
        )
        return

    try:
        await jr_send_dm(context, user.id, jr_scope_chat_id(update), user, "Admin")
        await jr_safe_reply(update, "✅ Test message sent to your private chat.")
    except TelegramError as exc:
        await jr_safe_reply(update, f"❌ Could not send test DM: {exc}")


async def jr_send_join_dm(context, user, chat_id=0):
    try:
        await jr_send_dm(context, user.id, chat_id, user, "User")
    except (Forbidden, TelegramError):
        # Telegram generally doesn't allow bots to start a private chat
        # with users who have not started the bot.
        jr_logger.info("Auto-DM unavailable for user %s", user.id)


# =========================================================
# JOIN REQUEST HANDLER
# =========================================================

async def jr_on_join_request(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    request = update.chat_join_request
    if not request:
        return

    chat = request.chat
    user = request.from_user

    jr_save_user(user)
    remember_user(user)

    # Automatically decline users on this bot's blocklist.
    if jr_is_banned(user.id):
        try:
            await context.bot.decline_chat_join_request(
                chat_id=chat.id,
                user_id=user.id,
            )
            jr_log_action(
                chat.id, chat.title, user.id, user.username,
                "declined_banned", 0,
            )
        except TelegramError:
            jr_logger.exception("Could not decline blocked user")
        return

    # Invited by the bot owner (/ochat -> Other user -> Unban): accept without asking the admins.
    if oc_take_preapproved(chat.id, user.id):
        try:
            await context.bot.approve_chat_join_request(chat_id=chat.id, user_id=user.id)
            jr_log_action(chat.id, chat.title, user.id, user.username, "accepted", 0)
            await log_event(context, chat.id, "🟢", "Join request accepted", "bot", user,
                            "accepted the join request of", "Reason : invited by the bot owner")
            return
        except TelegramError:
            jr_logger.exception("Could not auto-accept the invited user")

    # Send notification into the group so all group admins can see it.
    # Normal members cannot use the buttons: callback checks admin status.
    index = jr_get_design_index(chat.id)
    text = jr_render_design(index, user, chat.title)

    try:
        await context.bot.send_message(
            chat_id=chat.id,
            text=text,
            parse_mode="HTML",
            reply_markup=jr_request_keyboard(chat.id, user.id),
        )
    except TelegramError:
        jr_logger.exception(
            "Could not send join request notification to chat %s",
            chat.id,
        )

    jr_log_action(
        chat.id, chat.title, user.id, user.username,
        "pending", 0,
    )
    await log_event(context, chat.id, "🔵", "Join request", user, None, "asked to join the group")

    # This may fail if the user has not opened the bot privately.
    await jr_send_join_dm(context, user, chat.id)


# =========================================================
# ACCEPT / DECLINE BUTTON CALLBACK
# =========================================================

async def jr_request_callback(query, context, data):
    actor = query.from_user
    chat_title_cb = (query.message.chat.title or "") if query.message and query.message.chat else ""

    try:
        action, chat_id_text, user_id_text = data.split(":")
        chat_id = int(chat_id_text)
        user_id = int(user_id_text)
    except (ValueError, TypeError):
        await query.answer("Invalid request button.", show_alert=True)
        return

    # KEY RULE:
    # Any group admin/creator may click, including admins without
    # their own Invite Users / join-request approval permission.
    # Normal members are rejected.
    if not await jr_is_group_admin(context, chat_id, actor.id):
        await query.answer(
            "❌ Only group admins can use these buttons.",
            show_alert=True,
        )
        return

    try:
        if action == "req_accept":
            await context.bot.approve_chat_join_request(
                chat_id=chat_id,
                user_id=user_id,
            )
            result = "accepted"
            response = "✅ Join request accepted."
            await log_event(context, chat_id, "🟢", "Join request accepted", actor, user_id, "accepted the join request of")
            jr_log_action(
                chat_id, chat_title_cb, user_id, "",
                "accepted", actor.id,
            )

        elif action == "req_decline":
            await context.bot.decline_chat_join_request(
                chat_id=chat_id,
                user_id=user_id,
            )
            result = "declined"
            response = "❌ Join request declined."
            await log_event(context, chat_id, "🔴", "Join request declined", actor, user_id, "declined the join request of")
            jr_log_action(
                chat_id, chat_title_cb, user_id, "",
                "declined", actor.id,
            )

        else:
            await query.answer("Unknown action.")
            return

    except TelegramError as exc:
        jr_logger.exception("Join request action failed")
        await query.answer(
            "Action failed. Check that the bot is an admin with "
            "permission to invite users and that the request is still pending.",
            show_alert=True,
        )
        return

    await query.answer(response, show_alert=True)

    if query.message:
        old_text = query.message.text_html or query.message.text or ""
        try:
            await query.edit_message_text(
                old_text + f"\n\n{'🟢' if result == 'accepted' else '🔴'} <b>{sc('Status')}</b> : {sc(result.title())}\n"
                f"🛡 <b>{sc('By admin')}</b> : {user_tag(actor)}",
                parse_mode="HTML",
                reply_markup=None,
            )
        except TelegramError:
            pass


# =========================================================
# RECENT LOGS
# =========================================================

async def jr_logs_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not jr_is_bot_manager(user.id):
        await jr_safe_reply(update, "❌ You are not authorized.")
        return

    with jr_db_connection() as conn:
        rows = conn.execute("""
            SELECT chat_title, user_id, username, action, actor_id, created_at
            FROM request_logs
            ORDER BY id DESC
            LIMIT 15
        """).fetchall()

    if not rows:
        await jr_safe_reply(update, "No request logs yet.")
        return

    lines = ["📜 <b>Recent Request Logs</b>\n"]
    for row in rows:
        lines.append(
            f"• <b>{row['action']}</b> | "
            f"{row['chat_title'] or 'Group'} | "
            f"<code>{row['user_id']}</code> | "
            f"{row['username'] or 'No username'} | "
            f"Actor: <code>{row['actor_id']}</code>\n"
            f"  <i>{row['created_at']}</i>"
        )

    text = "\n".join(lines)
    if len(text) > 2900:
        text = text[:2800] + "\n…"

    await jr_safe_reply(update, text, parse_mode="HTML")


# =========================================================
# BROADCAST
# =========================================================

from telegram.error import ChatMigrated, TimedOut, NetworkError

BROADCAST_WORKERS = 20     # messages sent at the same time
BROADCAST_PAUSE = 0.6      # each worker rests this long after a message (about 30 messages/second in total)
_BC_TABLE_READY = [False]
_OC_PRE_READY = [False]
OC_PREAPPROVE_DAYS = 7


def _oc_pre_table():
    if not _OC_PRE_READY[0]:
        with db() as con:
            con.execute(
                "CREATE TABLE IF NOT EXISTS oc_preapproved(chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
                "ts INTEGER NOT NULL, PRIMARY KEY(chat_id, user_id))"
            )
        _OC_PRE_READY[0] = True


def oc_preapprove(chat_id, user_id):
    """The bot owner invited this person: their join request is accepted automatically."""
    try:
        _oc_pre_table()
        with db() as con:
            con.execute(
                "INSERT OR REPLACE INTO oc_preapproved(chat_id, user_id, ts) VALUES (?, ?, ?)",
                (chat_id, user_id, int(time.time())),
            )
    except sqlite3.Error:
        log.exception("Could not store the pre-approval")


def oc_take_preapproved(chat_id, user_id):
    try:
        _oc_pre_table()
        with db() as con:
            row = con.execute(
                "SELECT ts FROM oc_preapproved WHERE chat_id=? AND user_id=?", (chat_id, user_id)
            ).fetchone()
            if not row:
                return False
            con.execute("DELETE FROM oc_preapproved WHERE chat_id=? AND user_id=?", (chat_id, user_id))
        return int(time.time()) - row["ts"] <= OC_PREAPPROVE_DAYS * 86400
    except sqlite3.Error:
        return False


def _bc_table():
    if not _BC_TABLE_READY[0]:
        with db() as con:
            con.execute("CREATE TABLE IF NOT EXISTS bc_dead_users(user_id INTEGER PRIMARY KEY, reason TEXT, ts INTEGER)")
        _BC_TABLE_READY[0] = True


def bc_dead_ids():
    try:
        _bc_table()
        with db() as con:
            return {r[0] for r in con.execute("SELECT user_id FROM bc_dead_users").fetchall()}
    except sqlite3.Error:
        return set()


def bc_mark_dead(user_ids, reason=""):
    if not user_ids:
        return
    try:
        _bc_table()
        with db() as con:
            con.executemany(
                "INSERT OR REPLACE INTO bc_dead_users(user_id, reason, ts) VALUES (?, ?, ?)",
                [(uid, reason[:100], int(time.time())) for uid in user_ids],
            )
    except sqlite3.Error:
        log.exception("Could not store unreachable users")


def bc_unmark_dead(user_id):
    _bc_table()
    with db() as con:
        con.execute("DELETE FROM bc_dead_users WHERE user_id=?", (user_id,))


def _bc_migrate(old_id, new_id):
    try:
        with db() as con:
            row = con.execute("SELECT chat_type, title FROM known_chats WHERE chat_id=?", (old_id,)).fetchone()
            con.execute("DELETE FROM known_chats WHERE chat_id=?", (old_id,))
            if row:
                con.execute(
                    "INSERT OR REPLACE INTO known_chats(chat_id, chat_type, title) VALUES (?, ?, ?)",
                    (new_id, "supergroup", row["title"]),
                )
        _KNOWN_CHAT_IDS.discard(old_id)
    except sqlite3.Error:
        log.exception("Could not update migrated chat")


_BC_NO_RIGHTS = ("not enough rights", "have no rights", "need administrator rights", "chat_write_forbidden",
                 "topic_closed", "chat_restricted", "can't write", "send messages")


async def broadcast_send(context, target, text, source):
    """Returns (status, reason). status: 'ok', 'gone' (blocked user / bot removed), 'norights' or 'fail'."""
    last = ""
    for attempt in range(3):
        try:
            if source is not None:
                await context.bot.copy_message(
                    chat_id=target, from_chat_id=source.chat_id, message_id=source.message_id,
                )
            else:
                await context.bot.send_message(chat_id=target, text=text)
            return "ok", ""
        except RetryAfter as exc:
            last = "flood wait"
            await asyncio.sleep(retry_seconds(exc) + 0.5)
        except ChatMigrated as exc:
            _bc_migrate(target, exc.new_chat_id)
            target = exc.new_chat_id
        except (TimedOut, NetworkError) as exc:
            last = str(exc) or "network timeout"
            await asyncio.sleep(1 + attempt)
        except Forbidden as exc:
            low = str(exc).lower()
            if any(k in low for k in _BC_NO_RIGHTS):
                return "norights", str(exc)
            return "gone", str(exc)
        except BadRequest as exc:
            low = str(exc).lower()
            if any(k in low for k in ("chat not found", "user not found", "peer_id_invalid", "user_is_bot")):
                return "gone", str(exc)
            if any(k in low for k in _BC_NO_RIGHTS):
                return "norights", str(exc)
            return "fail", str(exc)
        except TelegramError as exc:
            return "fail", str(exc)
    return "fail", last


async def _broadcast_run(context, chat_id, status_message, targets, text, source, skipped):
    started = time.monotonic()
    total = len(targets)
    stats = {"dm": [0, 0], "group": [0, 0], "channel": [0, 0]}
    counts = {"blocked": 0, "removed": 0, "norights": 0, "other": 0}
    samples = []
    dead_users = []
    state = {"done": 0, "edit": 0.0}
    sem = asyncio.Semaphore(BROADCAST_WORKERS)

    async def progress():
        now = time.monotonic()
        if now - state["edit"] < 4:
            return
        state["edit"] = now
        try:
            await status_message.edit_text(
                fx_format("📣 Broadcast running...\nSent : %d / %d" % (state["done"], total), "HTML"),
                parse_mode="HTML",
            )
        except TelegramError:
            pass

    async def worker(target, kind):
        async with sem:
            try:
                status, reason = await broadcast_send(context, target, text, source)
            except Exception as exc:  # one bad chat must never stop the broadcast
                status, reason = "fail", str(exc)
            await asyncio.sleep(BROADCAST_PAUSE)
        if status == "ok":
            stats[kind][0] += 1
        else:
            stats[kind][1] += 1
            if status == "gone":
                if kind == "dm":
                    counts["blocked"] += 1
                    dead_users.append(target)
                else:
                    counts["removed"] += 1
                    forget_chat(target)
            elif status == "norights":
                counts["norights"] += 1
            else:
                counts["other"] += 1
                if reason and len(samples) < 3 and reason not in samples:
                    samples.append(reason[:80])
        state["done"] += 1
        await progress()

    await asyncio.gather(*(worker(t, k) for t, k in targets))
    bc_mark_dead(dead_users, "blocked")

    lines = [
        "📣 Broadcast finished",
        f"DMs : ✅ {stats['dm'][0]}   ❌ {stats['dm'][1]}",
        f"Groups : ✅ {stats['group'][0]}   ❌ {stats['group'][1]}",
        f"Channels : ✅ {stats['channel'][0]}   ❌ {stats['channel'][1]}",
    ]
    if skipped:
        lines.append(f"Skipped (blocked the bot earlier) : {skipped}")
    if counts["blocked"]:
        lines.append(f"Blocked / inactive users : {counts['blocked']}")
    if counts["removed"]:
        lines.append(f"Bot removed from chat : {counts['removed']}")
    if counts["norights"]:
        lines.append(f"No right to send : {counts['norights']}")
    if counts["other"]:
        lines.append(f"Other errors : {counts['other']}")
        for sample in samples:
            lines.append("• " + _html.escape(sample, quote=False))
    lines.append(f"Time : {int(time.monotonic() - started)} sec")
    report = fx_format("\n".join(lines), "HTML")
    try:
        await status_message.edit_text(report, parse_mode="HTML")
    except TelegramError:
        try:
            await context.bot.send_message(chat_id, report, parse_mode="HTML")
        except TelegramError:
            pass


async def jr_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    msg = update.effective_message
    if not user or not msg or not jr_is_bot_manager(user.id):
        await jr_safe_reply(update, "❌ You are not authorized.")
        return

    source = msg.reply_to_message
    parts = (msg.text or "").split(None, 1)
    text = parts[1].strip() if len(parts) > 1 else ""
    if source is None and not text:
        await jr_safe_reply(
            update,
            "Usage: /broadcast Your message\nOr reply to any message with /broadcast.",
        )
        return

    with jr_db_connection() as conn:
        user_rows = conn.execute("SELECT user_id FROM users").fetchall()
    with db() as con:
        chat_rows = con.execute("SELECT chat_id, chat_type FROM known_chats").fetchall()

    dead = bc_dead_ids()
    targets = []
    seen = set()
    skipped = 0
    for row in user_rows:
        uid = row["user_id"]
        if uid in seen:
            continue
        seen.add(uid)
        if uid in dead:
            skipped += 1
            continue
        targets.append((uid, "dm"))
    for row in chat_rows:
        targets.append((row["chat_id"], "channel" if row["chat_type"] == "channel" else "group"))

    status_message = await fx_reply(msg, "📣 Broadcast started...\nTargets : %d" % len(targets))
    # Runs in the background: the bot stays responsive and many messages are sent at the same time.
    task = asyncio.create_task(
        _broadcast_run(context, msg.chat_id, status_message, targets, text, source, skipped)
    )
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)


# =========================================================
# BOT BLOCKLIST COMMANDS
# =========================================================

async def jr_ban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not jr_is_bot_manager(user.id):
        await jr_safe_reply(update, "❌ You are not authorized.")
        return

    if not context.args and not (update.effective_message and update.effective_message.reply_to_message):
        await jr_safe_reply(update, "Usage: /joinban @username or USER_ID [reason]  (or reply to the user's message)")
        return

    found = await get_target(update, context)
    if found is None or not getattr(found, "id", None):
        await jr_safe_reply(update, "❌ I have not seen that username yet. Use the user ID or reply to their message.")
        return
    target_id = found.id

    msg_now = update.effective_message
    replying = bool(msg_now and msg_now.reply_to_message)
    reason = " ".join(context.args if replying else context.args[1:]).strip()
    jr_ban_user(target_id, reason)
    await jr_safe_reply(
        update,
        f"🚫 User <code>{target_id}</code> added to the bot blocklist.",
        parse_mode="HTML",
    )


async def jr_unban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not jr_is_bot_manager(user.id):
        await jr_safe_reply(update, "❌ You are not authorized.")
        return

    if not context.args and not (update.effective_message and update.effective_message.reply_to_message):
        await jr_safe_reply(update, "Usage: /joinunban @username or USER_ID  (or reply to the user's message)")
        return

    found = await get_target(update, context)
    if found is None or not getattr(found, "id", None):
        await jr_safe_reply(update, "❌ I have not seen that username yet. Use the user ID or reply to their message.")
        return
    target_id = found.id

    removed = jr_unban_user(target_id)
    if removed:
        await jr_safe_reply(
            update,
            f"✅ User <code>{target_id}</code> removed from the bot blocklist.",
            parse_mode="HTML",
        )
    else:
        await jr_safe_reply(update, "User was not on the bot blocklist.")


