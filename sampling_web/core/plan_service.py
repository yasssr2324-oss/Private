"""Thin adapter around the original Lab Surf Excel reader.

The workbook is parsed once during upload. Parsed rows are bulk-inserted into
SQLite/PostgreSQL; employee page requests never reopen the Excel workbook.
"""
import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path
import openpyxl

ENGINE_DIR = Path(__file__).resolve().parent.parent / "plan_engine"
import sys
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import config
from logic import plan_reader


def infer_month_year_from_workbook(path):
    """Use Month: metadata inside the workbook first, then the original filename."""
    wb = openpyxl.load_workbook(
        path, read_only=True, data_only=True,
        keep_vba=str(path).lower().endswith(".xlsm")
    )
    candidates = []
    try:
        for ws in wb.worksheets:
            for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row or 1, 24), values_only=True):
                for i, value in enumerate(row):
                    if isinstance(value, str) and re.search(r"\\bmonth\\s*:", value, re.I):
                        for following in row[i + 1:i + 5]:
                            if isinstance(following, (datetime, date)) and following.year >= 2000:
                                candidates.append((following.year, following.month))
                                break
                            if isinstance(following, str):
                                m = re.search(r"(20\\d{2})[-/.](0?[1-9]|1[0-2])", following)
                                if m:
                                    candidates.append((int(m.group(1)), int(m.group(2))))
                                    break
    finally:
        wb.close()
    if candidates:
        return Counter(candidates).most_common(1)[0][0]
    return plan_reader._month_year_from_filename(path)


def parse_workbook(path, month_year=None):
    inferred = month_year or infer_month_year_from_workbook(path)
    index = plan_reader.load_plan_index(str(path), month_year_override=inferred)
    output, notes, sheet_count = [], [], 0
    for sheet_name, data in index.items():
        if data.get("dates"):
            sheet_count += 1
        for level, message in data.get("notes", []):
            notes.append({"sheet": sheet_name, "level": level, "message": message})
        for sample_date, records in data.get("dates", {}).items():
            for rec in records:
                output.append({
                    "sample_date": sample_date,
                    "province": data.get("province") or "",
                    "lab": data.get("lab") or "",
                    "sheet": sheet_name,
                    "location": rec.get("location") or "",
                    "test": rec.get("test") or "",
                    "lims": rec.get("lims") or "",
                    "sample_type": rec.get("type") or "",
                    "latitude": rec.get("lat"),
                    "longitude": rec.get("lng"),
                    "coordinate_status": rec.get("coord_status") or "",
                })
    return output, notes, sheet_count, inferred
