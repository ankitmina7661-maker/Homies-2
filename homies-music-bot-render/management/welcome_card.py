# Homies Management Bot - welcome card part.
# Loaded automatically by main.py - do not run this file directly.
# ==================================================
# APPROVED USERS  (/approve /free /approved ...)  + /unpin /del
# ==================================================

def is_approved(chat_id, user_id):
    try:
        with db() as con:
            return con.execute(
                "SELECT 1 FROM approved WHERE chat_id=? AND user_id=?", (chat_id, user_id)
            ).fetchone() is not None
    except sqlite3.Error:
        return False


async def _approve_target(update, context):
    """Common checks for /approve and /free. Returns (target, chat) or (None, None)."""
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat:
        return None, None
    if chat.type == "private":
        await fx_reply(msg, "❌ This command only works in groups.")
        return None, None
    if not await require_admin(update, context):
        return None, None
    target = await get_target(update, context)
    if not target or not target_id(target):
        await fx_reply(
            msg,
            "❌ User not found. Reply to the user's message, or use their @username or user ID.\n"
            "Telegram does not let a bot look up a member it has never seen: if that person has not written in the group yet, "
            "reply to their message or ask them to send one message once.",
        )
        return None, None
    return target, chat


async def approve_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    target, chat = await _approve_target(update, context)
    if not target:
        return
    if target_id(target) == context.bot.id:
        await fx_reply(msg, "❌ I cannot approve myself.")
        return
    label = ("@" + target.username) if getattr(target, "username", None) else target_name(target)
    with db() as con:
        con.execute(
            "INSERT OR REPLACE INTO approved(chat_id, user_id, name) VALUES (?, ?, ?)",
            (chat.id, target_id(target), label[:64]),
        )
    await msg.reply_text(
        fx_format("✅ Approved\n%s is approved. Link, flood, lock and blacklist rules will not apply to them."
                  % user_tag(target), "HTML"),
        parse_mode="HTML",
    )
    await log_event(context, chat.id, "🟢", "Approved", update.effective_user, target, "approved")


async def unapprove_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    target, chat = await _approve_target(update, context)
    if not target:
        return
    with db() as con:
        cur = con.execute("DELETE FROM approved WHERE chat_id=? AND user_id=?", (chat.id, target_id(target)))
    if cur.rowcount:
        text = "✅ Approval removed\n%s is no longer approved." % user_tag(target)
    else:
        text = "❌ %s was not approved." % user_tag(target)
    await msg.reply_text(fx_format(text, "HTML"), parse_mode="HTML")
    if cur.rowcount:
        await log_event(context, chat.id, "🟠", "Approval removed", update.effective_user, target, "removed the approval of")


async def approved_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat:
        return
    if chat.type == "private":
        await fx_reply(msg, "❌ This command only works in groups.")
        return
    if not await require_admin(update, context):
        return
    with db() as con:
        rows = con.execute(
            "SELECT user_id, name FROM approved WHERE chat_id=? ORDER BY rowid LIMIT 100", (chat.id,)
        ).fetchall()
    if not rows:
        await fx_reply(msg, "No approved users in this group.")
        return
    lines = "\n".join(
        "└┈➤ %s <code>%s</code>" % (_html.escape(r["name"] or "User"), r["user_id"]) for r in rows
    )
    await msg.reply_text(
        fx_format("✅ Approved Users\n", "HTML") + "<blockquote expandable>%s</blockquote>" % lines,
        parse_mode="HTML",
    )


async def approval_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat:
        return
    if chat.type == "private":
        await fx_reply(msg, "❌ This command only works in groups.")
        return
    target = await get_target(update, context) or update.effective_user
    if not target:
        return
    state = "approved" if is_approved(chat.id, target_id(target)) else "not approved"
    await msg.reply_text(
        fx_format("🔎 Approval\n%s is %s." % (user_tag(target), state), "HTML"), parse_mode="HTML"
    )


