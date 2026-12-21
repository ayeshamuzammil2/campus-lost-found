"""Student pages: dashboard, reporting, search, items, claims, notifications and profile."""
from datetime import date

import psycopg
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..database import db_message
from ..deps import services
from ..services.item_service import PAGE_SIZE
from ..services.validators import ValidationFailed, read_image_upload
from ..web import (csrf_protect, flash, paginate, redirect, render, require_user,
                   require_student)

router = APIRouter(dependencies=[Depends(csrf_protect)])


def to_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def to_date(value) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def ref_data() -> dict:
    return {"categories": services.items.categories(), "locations": services.items.locations()}


# ---- dashboard ------------------------------------------------------------------------------
@router.get("/dashboard")
def dashboard(request: Request, user: dict = Depends(require_student)):
    uid = user["user_id"]
    items, _ = services.items.list_items(reporter_id=uid, status="all", per_page=5)
    return render(request, "student/dashboard.html",
                  stats=services.items.user_stats(uid),
                  matches=services.items.user_matches(uid)[:4],
                  notifications=services.notifications.recent(uid, 5),
                  my_items=items)


# ---- report lost / found --------------------------------------------------------------------
@router.get("/report/{kind}")
def report_page(request: Request, kind: str, user: dict = Depends(require_student)):
    if kind not in ("lost", "found"):
        raise HTTPException(404)
    return render(request, "student/report.html", kind=kind, form={}, errors={}, **ref_data())


@router.post("/report/{kind}")
async def report_submit(request: Request, kind: str, user: dict = Depends(require_student),
                        title: str = Form(""), description: str = Form(""), category_id: str = Form(""),
                        location_id: str = Form(""), event_date: str = Form(""), color: str = Form(""),
                        brand: str = Form(""), photo: UploadFile | None = File(None)):
    if kind not in ("lost", "found"):
        raise HTTPException(404)
    form = {"title": title, "description": description, "category_id": category_id, "location_id": location_id,
            "event_date": event_date, "color": color, "brand": brand}

    def fail(errors: dict, status: int = 400):
        flash(request, "Please fix the highlighted fields and try again.", "error")
        return render(request, "student/report.html", status_code=status, kind=kind, form=form, errors=errors, **ref_data())

    try:
        image = await read_image_upload(photo)
        if kind == "found" and image is None:
            raise ValidationFailed({"photo": "Add a photo of the found item. It makes matching far more accurate."})
        item_id, match_count = await run_in_threadpool(services.items.report_item, user["user_id"], kind, form, image)
    except ValidationFailed as exc:
        return fail(exc.errors)
    except psycopg.errors.RaiseException as exc:
        return fail({"__all__": db_message(exc)})

    if match_count:
        flash(request, f"Report submitted. We found {match_count} possible match{'es' if match_count != 1 else ''}.", "success")
    else:
        flash(request, "Report submitted. We will notify you as soon as a similar item appears.", "success")
    return redirect(f"/items/{item_id}")


# ---- search ---------------------------------------------------------------------------------
@router.get("/search")
def search_browse(request: Request, user: dict = Depends(require_user), type: str = "found",
                  category_id: str = "", location_id: str = "", page: int = 1):
    type = type if type in ("found", "lost") else "found"
    rows, total = services.items.list_items(item_type=type, category_id=to_int(category_id),
                                            location_id=to_int(location_id), page=page)
    return render(request, "student/search.html", results=rows, searched=False, pager=paginate(total, page, PAGE_SIZE),
                  form={"item_type": type, "category_id": category_id, "location_id": location_id}, errors={},
                  **ref_data())


@router.post("/search")
async def search_submit(request: Request, user: dict = Depends(require_user), q: str = Form(""),
                        item_type: str = Form("found"), category_id: str = Form(""), location_id: str = Form(""),
                        date_from: str = Form(""), date_to: str = Form(""), photo: UploadFile | None = File(None)):
    item_type = item_type if item_type in ("found", "lost", "any") else "found"
    form = {"q": q, "item_type": item_type, "category_id": category_id, "location_id": location_id,
            "date_from": date_from, "date_to": date_to}
    errors = {}
    q = " ".join(q.split())
    if len(q) > 200:
        errors["q"] = "Keep the search text under 200 characters."
    d_from, d_to = to_date(date_from), to_date(date_to)
    if date_from and d_from is None:
        errors["date_from"] = "Choose a valid date."
    if date_to and d_to is None:
        errors["date_to"] = "Choose a valid date."
    if d_from and d_to and d_from > d_to:
        errors["date_to"] = "The end date must be after the start date."
    image = None
    try:
        image = await read_image_upload(photo)
    except ValidationFailed as exc:
        errors.update(exc.errors)
    if not errors and not q and image is None:
        errors["q"] = "Describe the item or upload a photo to search."
    if errors:
        flash(request, "Check your search and try again.", "error")
        return render(request, "student/search.html", status_code=400, results=[], searched=False, pager=None,
                      form=form, errors=errors, **ref_data())

    results = await run_in_threadpool(
        lambda: services.search.search(text=q, image=image, item_type=item_type, category_id=to_int(category_id),
                                       location_id=to_int(location_id), date_from=d_from, date_to=d_to))
    return render(request, "student/search.html", results=results, searched=True, pager=None, form=form, errors={},
                  used_text=bool(q), used_image=image is not None, **ref_data())


