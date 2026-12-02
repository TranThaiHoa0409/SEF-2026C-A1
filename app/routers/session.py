"""Đăng nhập bằng email và mật khẩu; lối vào nhanh bằng tài khoản mẫu (chỉ prototype)."""
from typing import Optional

from fastapi import APIRouter, Cookie, Depends, Response
from pydantic import BaseModel

from .. import auth

router = APIRouter(prefix="/api/auth", tags=["auth"])


class PasswordBody(BaseModel):
    email: str = ""
    password: str = ""


class SampleBody(BaseModel):
    user_id: str


def _set(response: Response, token: str) -> None:
    response.set_cookie(auth.COOKIE_NAME, token, httponly=True, samesite="lax")


@router.post("/login")
def login(body: PasswordBody, response: Response):
    token, user = auth.login_password(body.email, body.password)
    _set(response, token)
    return user


@router.get("/sample-accounts")
def sample_accounts():
    """Danh sách tài khoản mẫu cho lối vào nhanh (không cần đăng nhập, không có mật khẩu)."""
    return auth.list_accounts()


@router.post("/sample-login")
def sample_login(body: SampleBody, response: Response):
    token, user = auth.login_sample(body.user_id)
    _set(response, token)
    return user


@router.post("/logout")
def logout(response: Response, bb_session: Optional[str] = Cookie(default=None)):
    auth.logout(bb_session)
    response.delete_cookie(auth.COOKIE_NAME)
    return {"ok": True}


@router.get("/me")
def me(user: dict = Depends(auth.current_user)):
    return user
