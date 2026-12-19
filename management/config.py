# Homies Management Bot - config part.
# Loaded automatically by main.py - do not run this file directly.
# ==================================================
#  𝐅ᴜsɪᴏɴ <||> — CONFIGURATION
# ==================================================

def _load_local_env_file():
    """Optional: read KEY=VALUE lines from 'bot.env' or '.env' placed next to this script.

    Useful on Pydroid 3 where setting real environment variables is awkward.
    Real environment variables always win over the file. No extra dependency.
    """
    base = os.path.dirname(os.path.abspath(__file__))
    for filename in ("bot.env", ".env"):
        try:
            with open(os.path.join(base, filename), "r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, value = line.split("=", 1)
                    key = key.strip()
                    value = value.strip().strip('"').strip("'")
                    if key and key not in os.environ:
                        os.environ[key] = value
        except OSError:
            pass


def _env_int(name, default):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        raise SystemExit("Environment variable %s must be an integer." % name)


_load_local_env_file()

# Secrets / configuration come from the environment (never hardcode the token).
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
OWNER_ID = _env_int("OWNER_ID", 8485299821)
BOT_NAME = "Homies Management Bot"
DB_FILE = os.environ.get("DB_FILE", "homies_data.db")
if "DB_FILE" not in os.environ and not os.path.isfile(DB_FILE) and os.path.isfile("fusion_data.db"):
    DB_FILE = "fusion_data.db"   # keep using the old database file if it already exists

# /start and /help menu pictures: upload these JPG files into the repo, next to main.py.
START_PHOTO = os.environ.get("START_PHOTO", "start.jpg")   # picture of the /start (main) menu
HELP_PHOTO = os.environ.get("HELP_PHOTO", "help.jpg")      # picture of the Help menu (if missing, start.jpg is used)
OWNER_USERNAME = "ankit_x_x_1"
SOURCE_CODE_URL = "https://t.me/ankit_x_x_1"               # "Source Code" button opens this
SUPPORT_URL = os.environ.get("SUPPORT_URL", "https://t.me/ankit_x_x_1")  # "Support" button

WARN_LIMIT = 5
FLOOD_LIMIT = 6
FLOOD_SECONDS = 8

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger(BOT_NAME)

user_messages = defaultdict(lambda: deque())
flood_locks = set()


# ==================================================
# PREMIUM MESSAGE DESIGN (small caps + coloured frames)
# ==================================================

SC_MAP = str.maketrans(
    "abcdefghijklmnopqrstuvwxyz",
    "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ",
)
# Never restyle: HTML entities, {placeholders}, /commands, quoted text, `code`, links, @usernames.
_SC_SKIP = re.compile(
    r"(&#?\w+;|\{[^}]*\}|(?<!\S)/\w+\S*|'[^']*'|\"[^\"]*\"|`[^`]*`|https?://\S+|@\w+)"
)


def sc(text):
    """Small-caps for plain text (commands, placeholders and quoted text stay untouched)."""
    parts = _SC_SKIP.split(text)
    return "".join(p if i % 2 else p.translate(SC_MAP) for i, p in enumerate(parts))


def sc_html(html_text):
    """Small-caps for HTML text; tag markup and <code>/<pre>/<a> content stay untouched."""
    out = []
    skip = 0
    for i, seg in enumerate(re.split(r"(<[^>]*>)", html_text)):
        if i % 2:
            low = seg.lower()
            if re.match(r"<(code|pre|a)[\s>]", low):
                skip += 1
            elif re.match(r"</(code|pre|a)>", low):
                skip = max(0, skip - 1)
            out.append(seg)
        else:
            out.append(seg if skip else sc(seg))
    return "".join(out)


_FX_KINDS = {
    "✅": ("🟢", "Success"), "❌": ("🔴", "Error"), "⚠": ("🟡", "Warning"),
    "🔨": ("🔴", "Banned"), "🚫": ("🔴", "Blocked"), "👢": ("🟠", "Kicked"),
    "🔇": ("🟠", "Muted"), "🔊": ("🟢", "Unmuted"), "🔒": ("🟠", "Locked"),
    "🔓": ("🟢", "Unlocked"), "📌": ("🔵", "Pinned"), "📣": ("🔵", "Announcement"),
    "⬆": ("🟣", "Promoted"), "🧹": ("🟤", "Purge"), "📜": ("🟣", "Rules"),
    "👮": ("🟣", "Admins"), "⚙": ("🔵", "Settings"), "📋": ("🔵", "List"),
    "🗒": ("🟤", "Notes"), "🚨": ("🔴", "Report"), "👋": ("🟢", "Welcome"),
    "📊": ("🔵", "Statistics"), "🛠": ("🟣", "Admin Panel"), "📝": ("🟣", "Log"),
    "🎨": ("🟣", "Design"), "🆔": ("🔵", "Telegram ID"), "🔎": ("🔵", "Details"),
}
_FX_KINDS = {k: (d, sc(l)) for k, (d, l) in _FX_KINDS.items()}
_FX_ERR_PREFIXES = (
    "could not", "cannot", "you cannot", "you need", "failed", "invalid", "the group owner",
    "use a duration", "the chat id", "user id must", "choose another", "this command only",
    "use this command", "the replied message", "unknown", "that user is not",
)
_FX_USAGE_PREFIXES = ("usage", "reply to", "provide a user")
_FX_TAG_RE = re.compile(r"</?(?:b|strong|i|em)>", re.I)
FX_SEP = "•┈┈┈┈•⌖•┈┈┈┈•"


import contextvars as _contextvars

_FX_LAST_KEY = _contextvars.ContextVar("fx_last_key", default=None)


def fx_format(text, parse_mode=None):
    """Turn a plain/HTML bot message into the premium framed design (returns HTML)."""
    text = (text or "").strip()
    if str(parse_mode or "").upper() != "HTML":
        text = _html.escape(text, quote=False)
    first = text.split(None, 1)[0] if text else ""
    kind = _FX_KINDS.get(first.replace("\ufe0f", ""))
    _FX_LAST_KEY.set(first.replace("\ufe0f", "") if kind else "")
    if kind:
        text = text[len(first):].strip()
    else:
        low = text.lower()
        if low.startswith(_FX_USAGE_PREFIXES):
            kind = ("🟣", sc("Usage"))
        elif low.startswith(_FX_ERR_PREFIXES):
            kind = ("🔴", sc("Error"))
        else:
            kind = ("🔵", sc("Info"))
    dot, label = kind
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    if not lines:
        return "%s ✦ <b>%s</b> ✦" % (dot, label)
    if len(lines) == 1:
        title, body = label, lines
    else:
        title = sc_html(_FX_TAG_RE.sub("", lines[0]).rstrip(":").strip())
        body = lines[1:]
    fmt = []
    for line in body:
        m = re.match(r"^[•\-]\s+(.*)$", line)
        if m:
            fmt.append("└┈➤ " + sc_html(m.group(1)))
        elif len(body) == 1:
            fmt.append("└┈➤ " + sc_html(line))
        else:
            fmt.append("◎ " + sc_html(line))
    tag = "blockquote expandable" if len(fmt) > 8 else "blockquote"
    out = "%s ✦ <b>%s</b> ✦\n<%s>%s</blockquote>" % (dot, title, tag, "\n".join(fmt))
    if len(lines) > 1:
        out += "\n" + FX_SEP
    return out


def fx_frame(dot, title_html, body_html):
    """Frame user-written content (rules, notes) without altering the content itself."""
    return "%s ✦ <b>%s</b> ✦\n<blockquote>%s</blockquote>" % (dot, title_html, body_html)


async def fx_reply(msg, text, parse_mode=None, **kwargs):
    styled = fx_format(text, parse_mode)
    if len(styled) <= 4096:
        try:
            fancy = custom_emoji_apply(styled)  # premium emojis (see /setemoji)
        except Exception as exc:
            log.warning("Premium emoji skipped: %s", exc)
            fancy = styled
        if fancy != styled:
            try:
                return await msg.reply_text(fancy, parse_mode="HTML", **kwargs)
            except BadRequest as exc:
                log.warning("Premium emoji reply rejected (%s); sending normal emojis.", exc)
        try:
            return await msg.reply_text(styled, parse_mode="HTML", **kwargs)
        except BadRequest as exc:
            log.warning("Styled reply rejected (%s); sending it unstyled.", exc)
    return await msg.reply_text(text, parse_mode=parse_mode, **kwargs)


def _help_block(dot, title, lines):
    body = "\n".join("└┈➤ " + sc_html(line) for line in lines)
    return "%s <b>%s</b>\n<blockquote>%s</blockquote>" % (dot, sc(title), body)


