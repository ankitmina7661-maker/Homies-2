# Homies Management Bot - database part.
# Loaded automatically by main.py - do not run this file directly.
# ==================================================
# DATABASE
# ==================================================

def db():
    con = sqlite3.connect(DB_FILE, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA synchronous=NORMAL")
    except sqlite3.Error:
        pass
    return con


def init_db():
    with db() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript("""
        CREATE TABLE IF NOT EXISTS settings (
            chat_id INTEGER NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL DEFAULT '',
            PRIMARY KEY(chat_id, key)
        );

        CREATE TABLE IF NOT EXISTS warns (
            chat_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(chat_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS filters (
            chat_id INTEGER NOT NULL,
            keyword TEXT NOT NULL,
            reply TEXT NOT NULL DEFAULT '',
            reply_type TEXT NOT NULL DEFAULT 'text',
            file_id TEXT NOT NULL DEFAULT '',
            caption TEXT NOT NULL DEFAULT '',
            PRIMARY KEY(chat_id, keyword)
        );

        CREATE TABLE IF NOT EXISTS notes (
            chat_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            content TEXT NOT NULL,
            PRIMARY KEY(chat_id, name)
        );

        CREATE TABLE IF NOT EXISTS blacklist (
            chat_id INTEGER NOT NULL,
            word TEXT NOT NULL,
            PRIMARY KEY(chat_id, word)
        );

        CREATE TABLE IF NOT EXISTS ban_counts (
            chat_id INTEGER NOT NULL,
            admin_id INTEGER NOT NULL,
            target_id INTEGER NOT NULL,
            PRIMARY KEY(chat_id, admin_id, target_id)
        );

        CREATE TABLE IF NOT EXISTS bot_promoted (
            chat_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            promoted_by INTEGER,
            PRIMARY KEY(chat_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS known_users (
            username TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_known_users_id ON known_users(user_id);

        CREATE TABLE IF NOT EXISTS approved (
            chat_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (chat_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS night_state (
            chat_id INTEGER PRIMARY KEY,
            locked INTEGER NOT NULL DEFAULT 0,
            saved TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS known_chats (
            chat_id INTEGER PRIMARY KEY,
            chat_type TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS vc_state (
            chat_id INTEGER PRIMARY KEY,
            started_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS vc_seen (
            chat_id INTEGER NOT NULL,
            message_id INTEGER NOT NULL,
            kind TEXT NOT NULL,
            seen_at INTEGER NOT NULL,
            PRIMARY KEY(chat_id, message_id, kind)
        );
        """)
        # Dedupe records older than 7 days are no longer needed.
        con.execute("DELETE FROM vc_seen WHERE seen_at < ?", (int(time.time()) - 7 * 86400,))
        columns = {row["name"] for row in con.execute("PRAGMA table_info(filters)").fetchall()}
        for column, definition in (("reply_type", "TEXT NOT NULL DEFAULT 'text'"), ("file_id", "TEXT NOT NULL DEFAULT ''"), ("caption", "TEXT NOT NULL DEFAULT ''")):
            if column not in columns:
                con.execute(f"ALTER TABLE filters ADD COLUMN {column} {definition}")


def get_setting(chat_id, key, default=""):
    with db() as con:
        row = con.execute(
            "SELECT value FROM settings WHERE chat_id=? AND key=?",
            (chat_id, key),
        ).fetchone()
    return row["value"] if row else default


def set_setting(chat_id, key, value):
    with db() as con:
        con.execute("""
            INSERT INTO settings(chat_id, key, value)
            VALUES (?, ?, ?)
            ON CONFLICT(chat_id, key)
            DO UPDATE SET value=excluded.value
        """, (chat_id, key, str(value)))


# ==================================================
# GENERAL HELPERS
# ==================================================

async def is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    user = update.effective_user
    chat = update.effective_chat

    if not msg or not user or not chat:
        return False

    if OWNER_ID and user.id == OWNER_ID:
        return True

    if chat.type == "private":
        return bool(OWNER_ID and user.id == OWNER_ID)

    try:
        status = await member_status(context, chat.id, user.id)
        return status in ("administrator", "creator", "owner")
    except TelegramError:
        return False


async def require_admin(update, context):
    if not await is_admin(update, context):
        await fx_reply(update.effective_message, 
            "❌ Only group administrators can use this command."
        )
        return False
    return True


async def is_authorized(update, context):
    """Group admin (incl. OWNER_ID) or configured bot manager."""
    user = update.effective_user
    if not user:
        return False
    if jr_is_bot_manager(user.id):
        return True
    return await is_admin(update, context)


async def require_authorized(update, context):
    if not await is_authorized(update, context):
        await fx_reply(update.effective_message, 
            "❌ Only group administrators or bot managers can use this command."
        )
        return False
    return True


async def bot_can_restrict(chat, context):
    try:
        me = await context.bot.get_chat_member(
            chat.id, context.bot.id
        )
        return me.status == "creator" or (
            me.status == "administrator" and me.can_restrict_members
        )
    except TelegramError:
        return False


async def find_admin_by_username(context, chat, username):
    if chat is None or chat.type == "private":
        return None
    try:
        for member in await context.bot.get_chat_administrators(chat.id):
            remember_user(member.user)
            if (member.user.username or "").lower() == username.lower():
                return member.user.id
    except TelegramError:
        pass
    return None


class KnownTarget:
    """Minimal stand-in for a user the bot can only act on by ID."""

    def __init__(self, user_id, username=None):
        self.id = user_id
        self.username = username
        self.first_name = username or str(user_id)
        self.full_name = username or str(user_id)
        self.is_bot = False


async def resolve_user_target(context, chat, user_id, username=None):
    if chat is not None and chat.type != "private":
        try:
            return (await context.bot.get_chat_member(chat.id, user_id)).user
        except TelegramError:
            pass
    try:
        return await context.bot.get_chat(user_id)
    except TelegramError:
        return KnownTarget(user_id, username)


async def get_target(update, context):
    msg = update.effective_message

    if msg.reply_to_message and msg.reply_to_message.from_user:
        return msg.reply_to_message.from_user

    # A member picked by name (also for people without a username): Telegram attaches their ID to the text.
    for ent in (getattr(msg, "entities", None) or ()):
        mentioned = getattr(ent, "user", None)
        if getattr(ent, "type", "") == "text_mention" and mentioned is not None:
            remember_user(mentioned)
            return mentioned

    if not context.args:
        return None

    value = context.args[0].strip()
    if not (value.startswith("@") or value.lstrip("-").isdigit()):
        # The user may come after other words, e.g. /tmute 10m @name
        for other in context.args[1:]:
            other = other.strip()
            if other.startswith("@") and len(other) > 2:
                value = other
                break
    username = None

    if value.startswith("@"):
        username = value.lstrip("@")
        uid = lookup_username(value)
        if uid is None:
            uid = await find_admin_by_username(context, update.effective_chat, username)
        if uid is None:
            # Not seen by this bot yet: only public channels and groups can be found this way.
            try:
                return await context.bot.get_chat(value)
            except TelegramError:
                return None
    elif value.isdigit():
        uid = int(value)
    elif value.startswith("-") and value[1:].isdigit():
        try:
            return await context.bot.get_chat(int(value))
        except TelegramError:
            return None
    else:
        return None

    return await resolve_user_target(context, update.effective_chat, uid, username)


def target_id(target):
    return getattr(target, "id", None)


def target_name(target):
    return (
        getattr(target, "full_name", None)
        or getattr(target, "first_name", None)
        or getattr(target, "username", None)
        or str(target_id(target) or "User")
    )


def duration_seconds(value):
    """Examples: 30s, 15m, 2h, 3d"""
    match = re.fullmatch(r"(\d+)(s|m|h|d)", value.lower())
    if not match:
        return None

    amount = int(match.group(1))
    unit = match.group(2)
    multiplier = {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit]
    seconds = amount * multiplier

    if seconds < 1 or seconds > 366 * 86400:
        return None
    return seconds


def user_link(user_id, name="User"):
    return f'<a href="tg://user?id={user_id}">{name}</a>'

# --------------------------------------------------
# Fast admin lookups (short cache keeps replies quick and RAM small)
# --------------------------------------------------

ADMIN_CACHE_TTL = 15
ADMIN_CACHE_MAX = 1500
_ADMIN_CACHE = {}


async def member_status(context, chat_id, user_id):
    """Chat-member status with a 15 s cache. Raises TelegramError like get_chat_member."""
    key = (chat_id, user_id)
    now = time.monotonic()
    hit = _ADMIN_CACHE.get(key)
    if hit and hit[0] > now:
        return hit[1]
    member = await context.bot.get_chat_member(chat_id, user_id)
    if len(_ADMIN_CACHE) >= ADMIN_CACHE_MAX:
        for old_key in [k for k, v in _ADMIN_CACHE.items() if v[0] <= now]:
            _ADMIN_CACHE.pop(old_key, None)
        if len(_ADMIN_CACHE) >= ADMIN_CACHE_MAX:
            _ADMIN_CACHE.clear()
    _ADMIN_CACHE[key] = (now + ADMIN_CACHE_TTL, member.status)
    return member.status


def forget_member_status(chat_id, user_id):
    _ADMIN_CACHE.pop((chat_id, user_id), None)


def user_tag(user):
    """@username when there is one, otherwise a clickable name. Safe for HTML."""
    username = getattr(user, "username", None)
    if username:
        return "@" + _html.escape(username)
    name = (
        getattr(user, "full_name", None)
        or getattr(user, "first_name", None)
        or str(getattr(user, "id", "Admin"))
    )
    return user_link(getattr(user, "id", 0), _html.escape(name))


# --------------------------------------------------
# Groups and channels the bot is in (used by /broadcast)
# --------------------------------------------------

_KNOWN_CHAT_IDS = set()


def remember_chat(chat):
    if not chat or chat.type == "private" or chat.id in _KNOWN_CHAT_IDS:
        return
    try:
        with db() as con:
            con.execute(
                "INSERT INTO known_chats(chat_id, chat_type, title) VALUES (?, ?, ?) "
                "ON CONFLICT(chat_id) DO UPDATE SET chat_type=excluded.chat_type, title=excluded.title",
                (chat.id, chat.type, chat.title or ""),
            )
        _KNOWN_CHAT_IDS.add(chat.id)
    except sqlite3.Error:
        log.exception("Could not remember chat %s", chat.id)


def forget_chat(chat_id):
    _KNOWN_CHAT_IDS.discard(chat_id)
    try:
        with db() as con:
            con.execute("DELETE FROM known_chats WHERE chat_id=?", (chat_id,))
    except sqlite3.Error:
        log.exception("Could not forget chat %s", chat_id)


# --------------------------------------------------
# @username -> user ID memory (Telegram does not let bots look usernames up)
# --------------------------------------------------

_USER_NAME_CACHE = {}


def remember_user(user):
    if user is None or not getattr(user, "id", None) or user.id == 1087968824:
        return
    name = (getattr(user, "username", None) or "").lower()
    if _USER_NAME_CACHE.get(user.id) == name:
        return
    try:
        with db() as con:
            con.execute("DELETE FROM known_users WHERE user_id=?", (user.id,))
            if name:
                con.execute(
                    "INSERT OR REPLACE INTO known_users(username, user_id) VALUES (?, ?)",
                    (name, user.id),
                )
    except sqlite3.Error:
        log.exception("Could not remember user %s", user.id)
        return
    if len(_USER_NAME_CACHE) > 20000:
        _USER_NAME_CACHE.clear()
    _USER_NAME_CACHE[user.id] = name


def remember_message_users(msg):
    try:
        remember_user(msg.from_user)
        if msg.reply_to_message:
            remember_user(msg.reply_to_message.from_user)
        for new_user in (msg.new_chat_members or ()):
            remember_user(new_user)
        remember_user(msg.left_chat_member)
    except Exception:
        log.exception("remember_message_users failed")


def lookup_username(value):
    name = (value or "").strip().lstrip("@").lower()
    if not re.fullmatch(r"[a-z0-9_]{3,32}", name):
        return None
    try:
        with db() as con:
            row = con.execute("SELECT user_id FROM known_users WHERE username=?", (name,)).fetchone()
    except sqlite3.Error:
        return None
    if row:
        return row["user_id"]
    try:
        with jr_db_connection() as conn:
            row = conn.execute("SELECT user_id FROM users WHERE lower(username)=?", (name,)).fetchone()
    except Exception:
        return None
    return row["user_id"] if row else None


_BAN_ACTORS = {}


def note_ban_actor(chat_id, target_id_value, actor):
    """Remember who ran a bot ban so the 'A banned B' message can name them."""
    if actor is None:
        return
    now = time.monotonic()
    if len(_BAN_ACTORS) > 200:
        for key in [k for k, v in _BAN_ACTORS.items() if v[0] <= now]:
            _BAN_ACTORS.pop(key, None)
        if len(_BAN_ACTORS) > 200:
            _BAN_ACTORS.clear()
    _BAN_ACTORS[(chat_id, target_id_value)] = (now + 60, actor)


def take_ban_actor(chat_id, target_id_value):
    item = _BAN_ACTORS.pop((chat_id, target_id_value), None)
    if item and item[0] > time.monotonic():
        return item[1]
    return None


def retry_seconds(exc):
    value = getattr(exc, "retry_after", 1)
    if isinstance(value, timedelta):
        value = value.total_seconds()
    try:
        return min(float(value), 30.0)
    except (TypeError, ValueError):
        return 1.0



async def safe_delete(context, chat_id, message_id):
    try:
        await context.bot.delete_message(chat_id, message_id)
        return True
    except TelegramError:
        return False


async def log_action(chat_id, context, text):
    log_chat = get_setting(chat_id, "log_chat", "")
    if not log_chat:
        return

    try:
        await context.bot.send_message(
            chat_id=int(log_chat),
            text=fx_format(f"📝 Action Log\n{text}", "HTML"),
            parse_mode="HTML",
        )
    except (TelegramError, ValueError):
        pass


# --------------------------------------------------
# Action log (/setlog): every moderation action as "@admin [id] banned @user [id]"
# --------------------------------------------------

def log_who(person):
    """'@username [id]' (or 'Full Name [id]' without a username). Accepts a user object, a user ID or 'bot'."""
    if person is None:
        return "Anonymous admin"
    if isinstance(person, str):
        return "🤖 Bot"
    uid = person if isinstance(person, int) else getattr(person, "id", None)
    username = "" if isinstance(person, int) else (getattr(person, "username", None) or "")
    name = "" if isinstance(person, int) else (
        getattr(person, "full_name", None) or getattr(person, "first_name", None) or getattr(person, "title", None) or ""
    )
    if uid is None:
        return _html.escape(str(name or "Unknown"), quote=False)
    if uid == GROUP_ANONYMOUS_BOT_ID:
        return "Anonymous admin"
    if not isinstance(person, int):
        remember_user(person)
    if not username:
        try:
            with db() as con:
                row = con.execute("SELECT username FROM known_users WHERE user_id=?", (uid,)).fetchone()
            if row and row["username"]:
                username = row["username"]
        except sqlite3.Error:
            pass
    if username:
        label = "@" + _html.escape(username, quote=False)
    elif name and str(name) != str(uid):
        label = user_link(uid, _html.escape(str(name), quote=False))
    else:
        label = user_link(uid, "User")
    return "%s [<code>%s</code>]" % (label, uid)


def msg_link(chat_id, message_id):
    s = str(chat_id)
    if s.startswith("-100"):
        return "https://t.me/c/%s/%s" % (s[4:], message_id)
    return ""


class BotContext:
    """Tiny stand-in for the handler context, for code that only has the bot object."""
    def __init__(self, bot):
        self.bot = bot


async def log_resolve(context, chat_id, person):
    """When only a user ID is known, look the person up so the log shows @username (or the name)."""
    if not isinstance(person, int) or person == GROUP_ANONYMOUS_BOT_ID:
        return person
    try:
        member = await context.bot.get_chat_member(chat_id, person)
        if member is not None and getattr(member, "user", None) is not None:
            return member.user
    except TelegramError:
        pass
    try:
        chat = await context.bot.get_chat(person)
        if chat is not None:
            return chat
    except TelegramError:
        pass
    return person


async def log_event(context, chat_id, dot, title, actor, target=None, verb="", detail=""):
    """Send one line to the log chat set with /setlog. Never raises."""
    try:
        log_chat = get_setting(chat_id, "log_chat", "")
        if not log_chat:
            return
        actor = await log_resolve(context, chat_id, actor)
        target = await log_resolve(context, chat_id, target)
        line = log_who(actor) + " " + _html.escape(verb, quote=False)
        if target is not None:
            line += " " + log_who(target)
        parts = [line]
        if detail:
            parts.append(detail)
        group = chat_id
        try:
            with db() as con:
                row = con.execute("SELECT title FROM known_chats WHERE chat_id=?", (chat_id,)).fetchone()
            if row and row["title"]:
                group = _html.escape(row["title"], quote=False)
        except sqlite3.Error:
            pass
        parts.append("💬 Group : %s [<code>%s</code>]" % (group, chat_id))
        now = datetime.now(timezone.utc) + timedelta(minutes=330)
        parts.append("🕒 " + now.strftime("%d %b %Y, %I:%M %p") + " IST")
        text = "%s ✦ <b>%s</b> ✦\n<blockquote>%s</blockquote>" % (dot, sc(title), "\n".join(parts))
        await context.bot.send_message(int(log_chat), text, parse_mode="HTML", disable_web_page_preview=True)
    except Exception as exc:
        log.warning("Action log could not be sent: %s", exc)


async def log_member_changes(update, context):
    """Logs bans, unbans, mutes, unmutes, promotions and demotions made from Telegram's own menu."""
    ch = update.chat_member
    if not ch or not ch.from_user:
        return
    actor = ch.from_user
    target = ch.new_chat_member.user
    if actor.id == context.bot.id or actor.id == target.id:
        return  # the bot logs its own actions itself; self-actions (join/leave) are not logged
    chat_id = update.effective_chat.id
    if not get_setting(chat_id, "log_chat", ""):
        return
    old, new = ch.old_chat_member, ch.new_chat_member

    def st(member):
        raw = getattr(member, "status", "")
        return str(getattr(raw, "value", raw))

    def muted(member):
        return st(member) == "restricted" and getattr(member, "can_send_messages", True) is False

    os_, ns = st(old), st(new)
    until = getattr(new, "until_date", None)
    detail = ("Until : %s" % until.strftime("%d %b %Y, %I:%M %p UTC")) if until else ""
    if ns == "kicked" and os_ != "kicked":
        await log_event(context, chat_id, "🔴", "Banned", actor, target, "banned", detail)
    elif os_ == "kicked" and ns != "kicked":
        await log_event(context, chat_id, "🟢", "Unbanned", actor, target, "unbanned")
    elif muted(new) and not muted(old):
        await log_event(context, chat_id, "🟠", "Muted", actor, target, "muted", detail)
    elif muted(old) and not muted(new) and ns in ("member", "restricted"):
        await log_event(context, chat_id, "🟢", "Unmuted", actor, target, "unmuted")
    elif ns == "administrator" and os_ != "administrator":
        await log_event(context, chat_id, "🟣", "Promoted", actor, target, "promoted")
    elif os_ == "administrator" and ns != "administrator":
        await log_event(context, chat_id, "🟣", "Demoted", actor, target, "demoted")



async def check_target(update, context, target):
    msg = update.effective_message
    chat = update.effective_chat
    actor = update.effective_user

    if not target or not target_id(target):
        await fx_reply(msg, 
            "❌ User not found. Reply to the user's message, or use their @username or user ID.\n"
            "Telegram does not let a bot look up a member it has never seen: if that person has not written in the group yet, "
            "reply to their message or ask them to send one message once."
        )
        return False

    if target_id(target) == context.bot.id:
        await fx_reply(msg, "❌ I cannot perform this action on myself.")
        return False

    if actor and target_id(target) == actor.id:
        await fx_reply(msg, "❌ You cannot perform this action on yourself.")
        return False

    if chat.type != "private":
        try:
            member = await context.bot.get_chat_member(
                chat.id, target_id(target)
            )
            if member.status in ("administrator", "creator", "owner"):
                await fx_reply(msg, "❌ You cannot target another administrator with this command.")
                return False
        except TelegramError:
            pass

    return True


BAN_LIMIT = max(1, _env_int("BAN_LIMIT", 5))


async def notify_admins_demoted(context, chat_id, demoted_user_id, demoted_tag):
    """Tag every other admin in the group about the automatic demotion."""
    mentions = []
    try:
        for member in await context.bot.get_chat_administrators(chat_id):
            user = member.user
            if user.is_bot or user.id == demoted_user_id:
                continue
            mentions.append(user_tag(user))
    except TelegramError as exc:
        log.warning("Could not list admins for the demotion alert: %s", exc)

    chunks = [mentions[i:i + 15] for i in range(0, len(mentions), 15)] or [[]]
    for index, chunk in enumerate(chunks):
        if index == 0:
            text = (
                "⚠️ Admin Demoted\n"
                f"{demoted_tag} was demoted after banning {BAN_LIMIT} members."
            )
            if chunk:
                text += "\nAttention : " + " ".join(chunk)
        else:
            text = "⚠️ Attention\n" + " ".join(chunk)
        try:
            await context.bot.send_message(chat_id, fx_format(text, "HTML"), parse_mode="HTML")
        except TelegramError as exc:
            log.warning("Demotion alert failed: %s", exc)


async def record_ban(chat_id, admin_id, target_id_value, context):
    """Count distinct bans per admin, announce the count, demote at the limit."""
    try:
        await _record_ban(chat_id, admin_id, target_id_value, context)
    except Exception:
        log.exception("record_ban failed")


async def _record_ban(chat_id, admin_id, target_id_value, context):
    actor = None
    try:
        actor = await context.bot.get_chat_member(chat_id, admin_id)
    except TelegramError:
        pass
    is_owner = bool(actor and actor.status == "creator")
    tag = user_tag(actor.user) if actor else user_link(admin_id, str(admin_id))

    with db() as con:
        cur = con.execute(
            "INSERT OR IGNORE INTO ban_counts(chat_id, admin_id, target_id) "
            "VALUES (?, ?, ?)",
            (chat_id, admin_id, target_id_value),
        )
        is_new = cur.rowcount == 1
        row = con.execute(
            "SELECT COUNT(*) AS n FROM ban_counts "
            "WHERE chat_id=? AND admin_id=?",
            (chat_id, admin_id),
        ).fetchone()
    count = row["n"] if row else 0

    if is_new:
        text = (
            "🔨 Ban Alert\n"
            f"{tag} has banned {count} member{'s' if count != 1 else ''} so far."
        )
        if not is_owner:
            text += f"\nBan limit : {count}/{BAN_LIMIT}"
        try:
            await context.bot.send_message(chat_id, fx_format(text, "HTML"), parse_mode="HTML")
        except TelegramError as exc:
            log.warning("Ban notice failed: %s", exc)

    if is_owner or count < BAN_LIMIT:
        return

    try:
        await context.bot.promote_chat_member(
            chat_id,
            admin_id,
            can_manage_chat=False,
            can_delete_messages=False,
            can_manage_video_chats=False,
            can_restrict_members=False,
            can_promote_members=False,
            can_change_info=False,
            can_invite_users=False,
            can_pin_messages=False,
            can_post_stories=False,
            can_edit_stories=False,
            can_delete_stories=False,
        )
    except TelegramError as exc:
        log.warning("Auto-demote failed: %s", exc)
        try:
            await context.bot.send_message(
                chat_id,
                fx_format(
                    f"⚠️ Admin {tag} banned {BAN_LIMIT} members, but I could not demote them. "
                    "Telegram lets me demote only admins that were promoted through this bot.",
                    "HTML",
                ),
                parse_mode="HTML",
            )
        except TelegramError:
            pass
        return

    forget_member_status(chat_id, admin_id)
    with db() as con:
        con.execute("DELETE FROM ban_counts WHERE chat_id=? AND admin_id=?", (chat_id, admin_id))
        con.execute("DELETE FROM bot_promoted WHERE chat_id=? AND user_id=?", (chat_id, admin_id))
    await notify_admins_demoted(context, chat_id, admin_id, tag)


async def track_native_ban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Count bans an admin makes from Telegram's own menu, not only through bot commands."""
    member = update.chat_member
    if member:
        forget_member_status(update.effective_chat.id, member.new_chat_member.user.id)
        remember_user(member.new_chat_member.user)
        remember_user(member.from_user)
    if not member or not member.from_user:
        return
    if member.from_user.is_bot or member.from_user.id == member.new_chat_member.user.id:
        return
    if member.new_chat_member.status == "kicked" and member.old_chat_member.status != "kicked":
        await record_ban(update.effective_chat.id, member.from_user.id, member.new_chat_member.user.id, context)


