# -*- coding: utf-8 -*-
"""
البحث بالكلمات المفتاحية مع تسامح مع الأخطاء الإملائية
=======================================================
بدل ما نشترط نص العنوان يطابق حرف بحرف، نقارن "الشكل" بعد التنظيف:
    Source Name / source  name / Sorce Name / SourceName: / اسم الموقع ...
كلها تتعرف على أنها "اسم الموقع".

القاعدة: كل كلمة مفتاحية لها حدّ تشابه (الكلمات القصيرة أشد حتى ما يصير لبس).
"""

import difflib
import re
from functools import lru_cache

_AR_MAP = str.maketrans({
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه",
    "ؤ": "و", "ئ": "ي",
})
_DIACRITICS = re.compile(r"[\u064B-\u0652\u0670\u0640]")
_NOT_WORD = re.compile(r"[^0-9a-z\u0621-\u064A]+")
_WORDS = re.compile(r"[0-9a-z\u0621-\u064A]+")


def _clean(text):
    t = str(text or "").casefold()
    t = _DIACRITICS.sub("", t)
    return t.translate(_AR_MAP)


def fold(text):
    """نص مبسّط للمقارنة: بدون مسافات/رموز/تشكيل/اختلاف همزات."""
    return _NOT_WORD.sub("", _clean(text))


def words(text):
    return _WORDS.findall(_clean(text))


def similarity(a, b):
    """تشابه 0..1 بين نصين (بعد التبسيط)."""
    a, b = fold(a), fold(b)
    return _sim(a, b)


@lru_cache(maxsize=60000)
def _sim(a, b):
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if sm.real_quick_ratio() < 0.6 or sm.quick_ratio() < 0.6:
        return 0.0
    return sm.ratio()


def threshold_for(folded_keyword):
    n = len(folded_keyword)
    if n <= 4:
        return 1.0        # كلمات قصيرة: لازم تطابق تام
    if n <= 6:
        return 0.84
    return 0.8


@lru_cache(maxsize=20000)
def _candidates(text):
    ws = words(text)
    cands = {fold(text)}
    for n in range(1, 5):
        for i in range(len(ws) - n + 1):
            cands.add("".join(ws[i:i + n]))
    cands.discard("")
    return tuple(cands)


def best_keyword(text, keywords):
    """
    أحسن كلمة مفتاحية تشبه النص (أو جزء منه). يرجع (الكلمة, النتيجة)
    أو (None, أعلى نتيجة) لو ما وصلت للحد المطلوب.
    """
    if not isinstance(text, str) or not text.strip():
        return None, 0.0
    cands = _candidates(text)
    best_kw, best_score, top = None, 0.0, 0.0
    for kw in keywords:
        k = fold(kw)
        if not k:
            continue
        thr = threshold_for(k)
        for c in cands:
            if abs(len(c) - len(k)) > max(2, len(k) // 3):
                continue
            s = _sim(c, k)
            top = max(top, s)
            if s >= thr and s > best_score:
                best_kw, best_score = kw, s
    return (best_kw, best_score) if best_kw else (None, top)


def matches(text, keywords):
    return best_keyword(text, keywords)[0] is not None


# ----------------------------------------------------------------------
# كلمات الأعمدة والعناوين (عدّل/أضف هنا لو ظهرت صيغة جديدة)
# ----------------------------------------------------------------------
SOURCE_NAME = (
    "source name", "sources name", "source", "sample source",
    "sampling point", "sampling location", "sample point", "sample location",
    "اسم الموقع", "اسم المصدر", "موقع العينة", "موقع جمع العينة",
    "نقطة العينة", "نقطه العينه",
)
LIMS = ("lims name", "lims", "lims code", "lims id", "كود lims", "رمز lims")
COORDS = (
    "coordinates", "coordinate", "coordinats", "cordinates", "lat long",
    "latitude longitude", "gps", "gps location",
    "إحداثيات", "احداثيات", "الإحداثيات", "الاحداثيات",
)
LAB = ("lab name", "laboratory", "lab", "المختبر", "اسم المختبر", "مختبر")
OTHER_LABELS = (          # عناوين تشبه التسمية لكنها مو اسم المختبر
    "sample individual", "month", "date", "page", "issue", "rev", "الشهر",
    "التاريخ",
)

# صفوف الإجماليات اللي تنكتب تحت الجدول (مو عينات)
SUMMARY_PHRASES = (
    "no of sample per day", "no of samples", "total samples",
    "total sample no", "wr sample no", "wr tests no", "samples per day",
    "sample per day", "sample no month", "number of samples",
    "no of samples month", "عدد العينات", "إجمالي العينات", "اجمالي العينات",
    "مجموع العينات", "المجموع", "الإجمالي",
)
