# -*- coding: utf-8 -*-
"""
الإحداثيات: قراءة خط العرض والطول من الإكسل أو من نص مكتوب
===========================================================
يتعامل مع كل الأشكال اللي طلعت في خطط 2025 و2026:
    24.203498                 رقم عادي
    '23. 484393'              مسافة بعد النقطة
    '23٫306748'               فاصلة عشرية عربية (٫) وأرقام عربية
    '23.4271 00'              مسافة داخل الرقم
    'N38.903431' / '24.5N'    حرف الاتجاه قبل أو بعد الرقم
    24°14'39.3                درجات ودقائق وثواني (حتى لو ناقص علامة الثواني)
    24.2035, 38.2475          زوج مكتوب في خلية أو منسوخ من خرائط قوقل
    ___ / - / Tanker / N/A    فاضي (مو خطأ)
ويصحح تلقائياً لو انعكس الترتيب (الطول قبل العرض) اعتماداً على نطاق المملكة.
"""

import math
import re

import config

_TRANSLATE = str.maketrans({
    **{chr(0x0660 + i): str(i) for i in range(10)},   # ٠١٢٣٤٥٦٧٨٩
    **{chr(0x06F0 + i): str(i) for i in range(10)},   # ۰۱۲۳۴۵۶۷۸۹
    "\u066b": ".",    # ٫ فاصلة عشرية عربية
    "\u066c": "",     # ٬ فاصل الآلاف
    "\u060c": ",",    # ، فاصلة عربية
    "\u00a0": " ",    # مسافة غير قابلة للكسر
    "\u2212": "-",    # − علامة ناقص
    "\u2032": "'",    # ′
    "\u2019": "'",    # ’
    "\u2033": '"',    # ″
    "\u201d": '"',    # ”
    "\u00ba": "\u00b0",  # º -> °
})

_DMS_PAIR = re.compile(
    r"(\d{1,3})\s*\u00b0\s*(\d{1,2})\s*'\s*(\d{1,2}(?:\.\d+)?)\s*(?:\"|'')?\s*([NSEWnsew])?"
)
_DECIMAL_HEMI = re.compile(
    r"([NSEWnsew])?\s*([+-]?\d+(?:\.\d+)?)\s*\u00b0?\s*([NSEWnsew])?(?![\d.])"
)
_SINGLE_DMS = re.compile(
    r"^([NSEWnsew])?\s*(\d{1,3})\s*\u00b0\s*(\d{1,2})?\s*(?:'\s*(\d{1,2}(?:\.\d+)?)?\s*(?:\"|'')?)?\s*([NSEWnsew])?$"
)
_SINGLE_DEC = re.compile(r"^([NSEWnsew])?\s*([+-]?\d+(?:\.\d+)?)\s*\u00b0?\s*([NSEWnsew])?$")
_PLACEHOLDER_WORDS = {"na", "nan", "none", "no", "nil", "x", "tanker", "tbd",
                      "لايوجد", "لا", "بدون", "غيرمتوفر"}


def to_ascii(text):
    return str(text).translate(_TRANSLATE)


def _fold_word(text):
    return re.sub(r"[^0-9a-z\u0621-\u064A]+", "", to_ascii(text).casefold())


def is_blank(value):
    """فاضي أو علامة "ما فيه" (___ - n/a tanker ...)."""
    if value is None or isinstance(value, bool):
        return True
    if isinstance(value, str):
        t = value.strip()
        if not t:
            return True
        if re.fullmatch(r"[\W_]*", t):
            return True
        return _fold_word(t) in _PLACEHOLDER_WORDS
    return False


def _hemi_sign(h1, h2):
    h = (h1 or h2 or "").upper()
    return -1.0 if h in ("S", "W") else 1.0


