"""Sign up, sign in and sign out."""
from fastapi import APIRouter, Depends, Form, Request

from ..deps import services
from ..services.validators import ValidationFailed
from ..web import csrf_protect, current_user, flash, home_for, redirect, render, safe_next

router = APIRouter(dependencies=[Depends(csrf_protect)])


@router.get("/")
def index(request: Request):
    user = current_user(request)
    return redirect(home_for(user) if user else "/login")


@router.get("/login")
def login_page(request: Request, next: str = ""):
    user = current_user(request)
    if user:
        return redirect(home_for(user))
    return render(request, "auth/login.html", form={}, errors={}, next=next)


@router.post("/login")
def login_submit(request: Request, email: str = Form(""), password: str = Form(""), next: str = Form("")):
    errors = {}
    if not email.strip():
        errors["email"] = "Enter your email address."
    if not password:
        errors["password"] = "Enter your password."
    if errors:
        return render(request, "auth/login.html", status_code=400, form={"email": email}, errors=errors, next=next)

    user, error = services.auth.authenticate(email, password)
    if error:
        return render(request, "auth/login.html", status_code=401, form={"email": email}, errors={},
                      form_error=error, next=next)
    request.session.clear()                       # new session on login (prevents session fixation)
    request.session["uid"] = user["user_id"]
    flash(request, f"Welcome back, {user['full_name'].split()[0]}.", "success")
    return redirect(safe_next(next, home_for(user)))


@router.get("/register")
def register_page(request: Request):
    user = current_user(request)
    if user:
        return redirect(home_for(user))
    return render(request, "auth/register.html", form={}, errors={})


@router.post("/register")
def register_submit(request: Request, full_name: str = Form(""), email: str = Form(""), phone: str = Form(""),
                    password: str = Form(""), confirm: str = Form("")):
    try:
        services.auth.register(full_name, email, phone, password, confirm)
    except ValidationFailed as exc:
        return render(request, "auth/register.html", status_code=400,
                      form={"full_name": full_name, "email": email, "phone": phone}, errors=exc.errors)
    flash(request, "Your account has been created. Sign in to continue.", "success")
    return redirect("/login")


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    flash(request, "You have been signed out.", "info")
    return redirect("/login")
