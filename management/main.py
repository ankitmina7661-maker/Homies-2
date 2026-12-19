
import os
import re
import asyncio
import time
import sqlite3
import logging
import unicodedata
import html as _html
import io
import json
import math
import base64
import random
import threading
import hashlib
from datetime import datetime, timedelta, timezone
from collections import defaultdict, deque

from telegram import (
    Update,
    ChatPermissions,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
)
from telegram.error import TelegramError, RetryAfter, Forbidden, BadRequest
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ChatMemberHandler,
    ChatJoinRequestHandler,
    TypeHandler,
    ApplicationHandlerStop,
    ContextTypes,
    filters,
)


# ==================================================
#  The bot code lives in the other .py files that sit next to this file
#  (config.py, database.py, moderation.py, ...).
#  They are read in this exact order into this module, so everything works
#  as one program. Keep all files in the same folder.
# ==================================================

_PART_FILES = (
    "config.py",
    "database.py",
    "moderation.py",
    "notes_filters.py",
    "join_requests.py",
    "extra_tools.py",
    "welcome_card.py",
    "stickers.py",
    "night_mode.py",
)


def _load_parts():
    base = os.path.dirname(os.path.abspath(__file__))
    missing = [name for name in _PART_FILES if not os.path.isfile(os.path.join(base, name))]
    if missing:
        raise SystemExit(
            "Missing bot file(s) next to main.py: " + ", ".join(missing)
            + "\nUpload ALL the bot .py files to the same folder as main.py."
        )
    namespace = globals()
    for name in _PART_FILES:
        path = os.path.join(base, name)
        with open(path, "r", encoding="utf-8") as fh:
            code = compile(fh.read(), path, "exec")
        exec(code, namespace)


_load_parts()


if __name__ == "__main__":
    main()
