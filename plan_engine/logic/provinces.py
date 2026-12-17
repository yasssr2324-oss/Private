# -*- coding: utf-8 -*-
"""
المحافظات / المختبرات: التعرف عليها من اسم الورقة بدون ما يتأثر بالأخطاء
=========================================================================
أسماء الأوراق تتغير من شهر لشهر ("Badr" / "04- Badr N" / "Khaybr N" / "Al Henakiyah ")
فالمطابقة بالتشابه مو بالتطابق الحرفي. لو ظهرت محافظة جديدة أضفها هنا.

code  : رمز المحافظة في رقم التقرير (PW-YN-26-346)
name  : اسم المختبر بالإنجليزي (يطلع في الوورد والنماذج)
keys  : كلمات تدل عليها (عربي / إنجليزي / أخطاء شائعة)
lims  : بادئة رمز LIMS في الإكسل (مثل YB_DW_...)
"""

import re

from logic import fuzzy

PROVINCES = (
    dict(code="YN", name="Yanbu", ar="ينبع",
         keys=("yanbu", "yanbo", "yenbu", "ينبع"), lims=("YB", "NB")),
    dict(code="WF", name="Wadi Al Fara", ar="وادي الفرع",
         keys=("wadi alfaraa", "wadi al fara", "wadialfaraa", "wadi fara",
               "alfara", "alfaraa", "وادي الفرع", "الفرع"), lims=("WF",)),
    dict(code="EIS", name="Al Ais", ar="العيص",
         keys=("aleis", "alais", "al ais", "alees", "العيص", "عيص"),
         lims=("ES",)),
    dict(code="MHD", name="Mahd", ar="مهد الذهب",
         keys=("al mahd", "mahd", "mahad", "مهد الذهب", "المهد", "مهد"),
         lims=("MH",)),
    dict(code="ULA", name="AlUla", ar="العلا",
         keys=("alula", "al ula", "ula", "ola", "العلا", "علا"),
         lims=("AU",)),
    dict(code="KH", name="Khaybar", ar="خيبر",
         keys=("khaybar", "khaybr", "khyber", "kheibar", "khaibar", "خيبر"),
         lims=("KR",)),
    dict(code="BDR", name="Badr", ar="بدر",
         keys=("badr", "bdr", "بدر"), lims=("BD",)),
    dict(code="HNK", name="Hanakiyah", ar="الحناكية",
         keys=("hanakiyah", "henakiyah", "hinakiyah", "hanakia", "alhenakiyah",
               "hnk", "الحناكية", "حناكية"), lims=("HK",)),
    dict(code="MV", name="Madinah Villages", ar="قرى المدينة",
         keys=("madinah velliages", "madinah villages", "madinah", "medina",
               "velliages", "villages", "قرى المدينة", "المدينة"),
         lims=("MV",)),
)

_BY_CODE = {p["code"]: p for p in PROVINCES}


def by_code(code):
    return _BY_CODE.get(code)


def _strip_al(folded):
    for prefix in ("ال", "al"):
        if folded.startswith(prefix) and len(folded) > len(prefix) + 2:
            return folded[len(prefix):]
    return folded


def identify(text):
    """(province, score) من نص مثل اسم ورقة أو اسم مختبر. (None, 0) لو ما عرف."""
    if not isinstance(text, str) or not text.strip():
        return None, 0.0
    ws = fuzzy.words(text)
    # أرقام الترتيب (01-) وحرف n/N الزايد في آخر اسم الورقة ما لهم معنى
    ws = [w for w in ws if not w.isdigit()]
    if len(ws) > 1 and ws[-1] == "n":
        ws = ws[:-1]
    cands = set()
    for n in range(1, 4):
        for i in range(len(ws) - n + 1):
            cands.add("".join(ws[i:i + n]))
    if not cands:
        return None, 0.0

    best, best_score = None, 0.0
    for prov in PROVINCES:
        for key in prov["keys"]:
            k = fuzzy.fold(key)
            ks = _strip_al(k)
            for c in cands:
                cs = _strip_al(c)
                if len(ks) <= 3 or len(cs) <= 3:
                    score = 1.0 if (c == k or cs == ks) else 0.0
                else:
                    score = max(fuzzy.similarity(c, k), fuzzy.similarity(cs, ks))
                if score > best_score:
                    best, best_score = prov, score
    return (best, best_score) if best_score >= 0.82 else (None, best_score)


def province_from_lims(prefix):
    prefix = (prefix or "").upper()
    for prov in PROVINCES:
        if prefix in prov["lims"]:
            return prov
    return None


def lims_prefix(lims):
    m = re.match(r"([A-Za-z]{2,4})_", str(lims or "").strip())
    return m.group(1).upper() if m else ""
