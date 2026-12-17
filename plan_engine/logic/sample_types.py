# -*- coding: utf-8 -*-
"""
تصنيف نوع العينة: WWC (مياه الصرف المعالجة) أو PW (مياه الشرب)
القاعدة: رمز LIMS أولاً (_WW_ / _DW_) ثم اسم الموقع.
"""

from logic.utils import norm

TYPE_BY_LOCATION = {}  # norm(location) -> "WWC" / "PW"  (يُحدَّث عند قراءة الخطة)


def classify(location, lims=""):
    """WWC لمياه الصرف المعالجة، PW لمياه الشرب."""
    code = f" {lims or ''} ".upper()
    if "_WW_" in code or "WASTE" in code:
        return "WWC"
    if "_DW_" in code:
        return "PW"

    name = norm(location)
    if "waste" in name or "sewage" in name or "wwtp" in name:
        return "WWC"
    return "PW"


def infer_sample_type(location, lims=None):
    """
    تُستدعى من ملف الطباعة باسم الموقع فقط، لذلك نستخدم الجدول المسجّل
    من قراءة الخطة (يعتمد على LIMS) وإلا نرجع لقاعدة الاسم.
    """
    if lims is None:
        known = TYPE_BY_LOCATION.get(norm(location))
        if known:
            return known
    return classify(location, lims or "")
