"""Administrator pages (security office)."""
import psycopg
from fastapi import APIRouter, Depends, Form, HTTPException, Request

from ..database import db_message
from ..deps import services
from ..web import csrf_protect, flash, paginate, redirect, render, require_admin, safe_next

router = APIRouter(prefix="/admin", dependencies=[Depends(csrf_protect)])


@router.get("")
def dashboard(request: Request, user: dict = Depends(require_admin)):
    services.admin.ensure_fresh()
    return render(request, "admin/dashboard.html", data=services.admin.dashboard(),
                  refreshed=services.admin.last_refresh_label())


@router.get("/items")
def items(request: Request, user: dict = Depends(require_admin), type: str = "any", status: str = "all",
          category_id: str = "", page: int = 1):
    try:
        cat = int(category_id) if category_id else None
    except ValueError:
        cat = None
    status = status if status in ("open", "claim_pending", "returned", "expired", "closed") else "all"
    rows, total = services.items.list_items(item_type=type, status=status, category_id=cat, page=page, per_page=15)
    return render(request, "admin/items.html", items=rows, pager=paginate(total, page, 15), f_type=type,
                  f_status=status, f_category=category_id, categories=services.items.categories())


@router.get("/claims")
def claims(request: Request, user: dict = Depends(require_admin), status: str = "pending", page: int = 1):
    status = status if status in ("pending", "approved", "rejected", "all") else "pending"
    rows, total = services.claims.list_admin(status, page)
    return render(request, "admin/claims.html", claims=rows, pager=paginate(total, page, 15), f_status=status)


@router.post("/claims/{claim_id}/approve")
def approve(request: Request, claim_id: int, user: dict = Depends(require_admin)):
    try:
        services.claims.approve(claim_id, user["user_id"])
        flash(request, "Claim approved. The item is marked as returned.", "success")
    except psycopg.errors.RaiseException as exc:
        flash(request, db_message(exc), "error")
    return redirect("/admin/claims")


@router.post("/claims/{claim_id}/reject")
def reject(request: Request, claim_id: int, user: dict = Depends(require_admin), note: str = Form("")):
    try:
        services.claims.reject(claim_id, user["user_id"], note)
        flash(request, "Claim rejected. The item is open again.", "success")
    except psycopg.errors.RaiseException as exc:
        flash(request, db_message(exc), "error")
    return redirect("/admin/claims")


@router.get("/users")
def users(request: Request, user: dict = Depends(require_admin)):
    return render(request, "admin/users.html", users=services.admin.list_users())


@router.post("/users/{user_id}/toggle")
def toggle_user(request: Request, user_id: int, user: dict = Depends(require_admin), active: str = Form("0")):
    try:
        services.admin.set_user_active(user_id, active == "1", user["user_id"])
        flash(request, "Account activated." if active == "1" else "Account deactivated.", "success")
    except ValueError as exc:
        flash(request, str(exc), "error")
    return redirect("/admin/users")


@router.get("/audit")
def audit(request: Request, user: dict = Depends(require_admin), page: int = 1):
    rows, total = services.admin.audit_page(page)
    return render(request, "admin/audit.html", rows=rows, pager=paginate(total, page, 20))


@router.get("/analytics")
def analytics(request: Request, user: dict = Depends(require_admin)):
    return render(request, "admin/analytics.html", data=services.admin.analytics())


@router.get("/insights")
def insights(request: Request, user: dict = Depends(require_admin), explain: str = "", report: str = "",
             limit: int = 20):
    plan = services.admin.explain_vector_search(explain) if explain in ("auto", "index", "seq") else None
    rows = None
    if report:
        try:
            rows = services.admin.dynamic_report(report, limit)
        except psycopg.errors.RaiseException as exc:
            flash(request, db_message(exc), "error")
    return render(request, "admin/insights.html", facts=services.admin.db_facts(), cfg=services.admin.get_settings(),
                  plan=plan, report_view=report, report_rows=rows, errors={})


@router.post("/insights/settings")
def save_settings(request: Request, user: dict = Depends(require_admin), match_threshold: str = Form(""),
                  min_search_score: str = Form(""), img_floor: str = Form(""), txt_floor: str = Form(""),
                  cross_low: str = Form(""), cross_high: str = Form(""), expire_days: str = Form("")):
    raw = {"match_threshold": match_threshold, "min_search_score": min_search_score, "img_floor": img_floor,
           "txt_floor": txt_floor, "cross_low": cross_low, "cross_high": cross_high, "expire_days": expire_days}
    limits = {"match_threshold": (0.05, 0.99), "min_search_score": (0.0, 0.99), "img_floor": (0.0, 0.95),
              "txt_floor": (0.0, 0.95), "cross_low": (0.0, 0.9), "cross_high": (0.05, 1.0)}
    values, errors = {}, {}
    for key, (lo, hi) in limits.items():
        try:
            number = float(raw[key])
            if not lo <= number <= hi:
                raise ValueError
            values[key] = number
        except ValueError:
            errors[key] = f"Enter a number between {lo} and {hi}."
    try:
        days = int(raw["expire_days"])
        if not 7 <= days <= 730:
            raise ValueError
        values["expire_days"] = days
    except ValueError:
        errors["expire_days"] = "Enter a whole number between 7 and 730."
    if not errors and values["cross_high"] <= values["cross_low"]:
        errors["cross_high"] = "Must be greater than the cross-modal low value."
    if errors:
        flash(request, "Settings were not saved. Fix the highlighted fields.", "error")
        return render(request, "admin/insights.html", status_code=400, facts=services.admin.db_facts(),
                      cfg=raw, plan=None, report_view="", report_rows=None, errors=errors)
    services.admin.update_settings(values)
    flash(request, "Matching settings saved.", "success")
    return redirect("/admin/insights")


@router.post("/insights/refresh")
def refresh_views(request: Request, user: dict = Depends(require_admin), next: str = Form("/admin/insights")):
    stamp = services.admin.refresh_views()
    flash(request, f"Materialized views refreshed at {stamp}.", "success")
    return redirect(safe_next(next, "/admin/insights"))


@router.post("/insights/expire")
def expire(request: Request, user: dict = Depends(require_admin)):
    n = services.admin.run_expire(services.admin.get_settings()["expire_days"])
    flash(request, f"Cursor job finished: {n} old open report(s) expired.", "success")
    return redirect("/admin/insights")


@router.post("/insights/rematch")
def rematch(request: Request, user: dict = Depends(require_admin)):
    n = services.admin.run_rematch()
    flash(request, f"Cursor job finished: {n} new match(es) created.", "success")
    return redirect("/admin/insights")


@router.post("/insights/etl")
def etl(request: Request, user: dict = Depends(require_admin)):
    n = services.admin.run_etl()
    flash(request, f"ETL finished: {n} fact row(s) loaded into the warehouse.", "success")
    return redirect("/admin/analytics")
