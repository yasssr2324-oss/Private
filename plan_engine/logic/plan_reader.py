# -*- coding: utf-8 -*-
"""
قراءة ملف خطة جمع العينات (الإكسل) وفهرسته  -  النسخة الذكية
===============================================================
الفكرة: ما نعتمد على حرف واحد في العنوان. القارئ يدوّر بـ:

  1) كلمات مفتاحية بتشابه (Source Name / Sorce Nme / اسم الموقع ... كلها تنفع)
  2) بنية الجدول نفسها: صف التواريخ، ثم أسماء المواقع تحته
  3) محتوى الأعمدة: عمود LIMS = نصوص مثل YB_DW_MAIN_TANK ، والإحداثيات =
     عمودين أرقام متجاورين (حتى لو العناوين فوقهم مقلوبة أو ناقصة)

ويكتب "ملاحظات القراءة" لكل ورقة: شنو افترض وشنو لقى مشبوه، وتطلع في
أداة tools/check_plan.py.

أهم الدوال:
    get_index(path)                  -> الفهرس الكامل (مع كاش)
    lookup(index, sheet, date)       -> (عينات اليوم, اسم المختبر)
    collect_notes(index)             -> كل الملاحظات
"""

import calendar
import os
import re
from collections import Counter
from datetime import datetime, date

import openpyxl

import config
from logic import coordinates, fuzzy, provinces
from logic.utils import norm, as_date, DATE_FORMATS
from logic.sample_types import classify, TYPE_BY_LOCATION

WEEKDAYS = {"SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"}
LIMS_RE = re.compile(r"^[A-Za-z0-9]{1,6}(?:_[A-Za-z0-9]+)+$")
HEADER_SCAN_COLS = 16          # نبحث عن عناوين الجدول في أول هالأعمدة
SOURCE_NAME_CORE = ("source name", "sources name", "اسم الموقع", "اسم المصدر")
_XML_ESCAPE = re.compile(r"_x[0-9A-Fa-f]{4}_")
_EXTRA_FORMATS = (
    "%d-%b-%Y", "%d/%b/%Y", "%d %b %Y", "%d-%b-%y", "%d/%b/%y",
    "%d-%b", "%d/%b", "%d %b", "%b %d %Y", "%b %d",
)
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep",
           "oct", "nov", "dec")


# ----------------------------------------------------------------------
# أدوات الخلايا
# ----------------------------------------------------------------------
def _cell(row, idx):
    return row[idx] if 0 <= idx < len(row) else None


def col_letter(idx):
    """0 -> A ، 27 -> AB"""
    idx += 1
    out = ""
    while idx:
        idx, rem = divmod(idx - 1, 26)
        out = chr(65 + rem) + out
    return out


_EXCEL_ERRORS = ("#REF!", "#N/A", "#VALUE!", "#DIV/0!", "#NAME?", "#NULL!", "#NUM!")


def _is_excel_error(value):
    return isinstance(value, str) and value.strip().upper() in _EXCEL_ERRORS