# ---- item detail, claim, close --------------------------------------------------------------
@router.get("/items/{item_id}")
def item_detail(request: Request, item_id: int, user: dict = Depends(require_user)):
    item = services.items.get_item(item_id)
    if not item:
        raise HTTPException(404)
    is_owner = item["reporter_id"] == user["user_id"]
    my_claim = services.claims.user_claim_on_item(user["user_id"], item_id) if user["role"] == "student" else None
    can_claim = (user["role"] == "student" and item["item_type"] == "found" and item["status"] == "open"
                 and not is_owner and not (my_claim and my_claim["status"] == "pending"))
    return render(request, "student/item_detail.html", item=item, is_owner=is_owner, my_claim=my_claim,
                  can_claim=can_claim, matches=services.items.related_matches(item), errors={}, proof="")


@router.post("/items/{item_id}/claim")
def claim_item(request: Request, item_id: int, user: dict = Depends(require_student), proof: str = Form("")):
    proof = proof.strip()
    if len(proof) < 10:
        flash(request, "Describe proof of ownership in at least 10 characters.", "error")
        return redirect(f"/items/{item_id}")
    if len(proof) > 600:
        flash(request, "Proof of ownership must be 600 characters or fewer.", "error")
        return redirect(f"/items/{item_id}")
    try:
        services.claims.file_claim(item_id, user["user_id"], proof)
    except psycopg.errors.RaiseException as exc:
        flash(request, db_message(exc), "error")
        return redirect(f"/items/{item_id}")
    flash(request, "Claim submitted. The security office will review it shortly.", "success")
    return redirect(f"/items/{item_id}")


@router.post("/items/{item_id}/close")
def close_item(request: Request, item_id: int, user: dict = Depends(require_student)):
    try:
        services.items.close_item(item_id, user["user_id"])
    except psycopg.errors.RaiseException as exc:
        flash(request, db_message(exc), "error")
        return redirect(f"/items/{item_id}")
    flash(request, "Your report has been closed.", "success")
    return redirect("/my-items")


# ---- my items / matches / claims ------------------------------------------------------------
@router.get("/my-items")
def my_items(request: Request, user: dict = Depends(require_student), type: str = "any", status: str = "all",
             page: int = 1):
    rows, total = services.items.list_items(item_type=type, status=status if status in
                                            ("open", "claim_pending", "returned", "expired", "closed") else "all",
                                            reporter_id=user["user_id"], page=page)
    return render(request, "student/my_items.html", items=rows, pager=paginate(total, page, PAGE_SIZE),
                  f_type=type, f_status=status)


@router.get("/my-matches")
def my_matches(request: Request, user: dict = Depends(require_student)):
    return render(request, "student/my_matches.html", matches=services.items.user_matches(user["user_id"]))


@router.get("/my-claims")
def my_claims(request: Request, user: dict = Depends(require_student)):
    return render(request, "student/my_claims.html", claims=services.claims.for_user(user["user_id"]))


# ---- notifications --------------------------------------------------------------------------
@router.get("/notifications")
def notifications_page(request: Request, user: dict = Depends(require_user), page: int = 1):
    rows, total = services.notifications.page(user["user_id"], page)
    return render(request, "student/notifications.html", rows=rows, pager=paginate(total, page, 15))


@router.post("/notifications/read-all")
def read_all(request: Request, user: dict = Depends(require_user)):
    services.notifications.mark_all_read(user["user_id"])
    flash(request, "All notifications marked as read.", "success")
    return redirect("/notifications")


@router.get("/api/notifications")
def api_notifications(user: dict = Depends(require_user)):
    rows = services.notifications.recent(user["user_id"], 6)
    from ..web import _time_ago
    return JSONResponse({
        "unread": services.notifications.unread_count(user["user_id"]),
        "items": [{"id": r["notification_id"], "title": r["title"], "message": r["message"], "kind": r["kind"],
                   "link": r["link"] or "/notifications", "is_read": r["is_read"], "ago": _time_ago(r["created_at"])}
                  for r in rows]})


@router.post("/api/notifications/{notification_id}/read")
def api_mark_read(notification_id: int, user: dict = Depends(require_user)):
    services.notifications.mark_read(user["user_id"], notification_id)
    return JSONResponse({"ok": True})


# ---- profile --------------------------------------------------------------------------------
@router.get("/profile")
def profile(request: Request, user: dict = Depends(require_user)):
    return render(request, "student/profile.html", profile=services.auth.get_user(user["user_id"]),
                  errors={}, pw_errors={})


@router.post("/profile")
def profile_update(request: Request, user: dict = Depends(require_user), full_name: str = Form(""), phone: str = Form("")):
    try:
        services.auth.update_profile(user["user_id"], full_name, phone)
    except ValidationFailed as exc:
        data = services.auth.get_user(user["user_id"]) | {"full_name": full_name, "phone": phone}
        return render(request, "student/profile.html", status_code=400, profile=data, errors=exc.errors, pw_errors={})
    flash(request, "Your profile has been updated.", "success")
    return redirect("/profile")


@router.post("/profile/password")
def password_update(request: Request, user: dict = Depends(require_user), current: str = Form(""),
                    new: str = Form(""), confirm: str = Form("")):
    try:
        services.auth.change_password(user["user_id"], current, new, confirm)
    except ValidationFailed as exc:
        return render(request, "student/profile.html", status_code=400, profile=services.auth.get_user(user["user_id"]),
                      errors={}, pw_errors=exc.errors)
    flash(request, "Your password has been changed.", "success")
    return redirect("/profile")
