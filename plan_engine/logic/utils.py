# -*- coding: utf-8 -*-
"""
أدوات عامة صغيرة (تنظيف النص + قراءة التاريخ)
"""

import re
from datetime import datetime, date

_WS_RE = re.compile(r"\s+")


def norm(value):
    return _WS_RE.sub(" ", str(value or "").strip()).casefold()


DATE_FORMATS = (
    "%Y-%m-%d", "%Y/%m/%d", "%d.%m.%Y",
    "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y",
)


def as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value

    if isinstance(value, str):
        text = value.strip()
        for fmt in DATE_FORMATS:
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                pass

    return None