def _clean_marker(value):
    """يرجع رمز التحليل كنص نظيف أو None إذا ما فيه عينة."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if _is_excel_error(value):
        return None
    text = _XML_ESCAPE.sub(" ", str(value))       # بقايا _x000D_ من الإكسل
    text = " ".join(text.split())
    if not text or text.upper() in config.NO_SAMPLE_MARKERS or text in ("0", "0.0"):
        return None
    if re.fullmatch(r"[\W_]+", text):             # رموز فقط (___ ..)
        return None
    if fuzzy.fold(text) in ("nosample", "nosamples", "nil", "na", "لايوجد", "بدون"):
        return None
    return text


_AR_WEEKDAYS = {"الاحد", "الاثنين", "الثلاثاء", "الاربعاء", "الخميس", "الجمعه",
                "السبت", "احد", "اثنين", "ثلاثاء", "اربعاء", "خميس", "جمعه", "سبت"}
_YES_NO = {"نعم", "لا", "yes", "no", "true", "false", "√", "x", "✓"}


def _is_weekday_or_yesno(text):
    """أسماء الأيام (عربي/إنجليزي) ونعم/لا: مو رموز عينات."""
    t = text.strip()
    if len(t) <= 9 and t.upper()[:3] in WEEKDAYS:
        return True
    return fuzzy.fold(t) in _AR_WEEKDAYS or t.casefold() in _YES_NO


def _is_numeric_marker(text):
    return bool(re.fullmatch(r"\d+(\.\d+)?", text))


def _month_year_from_filename(path):
    """استخراج الشهر والسنة من أسماء مثل 12.2026 أو 02.026 أو 2026-12 أو Dec 2026."""
    name = os.path.basename(path or "")
    match = re.search(r"(?<!\d)(0?[1-9]|1[0-2])[._ -](20\d{2}|0\d{2})(?!\d)", name)
    if match:
        month, year = int(match.group(1)), int(match.group(2))
        return (year + 2000 if year < 100 else year), month
    match = re.search(r"(?<!\d)(20\d{2})[._ -](0?[1-9]|1[0-2])(?!\d)", name)
    if match:
        return int(match.group(1)), int(match.group(2))
    low = name.casefold()
    match = re.search(r"(%s)[a-z]*[\s._-]*(20\d{2})" % "|".join(_MONTHS), low)
    if match:
        return int(match.group(2)), _MONTHS.index(match.group(1)) + 1
    return None


def _as_header_date(value, month_year=None):
    """قراءة التاريخ من تاريخ Excel أو نص تاريخ أو رقم يوم ضمن شهر الخطة."""
    d = as_date(value)
    if d:
        return d
    if isinstance(value, str):
        text = value.strip()
        for fmt in DATE_FORMATS + _EXTRA_FORMATS:
            try:
                parsed = datetime.strptime(text, fmt).date()
                if parsed.year == 1900 and month_year:
                    parsed = parsed.replace(year=month_year[0])
                return parsed
            except ValueError:
                pass
        if month_year:
            m = re.fullmatch(r"(\d{1,2})", text)
            if m:
                try:
                    return date(month_year[0], month_year[1], int(m.group(1)))
                except ValueError:
                    return None
    if month_year and isinstance(value, (int, float)) and not isinstance(value, bool):
        if float(value).is_integer() and 1 <= int(value) <= 31:
            try:
                return date(month_year[0], month_year[1], int(value))
            except ValueError:
                return None
    return None


def _strict_date(value):
    """تاريخ حقيقي أو نص تاريخ (بدون أرقام أيام مجردة)."""
    if isinstance(value, (datetime, date)):
        return as_date(value)
    if isinstance(value, str) and not value.strip().isdigit():
        return _as_header_date(value, None)
    return None


# ----------------------------------------------------------------------
# إيجاد جداول العينات داخل الورقة
# ----------------------------------------------------------------------
def _dates_in_row(row, after_col, month_year):
    found = {}
    for ci, val in enumerate(row):
        if ci <= after_col:
            continue
        d = _as_header_date(val, month_year)
        if d:
            found[ci] = d
    return found


def _date_row_after(rows, h, source_col, month_year):
    """(date_row, {col: date}, data_start) أو None."""
    for rr in range(h + 1, min(h + 6, len(rows))):
        found = _dates_in_row(rows[rr], source_col, month_year)
        if len(found) >= 3:
            return rr, found, rr + 1

    # تنسيق الخطط القديمة: صف أرقام الأيام ثم صف MON/TUE...
    if month_year:
        for rr in range(h + 1, min(h + 4, len(rows) - 1)):
            found = _dates_in_row(rows[rr], source_col, month_year)
            if len(found) < 3:
                continue
            weekday_row = rows[rr + 1] if rr + 1 < len(rows) else ()
            weekday_count = sum(
                1 for ci in found
                if isinstance(_cell(weekday_row, ci), str)
                and _cell(weekday_row, ci).strip().upper()[:3] in WEEKDAYS
            )
            if weekday_count >= min(3, len(found)):
                return rr, found, rr + 2

    # التواريخ في نفس صف العنوان
    found = _dates_in_row(rows[h], source_col, month_year)
    if len(found) >= 3:
        return h, found, h + 1
    return None


def _find_anchors(rows):
    """كل خلية عنوانها يشبه "Source Name" (بتسامح مع الأخطاء)."""
    anchors = []
    for ri, row in enumerate(rows):
        for ci in range(min(len(row), HEADER_SCAN_COLS)):
            v = row[ci]
            if not isinstance(v, str) or not v.strip() or len(v.strip()) > 48:
                continue
            kw, score = fuzzy.best_keyword(v, fuzzy.SOURCE_NAME)
            if kw:
                anchors.append((ri, ci, v.strip(), score))
    return anchors


def _day_number_run(rows, ri, month_year):
    """صف أرقام أيام متتالية (1 2 3 ...) وتحته أسماء الأيام: {col: date}."""
    if not month_year or ri + 1 >= len(rows):
        return {}
    nums = {}
    for ci, v in enumerate(rows[ri]):
        if isinstance(v, bool):
            continue
        if isinstance(v, (int, float)) and float(v).is_integer():
            nums[ci] = int(v)
        elif isinstance(v, str) and v.strip().isdigit():
            nums[ci] = int(v.strip())
    nums = {c: n for c, n in nums.items() if 1 <= n <= 31}
    cols = sorted(nums)
    if len(cols) < 5:
        return {}
    run = [c for a, c in zip(cols, cols[1:]) if nums[c] == nums[a] + 1 and c == a + 1]
    if len(run) < 4:
        return {}
    below = 0
    for rr in (ri + 1, ri + 2):
        if rr < len(rows):
            below = max(below, sum(
                1 for c in cols
                if isinstance(_cell(rows[rr], c), str)
                and _is_weekday_or_yesno(_cell(rows[rr], c))
                and _cell(rows[rr], c).strip().casefold() not in _YES_NO
            ))
    if below < 3:
        return {}
    found = {}
    for c in cols:
        try:
            found[c] = date(month_year[0], month_year[1], nums[c])
        except ValueError:
            pass
    return found


def _find_orphan_date_rows(rows, taken_rows, month_year=None):
    """صفوف تواريخ لجداول ما لها عنوان مفهوم (بنية فقط)."""
    result = []
    for ri, row in enumerate(rows):
        if ri in taken_rows:
            continue
        found = {ci: _strict_date(v) for ci, v in enumerate(row)}
        found = {ci: d for ci, d in found.items() if d}
        if len(found) < 5:
            found = _day_number_run(rows, ri, month_year)
        if len(found) < 5:
            continue
        cols = sorted(found)
        if cols[-1] - cols[0] > len(cols) + 6:            # لازم متجاورة تقريباً
            continue
        result.append((ri, found))
    return result


def _guess_source_col(rows, date_row, first_date_col):
    """أحسن عمود نصي (أسماء مواقع) على يسار التواريخ."""
    best, best_n = None, 0
    for c in range(0, first_date_col):
        vals = set()
        for rr in range(date_row + 1, min(date_row + 45, len(rows))):
            v = _cell(rows[rr], c)
            if isinstance(v, str) and len(v.strip()) >= 4 and not LIMS_RE.match(v.strip()) \
                    and coordinates.parse_number(v) is None:
                vals.add(v.strip())
        if len(vals) > best_n:
            best, best_n = c, len(vals)
    return best if best_n >= 2 else None


def _has_data_below(rows, date_row, date_cols):
    hits = 0
    for rr in range(date_row + 1, min(date_row + 40, len(rows))):
        row = rows[rr]
        if any(_clean_marker(_cell(row, c)) for c in date_cols):
            hits += 1
    return hits >= 3


def _find_blocks(rows, month_year=None, notes=None):
    notes = notes if notes is not None else []
    anchors = _find_anchors(rows)
    blocks = []
    taken = set()
    boundaries = {h for h, _c, _t, _s in anchors}

    for h, source_col, raw, score in anchors:
        hit = _date_row_after(rows, h, source_col, month_year)
        if not hit:
            continue
        date_row, date_cols, start = hit
        taken.add(date_row)
        blocks.append({
            "header_row": h, "date_row": date_row, "start": start,
            "date_cols": date_cols, "source_col": source_col,
            "aligned": False, "kind": "header", "header_text": raw,
            "header_score": score,
        })

    # جداول بدون عنوان مفهوم: نتعرف عليها من صف التواريخ + وجود عينات تحته
    for ri, found in _find_orphan_date_rows(rows, taken, month_year):
        if any(b["header_row"] <= ri <= b["date_row"] for b in blocks):
            continue
        if not _has_data_below(rows, ri, found):
            continue
        first = min(found)
        # نفس عمود الأسماء المستخدم في بقية جداول الورقة لو موجود
        known = [b["source_col"] for b in blocks]
        source_col = known[0] if known else _guess_source_col(rows, ri, first)
        if source_col is None or source_col >= first:
            continue
        top = ri
        if ri > 0 and any(isinstance(v, str) and v.strip() for v in rows[ri - 1][:first]):
            top = ri - 1
        boundaries.add(top)
        blocks.append({
            "header_row": top, "date_row": ri, "start": ri + 1,
            "date_cols": found, "source_col": source_col,
            "aligned": False, "kind": "structure", "header_text": "",
            "header_score": 0.0,
        })
        notes.append(("warn", f"جدول ما له عنوان واضح (صف {ri + 1}): تعرّفت عليه من صف التواريخ "
                              f"واعتبرت عمود {col_letter(source_col)} هو أسماء المواقع."))

    blocks.sort(key=lambda b: b["header_row"])
    bounds = sorted(boundaries | {b["header_row"] for b in blocks})
    for b in blocks:
        later = [x for x in bounds if x > b["header_row"]]
        b["end"] = later[0] if later else len(rows)

    # بعض جداول Waste Water تحمل ترويسة بتاريخ قديم؛ نطابقها بالجدول الأساسي
    if len(blocks) > 1:
        primary = blocks[0]["date_cols"]
        for k in range(1, len(blocks)):
            own = blocks[k]["date_cols"]
            common = [c for c in own if c in primary]
            same_day = sum(own[c].day == primary[c].day for c in common)
            if (len(common) >= 3 and same_day >= 0.85 * len(common)
                    and any(own[c] != primary[c] for c in common)):
                blocks[k]["date_cols"] = dict(primary)
                blocks[k]["aligned"] = True

    for b in blocks:
        if b["kind"] == "header" and b["header_score"] < 0.999 and \
                fuzzy.fold(b["header_text"]) != fuzzy.fold("source name"):
            notes.append(("info", f"عنوان الجدول «{b['header_text']}» (صف {b['header_row'] + 1}) "
                                  f"اعتبرته «Source Name» رغم اختلاف الكتابة."))
    return blocks


# ----------------------------------------------------------------------
# تحديد أعمدة LIMS والإحداثيات من محتوى الخلايا
# ----------------------------------------------------------------------
def _header_hint(rows, block, keywords):
    """عمود عنوانه يشبه الكلمات (قرب صف العنوان) أو None."""
    top = max(0, block["header_row"] - 1)
    for rr in range(top, min(block["date_row"] + 1, len(rows))):
        for ci, v in enumerate(rows[rr][:HEADER_SCAN_COLS]):
            if ci <= block["source_col"] or ci >= min(block["date_cols"]):
                continue
            if isinstance(v, str) and len(v.strip()) <= 40 and fuzzy.matches(v, keywords):
                return ci
    return None


def _data_rows(rows, block, limit=80):
    out = []
    for ri in range(block["start"], min(block["end"], len(rows))):
        v = _cell(rows[ri], block["source_col"])
        if isinstance(v, str) and v.strip():
            out.append(ri)
            if len(out) >= limit:
                break
    return out


def _resolve_columns(rows, block, notes):
    first_date = min(block["date_cols"])
    region = list(range(block["source_col"] + 1, first_date))
    drows = _data_rows(rows, block)

    # ---- عمود LIMS: نصوص على شكل XX_YY_ZZ ----
    lims_col, best = None, 0.0
    for c in region:
        vals = [str(rows[r][c]).strip() for r in drows
                if isinstance(_cell(rows[r], c), str) and str(rows[r][c]).strip()]
        if not vals:
            continue
        frac = sum(bool(LIMS_RE.match(v)) for v in vals) / len(vals)
        if frac > best and frac >= 0.4:
            lims_col, best = c, frac
    if lims_col is None:
        hint = _header_hint(rows, block, fuzzy.LIMS)
        lims_col = hint if hint in region else block["source_col"] + 1
    block["lims_col"] = lims_col

    # ---- الإحداثيات: عمودين أرقام متجاورين (أو عمود واحد فيه الزوج) ----
    def stats(c):
        vals = [_cell(rows[r], c) for r in drows]
        vals = [v for v in vals if not coordinates.is_blank(v)]
        nums = sum(coordinates.parse_number(v) is not None for v in vals)
        pairs = sum(coordinates.parse_pair_status(v) is not None
                    for v in vals if isinstance(v, str))
        return len(vals), nums, pairs

    cols = [c for c in region if c != lims_col]
    chosen, best = None, 0.0
    for c in cols:
        if c + 1 not in cols:
            continue
        n1, k1, _ = stats(c)
        n2, k2, _ = stats(c + 1)
        if n1 < 2 or n2 < 2:
            continue
        score = min(k1 / n1, k2 / n2) * min(n1, n2)
        if min(k1 / n1, k2 / n2) >= 0.5 and score > best:
            chosen, best = (c, c + 1), score
    if chosen is None:
        for c in cols:
            n, _k, p = stats(c)
            if n >= 2 and p / n >= 0.5:
                chosen = (c, None)
                break
    hint = _header_hint(rows, block, fuzzy.COORDS)
    block["coord_hint"] = (hint, hint + 1) if hint is not None and hint + 1 in region else None
    if chosen is None:
        chosen = (None, None)      # يرث من جدول ثاني أو يستخدم العنوان لاحقاً (parse_sheet)
    elif hint is not None and hint != chosen[0]:
        notes.append(("info", f"عنوان Coordinates في عمود {col_letter(hint)} لكن الأرقام فعلياً في "
                              f"{col_letter(chosen[0])}"
                              + (f"/{col_letter(chosen[1])}" if chosen[1] is not None else "")
                              + " — اعتمدت محتوى الخلايا (العناوين مقلوبة أو مزاحة)."))
    block["coord_cols"] = chosen

    # ملاحظة لو LIMS مو في المكان المعتاد
    if lims_col != block["source_col"] + 1:
        notes.append(("info", f"عمود LIMS في {col_letter(lims_col)} (مو بعد الأسماء مباشرة)."))


def read_coordinates(row, coord_cols):
    lat_col, lng_col = coord_cols
    if lat_col is None:
        return None, None, "missing"
    return coordinates.from_cells(_cell(row, lat_col),
                                  _cell(row, lng_col) if lng_col is not None else None)


# ----------------------------------------------------------------------
# قراءة الورقة
# ----------------------------------------------------------------------
def _read_lab_label(rows):
    """اسم المختبر المكتوب داخل الورقة (Lab Name: / Laboratory / المختبر) أو ''."""
    for rr in range(min(len(rows), 20)):
        row = rows[rr]
        for cc in range(min(len(row), 12)):
            v = row[cc]
            if not isinstance(v, str) or len(v.strip()) > 24:
                continue
            if fuzzy.matches(v, fuzzy.LAB) and not fuzzy.matches(v, fuzzy.OTHER_LABELS):
                for k in range(cc + 1, min(len(row), cc + 7)):
                    nxt = row[k]
                    if isinstance(nxt, str) and nxt.strip():
                        text = nxt.strip()
                        if text.endswith(":") or fuzzy.matches(text, fuzzy.OTHER_LABELS):
                            break
                        return text
    return ""


def _is_summary_row(location, lims, coord_cells_blank, markers):
    if fuzzy.best_keyword(location, fuzzy.SUMMARY_PHRASES)[0]:
        return True
    return (not lims and coord_cells_blank and len(markers) >= 3
            and all(_is_numeric_marker(m) for _ci, _d, m in markers))


def parse_sheet(rows, month_year=None, sheet_name=""):
    """يقرأ ورقة كاملة. يرجع قاموس: lab, by_date, all_dates, stale, places, notes, province."""
    notes = []
    by_date, places = {}, {}
    all_dates = set()
    stale_header = False
    summary_rows = []
    error_cells = []
    orphan_rows = []
    bad_coords = []
    swapped = []
    outside = []

    blocks = _find_blocks(rows, month_year, notes)
    for block in blocks:
        _resolve_columns(rows, block, notes)
    # جداول الورقة الواحدة نفس التخطيط: الجدول الصغير (مثل مياه الصرف بصف واحد)
    # ما يكفي لتخمين أعمدته من محتواه، فيرث أعمدة جدول سابق من نفس الورقة.
    for k, block in enumerate(blocks):
        if block["coord_cols"][0] is None:
            for other in blocks[:k] + blocks[k + 1:]:
                if other["source_col"] == block["source_col"] and other["coord_cols"][0] is not None \
                        and other["coord_cols"][0] < min(block["date_cols"]):
                    block["coord_cols"] = other["coord_cols"]
                    break
    for block in blocks:
        if block["coord_cols"][0] is None:
            if block.get("coord_hint"):
                block["coord_cols"] = block["coord_hint"]
            else:
                notes.append(("warn", f"ما لقيت أعمدة الإحداثيات في الجدول (صف {block['header_row'] + 1}) — "
                                      f"المواقع بدون إحداثيات."))
    for block in blocks:
        stale_header = stale_header or block["aligned"]
        date_cols = block["date_cols"]
        all_dates.update(date_cols.values())
        last_data_row = block["start"]

        for ri in range(block["start"], min(block["end"], len(rows))):
            row = rows[ri]
            location = _cell(row, block["source_col"])
            if not isinstance(location, str) or not location.strip():
                markers = [_clean_marker(_cell(row, ci)) for ci in date_cols]
                markers = [m for m in markers if m and not _is_numeric_marker(m)
                           and not _is_weekday_or_yesno(m)]
                if len(markers) >= 2:
                    orphan_rows.append((ri, block["start"]))
                continue
            location = location.strip()
            if fuzzy.best_keyword(location, SOURCE_NAME_CORE)[1] >= 0.85 \
                    and len(location) <= 24:
                continue                      # صف عنوان مكرر

            lims = _cell(row, block["lims_col"])
            lims = str(lims).strip() if lims not in (None, False) else ""
            lat, lng, coord_status = read_coordinates(row, block["coord_cols"])

            markers = []
            for ci, d in date_cols.items():
                raw = _cell(row, ci)
                if _is_excel_error(raw):
                    error_cells.append(f"{col_letter(ci)}{ri + 1}")
                    continue
                marker = _clean_marker(raw)
                if marker is not None:
                    markers.append((ci, d, marker))

            lat_col, lng_col = block["coord_cols"]
            coords_blank = all(
                coordinates.is_blank(_cell(row, c))
                for c in (lat_col, lng_col) if c is not None
            )
            if _is_summary_row(location, lims, coords_blank, markers):
                summary_rows.append(location)
                continue

            stype = classify(location, lims)
            if coord_status == "invalid":
                bad_coords.append(location)
            elif coord_status == "swapped":
                swapped.append(location)
            elif coord_status == "outside":
                outside.append(location)

            key = norm(location)
            if key not in places:
                places[key] = {
                    "location": location, "lims": lims, "type": stype,
                    "lat": lat, "lng": lng, "coord_status": coord_status,
                }
            elif places[key]["lat"] is None and lat is not None:
                places[key].update(lat=lat, lng=lng, coord_status=coord_status)

            for ci, d, marker in markers:
                by_date.setdefault(d, []).append({
                    "location": location,
                    "test": marker,
                    "lims": lims,
                    "type": stype,
                    "lat": lat,
                    "lng": lng,
                    "coord_status": coord_status,
                })
                last_data_row = max(last_data_row, ri)
        block["last_data_row"] = last_data_row

    # صفوف فيها عينات بدون اسم موقع (داخل الجدول فقط، مو الملاحظات تحته)
    lost = []
    for ri, start in orphan_rows:
        for block in blocks:
            if block["start"] <= ri <= block.get("last_data_row", -1):
                lost.append(ri + 1)
                break
    if lost:
        notes.append(("warn", f"{len(lost)} صف داخل الجدول فيه رموز عينات بدون اسم موقع "
                              f"(الصفوف: {', '.join(map(str, lost[:6]))}{' ...' if len(lost) > 6 else ''}) — تجاهلتها."))
    if error_cells:
        notes.append(("warn", f"{len(error_cells)} خلية عينات فيها خطأ إكسل (#REF! وغيره) تجاهلتها "
                              f"(مثل: {', '.join(error_cells[:4])}) — راجع الملف."))
    if summary_rows:
        names = sorted(set(summary_rows))
        notes.append(("info", f"تجاهلت {len(summary_rows)} خلية صف إجماليات مو عينات: "
                              f"{', '.join(names[:3])}."))
    if bad_coords:
        uniq = list(dict.fromkeys(bad_coords))
        notes.append(("warn", f"إحداثيات غير مفهومة لـ {len(uniq)} موقع: "
                              f"{', '.join(uniq[:3])}{' ...' if len(uniq) > 3 else ''}."))
    if swapped:
        uniq = list(dict.fromkeys(swapped))
        notes.append(("info", f"صحّحت ترتيب (العرض/الطول) المنعكس لـ {len(uniq)} موقع: "
                              f"{', '.join(uniq[:3])}{' ...' if len(uniq) > 3 else ''}."))
    if outside:
        uniq = list(dict.fromkeys(outside))
        notes.append(("warn", f"إحداثيات خارج نطاق المملكة المتوقع لـ {len(uniq)} موقع (غالباً خطأ كتابة): "
                              f"{', '.join(uniq[:3])}{' ...' if len(uniq) > 3 else ''}."))

    lab, province = _decide_lab(rows, sheet_name, places, notes)
    return {
        "lab": lab, "province": province, "by_date": by_date,
        "all_dates": all_dates, "stale": stale_header,
        "places": list(places.values()), "notes": notes,
        "blocks": len(blocks),
    }


def _decide_lab(rows, sheet_name, places, notes):
    """اسم المختبر: نعتمد على 3 شواهد (اسم الورقة، التسمية داخل الورقة، بادئة LIMS)."""
    label = _read_lab_label(rows)
    sheet_prov, _ = provinces.identify(sheet_name)
    label_prov, _ = provinces.identify(label) if label else (None, 0)
    prefixes = Counter(provinces.lims_prefix(p.get("lims")) for p in places.values())
    prefixes.pop("", None)
    lims_prov = None
    if prefixes:
        lims_prov = provinces.province_from_lims(prefixes.most_common(1)[0][0])

    votes = Counter(p["code"] for p in (sheet_prov, lims_prov, label_prov) if p)
    chosen = None
    if votes:
        top, n = votes.most_common(1)[0]
        if n >= 2 or len(votes) == 1:
            chosen = provinces.by_code(top)
        else:
            chosen = sheet_prov or lims_prov or label_prov

    if chosen and label and label_prov and label_prov["code"] != chosen["code"]:
        notes.append(("warn", f"اسم المختبر المكتوب داخل الورقة «{label}» ما يطابق الورقة «{sheet_name.strip()}» "
                              f"(ولا رموز LIMS) — اعتمدت «{chosen['name']}»."))
    if chosen and lims_prov and lims_prov["code"] != chosen["code"]:
        notes.append(("warn", f"رموز LIMS في الورقة تدل على «{lims_prov['name']}» لكن اعتمدت «{chosen['name']}»."))

    if chosen:
        if label and label_prov and label_prov["code"] == chosen["code"] \
                and not fuzzy.matches(label, ("lab", "laboratory", "مختبر")):
            return label, chosen["code"]
        if not label:
            notes.append(("info", f"ما فيه اسم مختبر داخل الورقة — استنتجته «{chosen['name']}» من اسم الورقة."))
        return chosen["name"], chosen["code"]
    return label, ""


def _majority_year(all_dates):
    years = Counter(d.year for d in all_dates if d.year > 1900)
    return years.most_common(1)[0][0] if years else None


def load_plan_index(path, month_year_override=None):
    """
    يقرأ الخطة ويفهرس كل المحافظات والجداول والتواريخ.
    يدعم XLSX وXLSM وتنسيقات التواريخ القديمة المعتمدة على رقم اليوم.
    """
    month_year = month_year_override or _month_year_from_filename(path)
    keep_vba = str(path).lower().endswith(".xlsm")
    wb = openpyxl.load_workbook(
        path, data_only=True, read_only=True, keep_vba=keep_vba
    )
    parsed = {}
    try:
        for name in wb.sheetnames:
            ws = wb[name]
            rows = [tuple(r) for r in ws.iter_rows(values_only=True)]
            while rows and all(v is None for v in rows[-1]):
                rows.pop()
            parsed[name] = parse_sheet(rows, month_year=month_year, sheet_name=name)
    finally:
        wb.close()

    year = _majority_year(
        d for res in parsed.values() for d in res["all_dates"]
    ) or (month_year[0] if month_year else None)

    def fix(d):
        if d.year <= 1900 and year:
            try:
                return d.replace(year=year)
            except ValueError:
                return None
        return d

    index = {}
    for name, res in parsed.items():
        fixed = {}
        for d, recs in res["by_date"].items():
            d = fix(d)
            if d:
                fixed.setdefault(d, []).extend(recs)
        days = {x for x in map(fix, res["all_dates"]) if x}
        notes = list(res["notes"])
        if any(d.year <= 1900 for d in res["all_dates"]) and year:
            notes.append(("info", f"التواريخ كانت بسنة 1900 فصحّحتها إلى {year}."))
        if res["stale"]:
            notes.append(("warn", "ترويسة تواريخ جدول مياه الصرف قديمة وانطبقت على الجدول الأساسي — "
                                  "راجع مواقع WWC آخر الشهر."))
        if days and res["blocks"]:
            ym, n = Counter((d.year, d.month) for d in days).most_common(1)[0]
            expected = calendar.monthrange(*ym)[1]
            have = len({d for d in days if (d.year, d.month) == ym})
            if have != expected:
                notes.append(("warn", f"عدد أيام الشهر في الخطة {have} من {expected} — ممكن أيام ناقصة."))
        if not res["blocks"]:
            notes.append(("info", "الورقة ما فيها جدول عينات (تجاهلتها)."))
        elif not fixed:
            notes.append(("warn", "لقيت جدول لكن بدون أي عينات مجدولة."))
        index[name] = {
            "lab": res["lab"],
            "province": res["province"],
            "dates": fixed,
            "all_dates": days,
            "stale_ww_header": res["stale"],
            "places": [dict(p, sheet=name) for p in res["places"]],
            "notes": notes,
        }
    return index


INDEX_CACHE = {"key": None, "index": None}


def get_index(path):
    st = os.stat(path)
    key = (path, st.st_mtime_ns, st.st_size)
    if INDEX_CACHE["key"] != key:
        INDEX_CACHE["index"] = load_plan_index(path)
        INDEX_CACHE["key"] = key
    return INDEX_CACHE["index"]


def sheet_date_range(index, sheet_name):
    sheet = index.get(sheet_name)
    if not sheet:
        return None
    all_dates = sheet.get("all_dates")
    if not all_dates:
        return None
    return min(all_dates), max(all_dates)


def lookup(index, sheet_name, chosen_date):
    """يرجع (records, lab)."""
    sheet = index[sheet_name]
    records = sheet["dates"].get(chosen_date, [])
    for rec in records:
        TYPE_BY_LOCATION[norm(rec["location"])] = rec["type"]
    return [dict(r) for r in records], sheet["lab"]


def read_plan(path, sheet_name, chosen_date):
    """واجهة متوافقة مع النسخة القديمة: (records, lab)."""
    index = get_index(path)
    if sheet_name not in index:
        raise ValueError(f"الورقة غير موجودة: {sheet_name}")
    return lookup(index, sheet_name, chosen_date)


def collect_notes(index):
    """كل ملاحظات القراءة: [(ورقة, مستوى, نص)] — المستوى warn أو info."""
    out = []
    for name, sheet in index.items():
        for level, text in sheet.get("notes", ()):
            out.append((name.strip(), level, text))
    return out