def parse_number(value):
    """رقم واحد (float) من خلية: عشري أو درجات/دقائق/ثواني أو مع حرف الاتجاه."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None

    text = to_ascii(value).strip()
    if not text:
        return None

    compact = re.sub(r"\s+", "", text).strip(".,;:")      # نقطة/فاصلة زايدة بالطرف
    if compact.count(",") == 1 and "." not in compact:
        compact = compact.replace(",", ".")      # 24,2035 -> 24.2035

    m = _SINGLE_DEC.match(compact)
    if m:
        number = float(m.group(2))
        return number * _hemi_sign(m.group(1), m.group(3)) if m.group(1) or m.group(3) else number

    m = _SINGLE_DMS.match(text) or _SINGLE_DMS.match(compact)
    if m:
        deg = int(m.group(2)) + int(m.group(3) or 0) / 60 + float(m.group(4) or 0) / 3600
        return deg * _hemi_sign(m.group(1), m.group(5))
    return None


def is_valid(lat, lng):
    if lat is None or lng is None:
        return False
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return False
    return not (lat == 0 and lng == 0)


def in_region(lat, lng):
    lo_a, hi_a = config.EXPECTED_LAT
    lo_n, hi_n = config.EXPECTED_LNG
    return lo_a <= lat <= hi_a and lo_n <= lng <= hi_n


def normalize(lat, lng):
    """
    (lat, lng, status) أو None لو غير صالحة.
    status: ok | swapped (انعكس الترتيب وانصلح) | outside (صالحة لكن خارج نطاق المملكة)
    """
    if lat is None or lng is None:
        return None
    if abs(lat) > 90 and abs(lng) <= 90 and is_valid(lng, lat):
        return lng, lat, "swapped"
    if not is_valid(lat, lng):
        return None
    if in_region(lat, lng):
        return lat, lng, "ok"
    if is_valid(lng, lat) and in_region(lng, lat):
        return lng, lat, "swapped"
    return lat, lng, "outside"


def normalize_pair(lat, lng):
    """للتوافق: (lat, lng) صالحة أو None."""
    result = normalize(lat, lng)
    return (result[0], result[1]) if result else None


def parse_pair_status(text):
    """يقرأ زوج إحداثيات من نص حر. يرجع (lat, lng, status) أو None."""
    if is_blank(text):
        return None
    t = to_ascii(text)

    dms = _DMS_PAIR.findall(t)
    if len(dms) == 2:
        values = []
        for d, m, s, hemi in dms:
            deg = int(d) + int(m) / 60 + float(s) / 3600
            if hemi and hemi.upper() in "SW":
                deg = -deg
            values.append((deg, hemi.upper()))
        return _order(values)

    tokens = []
    for pre, num, post in _DECIMAL_HEMI.findall(t):
        deg = float(num)
        hemi = (pre or post or "").upper()
        if hemi in ("S", "W"):
            deg = -abs(deg)
        tokens.append((deg, hemi))
    if len(tokens) == 2:
        return _order(tokens)

    # صيغة "24°14'39.3 39°12'27.5" بدون علامات الثواني
    parts = re.split(r"[;,/|]|\s{2,}", t.strip())
    if len(parts) == 2:
        a, b = parse_number(parts[0]), parse_number(parts[1])
        if a is not None and b is not None:
            return normalize(a, b)
    return None


def parse_pair(text):
    """(lat, lng) أو None (للتوافق مع بقية البرنامج)."""
    result = parse_pair_status(text)
    return (result[0], result[1]) if result else None


def _order(values):
    """يرتب القيمتين (عرض، طول) حسب الحروف N/S/E/W لو موجودة."""
    (a, ha), (b, hb) = values
    if ha in ("E", "W") or hb in ("N", "S"):
        a, b = b, a
    return normalize(a, b)


def from_cells(lat_cell, lng_cell):
    """
    من خليتين في الإكسل -> (lat, lng, status)
    status: ok | swapped | outside | missing (فاضية مثل TANKER) | invalid (قيمة غير مفهومة)
    """
    if is_blank(lat_cell) and is_blank(lng_cell):
        return None, None, "missing"
    if is_blank(lng_cell) and isinstance(lat_cell, str):
        result = parse_pair_status(lat_cell)
        if result:
            return result
        return None, None, "invalid"
    result = normalize(parse_number(lat_cell), parse_number(lng_cell))
    return result if result else (None, None, "invalid")


def format_pair(lat, lng, digits=6):
    return f"{lat:.{digits}f}, {lng:.{digits}f}"
