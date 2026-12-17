from collections import defaultdict
from datetime import date
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.cache import cache
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import get_valid_filename

from .models import PlanUpload, Sample, AuditEvent
from .plan_service import parse_workbook

ALLOWED_EXTENSIONS = {".xlsx", ".xlsm"}
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


def is_admin(user):
    return user.is_authenticated and user.is_staff


admin_required = user_passes_test(is_admin, login_url="dashboard")


@login_required
def dashboard(request):
    plan = PlanUpload.objects.filter(status="PUBLISHED").only(
        "id", "original_name", "sample_count", "plan_period"
    ).order_by("-uploaded_at").first()
    if not plan:
        return render(request, "core/dashboard.html", {"no_plan": True})

    date_key = f"sampling:plan:{plan.id}:dates"
    available_dates = cache.get(date_key)
    if available_dates is None:
        available_dates = list(
            Sample.objects.filter(plan_id=plan.id).order_by()
            .values_list("sample_date", flat=True).distinct().order_by("sample_date")
        )
        cache.set(date_key, available_dates, 300)

    raw_day = request.GET.get("day", "").strip()
    try:
        chosen = date.fromisoformat(raw_day) if raw_day else None
    except ValueError:
        chosen = None
    if chosen not in available_dates:
        today = date.today()
        chosen = next((d for d in available_dates if d >= today),
                      available_dates[-1] if available_dates else None)

    day_cache_key = f"sampling:plan:{plan.id}:day:{chosen.isoformat() if chosen else 'none'}"
    day_rows = cache.get(day_cache_key)
    if day_rows is None:
        day_rows = list(
            Sample.objects.filter(plan_id=plan.id, sample_date=chosen)
            .order_by("province", "lab", "location", "test")
            .values("province", "lab", "location", "sample_type", "lims",
                    "latitude", "longitude", "test")
        ) if chosen else []
        cache.set(day_cache_key, day_rows, 300)

    labs = sorted({r["lab"] for r in day_rows if r["lab"]})
    provinces = sorted({r["province"] for r in day_rows if r["province"]})
    lab = request.GET.get("lab", "").strip()
    province = request.GET.get("province", "").strip()
    search = request.GET.get("q", "").strip().casefold()

    filtered = [
        r for r in day_rows
        if (not lab or r["lab"] == lab)
        and (not province or r["province"] == province)
        and (not search or search in r["location"].casefold())
    ]
    groups, lookup = [], {}
    for r in filtered:
        key = (r["province"], r["lab"], r["location"])
        if key not in lookup:
            lookup[key] = {
                "province": r["province"], "lab": r["lab"],
                "location": r["location"], "sample_type": r["sample_type"],
                "lims": r["lims"], "latitude": r["latitude"],
                "longitude": r["longitude"], "tests": []
            }
            groups.append(lookup[key])
        if r["test"] not in lookup[key]["tests"]:
            lookup[key]["tests"].append(r["test"])

    return render(request, "core/dashboard.html", {
        "plan": plan, "available_dates": available_dates, "chosen": chosen,
        "labs": labs, "provinces": provinces, "selected_lab": lab,
        "selected_province": province, "search": request.GET.get("q", ""),
        "groups": groups, "sample_count": len(filtered),
        "location_count": len(groups), "date_count": len(available_dates),
    })


@login_required
@admin_required
def upload_plan(request):
    if request.method == "POST":
        uploaded = request.FILES.get("plan_file")
        if not uploaded:
            messages.error(request, "Please choose an Excel plan file.")
            return redirect("upload_plan")
        ext = Path(uploaded.name).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            messages.error(request, "Only .xlsx and .xlsm Excel files are supported.")
            return redirect("upload_plan")
        if uploaded.size > MAX_UPLOAD_BYTES:
            messages.error(request, "The file is larger than the 20 MB upload limit.")
            return redirect("upload_plan")

        safe_name = get_valid_filename(Path(uploaded.name).name)[:255]
        draft = PlanUpload(original_name=safe_name, uploaded_by=request.user,
                           file=uploaded, status="DRAFT")
        draft.save()
        try:
            month_value = request.POST.get("plan_month", "").strip()
            month_year = None
            if month_value:
                parsed = date.fromisoformat(month_value + "-01")
                month_year = (parsed.year, parsed.month)

            # The one and only Excel parse for this plan version:
            records, notes, sheet_count, inferred_month = parse_workbook(
                draft.file.path, month_year=month_year
            )
            if not records:
                draft.file.delete(save=False)
                draft.delete()
                messages.error(request, "No scheduled samples were detected. The plan was not saved or published.")
                return redirect("upload_plan")

            dates = [x["sample_date"] for x in records]
            with transaction.atomic():
                draft.sheet_count = sheet_count
                draft.sample_count = len(records)
                draft.notes = notes
                draft.location_count = len({
                    (x["province"], x["lab"], x["location"]) for x in records
                })
                draft.plan_period = (
                    f"{inferred_month[0]}-{inferred_month[1]:02d}" if inferred_month else ""
                )
                draft.date_start, draft.date_end = min(dates), max(dates)
                draft.save()
                AuditEvent.objects.create(
                    actor=request.user, action="PLAN_UPLOADED",
                    object_name=safe_name,
                    details={"samples": len(records), "sheets": sheet_count,
                             "notes": len(notes), "month": draft.plan_period}
                )
                Sample.objects.bulk_create(
                    [Sample(plan=draft, **item) for item in records], batch_size=1000
                )
        except Exception as exc:
            draft.file.delete(save=False)
            draft.delete()
            messages.error(request, f"Could not read this workbook safely: {type(exc).__name__}. No plan was published.")
            return redirect("upload_plan")

        messages.success(request, "Plan imported as a draft. Review the summary and publish it when correct.")
        return redirect("upload_plan")

    drafts = PlanUpload.objects.filter(status="DRAFT").order_by("-uploaded_at")
    return render(request, "core/upload.html", {"drafts": drafts, "latest": drafts.first()})


@login_required
@admin_required
def publish_plan(request, plan_id):
    if request.method != "POST":
        return redirect("upload_plan")
    draft = get_object_or_404(PlanUpload, pk=plan_id, status="DRAFT")
    if request.POST.get("confirm_review") != "yes":
        messages.error(request, "Please confirm that you reviewed the imported plan and reader notes.")
        return redirect("upload_plan")
    with transaction.atomic():
        PlanUpload.objects.filter(status="PUBLISHED").update(status="ARCHIVED")
        draft.status = "PUBLISHED"
        draft.save(update_fields=["status"])
        AuditEvent.objects.create(actor=request.user, action="PLAN_PUBLISHED",
                                  object_name=draft.original_name,
                                  details={"samples": draft.sample_count})
    cache.clear()
    messages.success(request, f"{draft.original_name} is now the active sampling plan.")
    return redirect("dashboard")