async def unapproveall_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat:
        return
    if chat.type == "private":
        await fx_reply(msg, "❌ This command only works in groups.")
        return
    if not await require_admin(update, context):
        return
    with db() as con:
        cur = con.execute("DELETE FROM approved WHERE chat_id=?", (chat.id,))
    await fx_reply(msg, "✅ All approvals removed (%d)." % cur.rowcount)
    await log_event(context, chat.id, "🟠", "Approvals cleared", update.effective_user, None,
                    "removed all approvals", "Count : %d" % cur.rowcount)


async def unpin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat:
        return
    if chat.type == "private":
        await fx_reply(msg, "❌ This command only works in groups.")
        return
    if not await require_admin(update, context):
        return
    try:
        if msg.reply_to_message:
            await context.bot.unpin_chat_message(chat.id, msg.reply_to_message.message_id)
        else:
            await context.bot.unpin_chat_message(chat.id)
        await fx_reply(msg, "📌 Message unpinned.")
        await log_event(context, chat.id, "🔵", "Unpinned", update.effective_user, None, "unpinned a message")
    except TelegramError as exc:
        await fx_reply(msg, f"❌ Unpin failed: {exc}")


async def del_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat:
        return
    if chat.type == "private":
        await fx_reply(msg, "❌ This command only works in groups.")
        return
    if not await require_admin(update, context):
        return
    if not msg.reply_to_message:
        await fx_reply(msg, "Reply to the message you want to delete.")
        return
    if not await safe_delete(context, chat.id, msg.reply_to_message.message_id):
        await fx_reply(msg, "❌ I could not delete that message (I need the Delete messages right).")
        return
    await safe_delete(context, chat.id, msg.message_id)
    await log_event(context, chat.id, "🟤", "Message deleted", update.effective_user,
                    msg.reply_to_message.from_user, "deleted a message of")


async def biocheck_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin tool: show exactly which bio the bot reads for a user right now."""
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat:
        return
    if chat.type == "private":
        await fx_reply(msg, "❌ This command only works in groups.")
        return
    if not await require_admin(update, context):
        return
    target = await get_target(update, context)
    if target is None:
        target = msg.from_user
    bio = await user_bio(context, target.id)
    found = bool(bio and _TG_LINK_RE.search(bio))
    shown = _html.escape(bio[:200]) if bio else "(empty)"
    await msg.reply_text(
        fx_format("🔎 Bio Check\nUser : %s\nBio read by bot : %s\nTelegram link : %s"
                  % (user_tag(target), shown, "YES - messages deleted" if found else "NO"), "HTML"),
        parse_mode="HTML",
    )


async def bio_guard(update, context):
    """Runs first on EVERY group message (commands and media too): the sender's bio is read fresh each time."""
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if not msg or not chat or not user or chat.type == "private":
        return
    remember_user(user)
    if user.is_bot or msg.sender_chat or user.id == 777000:
        return
    if get_setting(chat.id, "biolink", "1") != "1":
        return
    if await is_admin(update, context) or is_approved(chat.id, user.id):
        return
    if await bio_link_filter(update, context):
        raise ApplicationHandlerStop


async def remember_update(update, context):
    """Learn @username -> ID from every kind of update (messages, buttons, joins, edits)."""
    try:
        remember_user(update.effective_user)
        for holder in (getattr(update, "chat_member", None), getattr(update, "my_chat_member", None)):
            if holder is not None:
                remember_user(getattr(holder.new_chat_member, "user", None))
                remember_user(getattr(holder.old_chat_member, "user", None))
        join_request = getattr(update, "chat_join_request", None)
        if join_request is not None:
            remember_user(join_request.from_user)
        msg = update.effective_message
        if msg:
            remember_message_users(msg)
            for ent in list(msg.entities or ()) + list(msg.caption_entities or ()):
                if getattr(ent, "user", None):
                    remember_user(ent.user)
    except Exception:
        log.exception("remember_update failed")


async def abuse_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _toggle_setting_command(
        update, context, "abuse", "abuse",
        "✅ Abuse filter ON\nMessages with abusive words (gaali) are deleted, admin messages too.",
        "✅ Abuse filter OFF",
    )


async def biolink_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _toggle_setting_command(
        update, context, "biolink", "biolink",
        "✅ Bio link protection ON\nMembers with a Telegram link in their bio get their messages deleted. Admins are exempt.",
        "✅ Bio link protection OFF",
    )


# ==================================================
# WELCOME CARD  (premium frame picture with the member's round profile photo)
# ==================================================

CARD_W, CARD_H = 1280, 720
CARD_CX, CARD_CY, CARD_R = 640, 380, 168

_CARD_FONT_TITLE_B64 = (
    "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"
)
_CARD_FONT_ITALIC_B64 = (
    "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"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAQAB//8ADw=="
)

_PIL = None
_CARD_BASE = None
_CARD_BASE_LOCK = threading.Lock()
_CARD_GOLD = [
    (0.00, (112, 72, 18)), (0.18, (201, 150, 48)), (0.38, (255, 241, 176)),
    (0.55, (226, 178, 71)), (0.78, (146, 98, 24)), (1.00, (240, 206, 118)),
]


def _load_pil():
    """Pillow is optional: without it the welcome message is sent as text only."""
    global _PIL
    if _PIL is None:
        try:
            from types import SimpleNamespace
            from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps
            _PIL = SimpleNamespace(
                Image=Image, ImageChops=ImageChops, ImageDraw=ImageDraw, ImageFilter=ImageFilter,
                ImageFont=ImageFont, ImageOps=ImageOps,
                LANCZOS=getattr(getattr(Image, "Resampling", Image), "LANCZOS"),
                BILINEAR=getattr(getattr(Image, "Resampling", Image), "BILINEAR"),
                ROTATE_90=getattr(getattr(Image, "Transpose", Image), "ROTATE_90"),
            )
        except Exception:
            log.warning("Pillow is not installed; the welcome message will be sent without the picture.")
            _PIL = False
    return _PIL or None


def _lut(stops):
    luts = ([], [], [])
    for i in range(256):
        t = i / 255.0
        for a in range(len(stops) - 1):
            if t <= stops[a + 1][0] or a == len(stops) - 2:
                p0, c0 = stops[a]
                p1, c1 = stops[a + 1]
                k = 0.0 if p1 == p0 else min(1.0, max(0.0, (t - p0) / (p1 - p0)))
                for ch in range(3):
                    luts[ch].append(int(c0[ch] + (c1[ch] - c0[ch]) * k + 0.5))
                break
    return luts


def _card_gradient(P, size, stops, diagonal=True):
    w, h = size
    vertical = P.Image.linear_gradient("L")
    grad = vertical.resize((w, h), P.BILINEAR)
    if diagonal:
        horizontal = vertical.transpose(P.ROTATE_90).resize((w, h), P.BILINEAR)
        grad = P.ImageChops.add(grad, horizontal, scale=2)
    lr, lg, lb = _lut(stops)
    return P.Image.merge("RGB", (grad.point(lr), grad.point(lg), grad.point(lb)))


def _card_mask(P, size, painter, scale=2):
    w, h = size
    mask = P.Image.new("L", (w * scale, h * scale), 0)
    painter(P.ImageDraw.Draw(mask), scale)
    return mask.resize((w, h), P.LANCZOS)


def _card_radial(P, size, centre, radius):
    """255 outside `radius`, falling to 0 at `centre` (an L image of `size`)."""
    w, h = size
    out = P.Image.new("L", (w, h), 255)
    disc = P.Image.radial_gradient("L").resize((radius * 2, radius * 2), P.BILINEAR)
    out.paste(disc, (centre[0] - radius, centre[1] - radius))
    return out


def _card_font(kind, size):
    P = _load_pil()
    data = base64.b64decode(_CARD_FONT_TITLE_B64 if kind == "title" else _CARD_FONT_ITALIC_B64)
    try:
        return P.ImageFont.truetype(io.BytesIO(data), size)
    except Exception:
        pass
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
        "/usr/share/fonts/dejavu/DejaVuSerif-Bold.ttf",
    ):
        try:
            return P.ImageFont.truetype(path, size)
        except Exception:
            continue
    try:
        return P.ImageFont.load_default(size)
    except TypeError:
        return P.ImageFont.load_default()


def _card_star(d, x, y, size, scale, fill=255):
    """Four-point sparkle."""
    inner = size * 0.2
    pts = []
    for i in range(8):
        ang = math.pi / 4 * i - math.pi / 2
        rad = size if i % 2 == 0 else inner
        pts.append(((x + rad * math.cos(ang)) * scale, (y + rad * math.sin(ang)) * scale))
    d.polygon(pts, fill=fill)


def _card_text_mask(P, font, text, tracking, size):
    """L mask with `text` letter by letter (letter spacing), centred horizontally. Returns (mask, width)."""
    w, h = size
    mask = P.Image.new("L", (w, h), 0)
    d = P.ImageDraw.Draw(mask)
    widths = [font.getlength(ch) for ch in text]
    total = sum(widths) + tracking * (len(text) - 1)
    x = (w - total) / 2
    for ch, cw in zip(text, widths):
        d.text((x, h / 2), ch, font=font, fill=255, anchor="lm")
        x += cw + tracking
    return mask, total


def _build_card_base():
    P = _load_pil()
    W, H, CX, CY, R = CARD_W, CARD_H, CARD_CX, CARD_CY, CARD_R
    rnd = random.Random(20)

    # --- deep violet night with a soft glow behind the picture
    rad = _card_radial(P, (W, H), (CX, CY), 780)
    lr, lg, lb = _lut([(0.0, (66, 32, 128)), (0.40, (30, 15, 70)), (1.0, (6, 3, 15))])
    img = P.Image.merge("RGB", (rad.point(lr), rad.point(lg), rad.point(lb)))

    def glow(radius, blur, colour, strength, centre=(CX, CY)):
        small = P.Image.new("L", (W // 4, H // 4), 0)
        dr = P.ImageDraw.Draw(small)
        cx, cy, r = centre[0] // 4, centre[1] // 4, radius // 4
        dr.ellipse((cx - r, cy - r, cx + r, cy + r), fill=255)
        mask = small.filter(P.ImageFilter.GaussianBlur(blur)).resize((W, H), P.BILINEAR)
        img.paste(colour, (0, 0, W, H), mask.point(lambda v: int(v * strength)))

    glow(R + 90, 16, (132, 70, 230), 0.60)
    glow(R + 44, 9, (255, 190, 96), 0.38)

    # --- soft light rays fanning out from the picture
    rays = P.Image.new("L", (W // 2, H // 2), 0)
    rd = P.ImageDraw.Draw(rays)
    for i in range(72):
        a0 = 2 * math.pi * i / 72
        half = math.pi / 72 * 0.30
        length = 900
        rd.polygon([
            (CX / 2, CY / 2),
            (CX / 2 + length * math.cos(a0 - half), CY / 2 + length * math.sin(a0 - half)),
            (CX / 2 + length * math.cos(a0 + half), CY / 2 + length * math.sin(a0 + half)),
        ], fill=255)
    rays = rays.filter(P.ImageFilter.GaussianBlur(1.2)).resize((W, H), P.BILINEAR)
    fade = P.ImageOps.invert(_card_radial(P, (W, H), (CX, CY), 620)).point(lambda v: v * v // 255)
    rays = P.ImageChops.multiply(rays, fade).point(lambda v: int(v * 0.17))
    img.paste((255, 214, 140), (0, 0, W, H), rays)

    # --- bokeh and stardust
    for colour, alpha_range, count in (((150, 96, 255), (16, 34), 14), ((255, 205, 120), (14, 30), 12)):
        layer = P.Image.new("RGBA", (W // 2, H // 2), colour + (0,))
        ld = P.ImageDraw.Draw(layer)
        for _ in range(count):
            x, y = rnd.randint(30, W // 2 - 30), rnd.randint(25, H // 2 - 25)
            r = rnd.randint(7, 22)
            ld.ellipse((x - r, y - r, x + r, y + r), fill=colour + (rnd.randint(*alpha_range),))
        layer = layer.filter(P.ImageFilter.GaussianBlur(2.2)).resize((W, H), P.BILINEAR)
        img.paste(layer, (0, 0), layer)

    def free_spot(margin=58):
        for _ in range(200):
            x, y = rnd.randint(margin, W - margin), rnd.randint(margin, H - margin)
            if math.hypot(x - CX, y - CY) < R + 82:
                continue
            if abs(y - 92) < 52 or abs(y - 646) < 40:
                continue
            return x, y
        return margin, margin

    dust = P.ImageDraw.Draw(img, "RGBA")
    for _ in range(170):
        x, y = free_spot(46)
        r = rnd.choice((1, 1, 1, 2, 2, 3)) * 0.8
        colour = rnd.choice(((255, 255, 255), (255, 226, 160), (190, 160, 255)))
        dust.ellipse((x - r, y - r, x + r, y + r), fill=colour + (rnd.randint(70, 210),))

    stars = P.Image.new("L", (W * 2, H * 2), 0)
    sd = P.ImageDraw.Draw(stars)
    for _ in range(16):
        x, y = free_spot(64)
        _card_star(sd, x, y, rnd.randint(8, 19), 2)
    stars = stars.resize((W, H), P.LANCZOS)
    img.paste((255, 238, 200), (0, 0, W, H), stars.filter(P.ImageFilter.GaussianBlur(5)).point(lambda v: int(v * 0.7)))
    img.paste((255, 250, 235), (0, 0, W, H), stars)

    gold = _card_gradient(P, (W, H), _CARD_GOLD)

    # --- ornate gold border
    def frame_painter(d, s):
        def poly(inset, cut):
            x0, y0, x1, y1 = inset, inset, W - inset, H - inset
            pts = [(x0 + cut, y0), (x1 - cut, y0), (x1, y0 + cut), (x1, y1 - cut),
                   (x1 - cut, y1), (x0 + cut, y1), (x0, y1 - cut), (x0, y0 + cut)]
            return [(x * s, y * s) for x, y in pts]
        outer = poly(18, 46)
        d.line(outer + [outer[0]], fill=255, width=int(5 * s), joint="curve")
        inner = poly(34, 34)
        d.line(inner + [inner[0]], fill=255, width=int(2 * s), joint="curve")
        for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            cx = 18 + 23 if sx > 0 else W - 18 - 23
            cy = 18 + 23 if sy > 0 else H - 18 - 23
            for rr, fill in ((13, 255), (7, 0), (3, 255)):
                d.polygon([((cx) * s, (cy - rr) * s), ((cx + rr) * s, cy * s),
                           (cx * s, (cy + rr) * s), ((cx - rr) * s, cy * s)], fill=fill)
        for gx, gy in ((W / 2, 18), (W / 2, H - 18), (18, H / 2), (W - 18, H / 2)):
            for rr, fill in ((17, 0), (13, 255), (7, 0), (3, 255)):
                d.polygon([(gx * s, (gy - rr) * s), ((gx + rr) * s, gy * s),
                           (gx * s, (gy + rr) * s), ((gx - rr) * s, gy * s)], fill=fill)
    frame = _card_mask(P, (W, H), frame_painter, 2)
    img.paste((255, 196, 96), (0, 0, W, H), frame.filter(P.ImageFilter.GaussianBlur(7)).point(lambda v: int(v * 0.5)))
    img.paste(gold, (0, 0), frame)

    # --- title and tagline
    title_font = _card_font("title", 92)
    tmask, tw = _card_text_mask(P, title_font, "WELCOME", 20, (W, 140))
    ty = 94 - 70
    img.paste((255, 196, 96), (0, ty, W, ty + 140), tmask.filter(P.ImageFilter.GaussianBlur(9)).point(lambda v: int(v * 0.55)))
    img.paste(_card_gradient(P, (W, 140), [(0.0, (255, 246, 200)), (0.5, (233, 184, 76)), (1.0, (150, 98, 24))], diagonal=False),
              (0, ty), tmask)

    tag_font = _card_font("italic", 40)
    smask, sw = _card_text_mask(P, tag_font, "Glad to have you here", 3, (W, 90))
    sy = 646 - 45
    img.paste((255, 196, 96), (0, sy, W, sy + 90), smask.filter(P.ImageFilter.GaussianBlur(6)).point(lambda v: int(v * 0.4)))
    img.paste(_card_gradient(P, (W, 90), [(0.0, (255, 240, 190)), (1.0, (222, 170, 70))], diagonal=False), (0, sy), smask)

    def lines_painter(d, s):
        for y, half_text, reach in ((94, tw / 2, 480), (646, sw / 2, 400)):
            for side in (-1, 1):
                start = CX + side * (half_text + 38)
                end = CX + side * reach
                steps = 60
                for i in range(steps):
                    a = start + (end - start) * i / steps
                    b = start + (end - start) * (i + 1) / steps
                    d.line((a * s, y * s, b * s, y * s), fill=int(255 * (1 - i / steps) ** 1.4), width=int(2 * s))
                gx = start - side * 14
                for rr, fill in ((9, 255), (5, 0), (2, 255)):
                    d.polygon([(gx * s, (y - rr) * s), ((gx + rr) * s, y * s), (gx * s, (y + rr) * s), ((gx - rr) * s, y * s)], fill=fill)
    lines = _card_mask(P, (W, H), lines_painter, 2)
    img.paste(gold, (0, 0), lines)

    # --- the ring around the picture
    RB = R + 76
    box = (CX - RB, CY - RB, CX + RB, CY + RB)
    size = (RB * 2, RB * 2)

    def ring_painter(d, s):
        c = RB * s
        d.ellipse((c - (R + 28) * s, c - (R + 28) * s, c + (R + 28) * s, c + (R + 28) * s), fill=255)
        d.ellipse((c - (R + 12) * s, c - (R + 12) * s, c + (R + 12) * s, c + (R + 12) * s), fill=0)
    ring = _card_mask(P, size, ring_painter, 3)

    def hair_painter(d, s):
        c = RB * s
        for rr, w in ((R + 6.5, 1.5), (R + 56, 1.1)):
            d.ellipse((c - rr * s, c - rr * s, c + rr * s, c + rr * s), outline=255, width=max(1, int(w * s)))
        for i in range(72):
            a = 2 * math.pi * i / 72
            big = i % 6 == 0
            rr = R + 56
            x, y = RB + rr * math.cos(a), RB + rr * math.sin(a)
            r = 4.2 if big else 1.7
            d.ellipse(((x - r) * s, (y - r) * s, (x + r) * s, (y + r) * s), fill=255)
    hair = _card_mask(P, size, hair_painter, 3)

    disc = _card_mask(P, size, lambda d, s: d.ellipse(((RB - R - 5) * s, (RB - R - 5) * s, (RB + R + 5) * s, (RB + R + 5) * s), fill=255), 3)
    img.paste((255, 190, 90), box, ring.filter(P.ImageFilter.GaussianBlur(11)).point(lambda v: int(v * 0.65)))
    img.paste((9, 5, 20), box, disc)
    ring_gold = _card_gradient(P, size, _CARD_GOLD)
    img.paste(ring_gold, box, ring)
    img.paste((255, 236, 176), box, hair.point(lambda v: int(v * 0.72)))

    def spark_painter(d, s):
        for deg, sz in ((45, 20), (135, 13), (225, 16), (315, 11), (0, 10), (180, 10)):
            a = math.radians(deg)
            x, y = RB + (R + 20) * math.cos(a), RB + (R + 20) * math.sin(a)
            _card_star(d, x, y, sz, s)
    spark = _card_mask(P, size, spark_painter, 3)
    img.paste((255, 244, 210), box, spark.filter(P.ImageFilter.GaussianBlur(4)).point(lambda v: int(v * 0.9)))
    img.paste((255, 255, 255), box, spark)
    return img


def _card_base():
    global _CARD_BASE
    if _CARD_BASE is None:
        with _CARD_BASE_LOCK:
            if _CARD_BASE is None:
                _CARD_BASE = _build_card_base()
    return _CARD_BASE


def _card_silhouette(P, size):
    s = size * 2
    img = _card_gradient(P, (s, s), [(0.0, (92, 54, 172)), (1.0, (26, 13, 64))])
    d = P.ImageDraw.Draw(img)
    hr = s * 0.17
    d.ellipse((s / 2 - hr, s * 0.38 - hr, s / 2 + hr, s * 0.38 + hr), fill=(226, 210, 255))
    d.ellipse((s * 0.19, s * 0.60, s * 0.81, s * 1.22), fill=(226, 210, 255))
    return img.resize((size, size), P.LANCZOS)


def render_welcome_card(photo_bytes):
    """JPEG bytes of the welcome frame with `photo_bytes` inside the round window (or None without Pillow)."""
    P = _load_pil()
    if P is None:
        return None
    size = CARD_R * 2
    face = None
    if photo_bytes:
        try:
            src = P.Image.open(io.BytesIO(photo_bytes))
            try:
                src.draft("RGB", (size, size))
            except Exception:
                pass
            face = P.ImageOps.fit(src.convert("RGB"), (size, size), method=P.LANCZOS, centering=(0.5, 0.42))
        except Exception:
            face = None
    if face is None:
        face = _card_silhouette(P, size)
    mask = _card_mask(P, (size, size), lambda d, s: d.ellipse((0, 0, size * s - 1, size * s - 1), fill=255), 4)
    img = _card_base().copy()
    img.paste(face, (CARD_CX - CARD_R, CARD_CY - CARD_R), mask)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=92, subsampling=0)
    return out.getvalue()


# --------------------------------------------------
# /welcome  (permanent welcome card, on by default in every group)
# --------------------------------------------------

_WELCOME_RECENT = {}
_WELCOME_SEM = None
_BOT_PHOTO_CACHE = {}


def welcome_enabled(chat_id):
    return get_setting(chat_id, "welcome_card", "1") != "0"


def welcome_is_crowded(chat_id):
    """True when many people join at once (a raid): those welcomes are sent as text, without a picture."""
    now = time.monotonic()
    recent = _WELCOME_RECENT.setdefault(chat_id, deque())
    while recent and now - recent[0] > 30:
        recent.popleft()
    crowded = len(recent) >= 4
    recent.append(now)
    if len(_WELCOME_RECENT) > 500:
        for key in [k for k, v in _WELCOME_RECENT.items() if not v or now - v[-1] > 30]:
            _WELCOME_RECENT.pop(key, None)
    return crowded


def welcome_caption(user, chat_title):
    name = user_link(user.id, _html.escape((user.full_name or "").strip() or ("User %s" % user.id)))
    username = "@" + _html.escape(user.username) if getattr(user, "username", None) else sc("No username")
    rows = (
        ("Name", name),
        ("Username", username),
        ("User ID", "<code>%s</code>" % user.id),
        ("Group", _html.escape((chat_title or "").strip() or "this group")),
    )
    details = "\n".join("◎ %s : %s" % (sc(label), value) for label, value in rows)
    greeting = sc("We are happy to have you with us.\nEnjoy your stay and be kind to everyone.")
    return "🟢 ✦ <b>%s</b> ✦\n<blockquote>%s</blockquote>\n<blockquote>%s</blockquote>\n%s" % (
        sc("Welcome"), greeting, details, FX_SEP,
    )


def welcome_verify_text(user):
    name = user_link(user.id, _html.escape((user.full_name or "").strip() or ("User %s" % user.id)))
    return "🟢 ✦ <b>%s</b> ✦\n<blockquote>◎ %s : %s\n◎ %s</blockquote>" % (
        sc("Verification"), sc("Member"), name, sc("Tap the button below to verify."),
    )


async def _profile_photo_bytes(bot, user_id):
    try:
        photos = await bot.get_user_profile_photos(user_id, limit=1)
        if not photos or not photos.total_count or not photos.photos:
            return None
        sizes = photos.photos[0]
        pick = next((p for p in sizes if (getattr(p, "width", 0) or 0) >= CARD_R * 2), sizes[-1])
        tg_file = await bot.get_file(pick.file_id)
        return bytes(await tg_file.download_as_bytearray())
    except TelegramError:
        return None
    except Exception:
        log.exception("Could not read a profile picture")
        return None


async def _bot_photo_bytes(bot):
    """The bot's own profile picture (used when the member has none). Cached for an hour."""
    now = time.monotonic()
    hit = _BOT_PHOTO_CACHE.get("photo")
    if hit and hit[0] > now:
        return hit[1]
    data = await _profile_photo_bytes(bot, bot.id)
    if data is None:
        try:
            info = await bot.get_chat(bot.id)
            if getattr(info, "photo", None):
                tg_file = await bot.get_file(info.photo.big_file_id)
                data = bytes(await tg_file.download_as_bytearray())
        except Exception:
            data = None
    _BOT_PHOTO_CACHE["photo"] = (now + (3600 if data else 600), data)
    return data


async def build_welcome_photo(context, user):
    """JPEG bytes of the welcome card, or None (no Pillow / any problem) so a text welcome is sent instead."""
    global _WELCOME_SEM
    try:
        if _load_pil() is None:
            return None
        data = await _profile_photo_bytes(context.bot, user.id)
        if data is None:
            data = await _bot_photo_bytes(context.bot)
        if _WELCOME_SEM is None:
            _WELCOME_SEM = asyncio.Semaphore(2)
        async with _WELCOME_SEM:
            loop = asyncio.get_running_loop()
            return await asyncio.wait_for(loop.run_in_executor(None, render_welcome_card, data), timeout=40)
    except Exception:
        log.exception("Welcome picture could not be made")
        return None


async def send_welcome(context, msg, chat_id, photo, caption, keyboard):
    if photo:
        for sender in (
            *([lambda: msg.reply_photo(photo=photo, caption=caption, parse_mode="HTML", reply_markup=keyboard)] if msg else []),
            lambda: context.bot.send_photo(chat_id, photo=photo, caption=caption, parse_mode="HTML", reply_markup=keyboard),
        ):
            try:
                await sender()
                return
            except TelegramError as exc:
                log.warning("Welcome picture could not be sent: %s", exc)
    for sender in (
        *([lambda: msg.reply_text(caption, parse_mode="HTML", reply_markup=keyboard)] if msg else []),
        lambda: context.bot.send_message(chat_id, caption, parse_mode="HTML", reply_markup=keyboard),
    ):
        try:
            await sender()
            return
        except TelegramError as exc:
            log.warning("Welcome message could not be sent: %s", exc)


async def welcome_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _toggle_setting_command(
        update, context, "welcome", "welcome_card",
        "✅ Welcome card ON\nEvery new member gets a premium welcome card with their profile picture.",
        "✅ Welcome card OFF",
    )


