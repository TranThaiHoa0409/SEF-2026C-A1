"""Nhóm, tài khoản, Membership Activity Log (UC-014, UC-015).

User Administrator quản lý mọi thứ. Business User chỉ xem nhóm của mình và danh sách thành viên.
"""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import auth, db, groups
from .deps import user_admin

router = APIRouter(prefix="/api", tags=["groups"])


class NameBody(BaseModel):
    name: str = ""


class UserBody(BaseModel):
    user_id: str


def _group(conn, user: dict, group_id: str, action: str = "view_group") -> dict:
    g = groups.get(conn, group_id)
    auth.require(user, action, g)
    return g


def _run(fn):
    try:
        return fn()
    except groups.GroupError as e:
        raise HTTPException(e.status, e.message)


@router.get("/my-groups")
def my_groups(user: dict = Depends(auth.current_user)):
    auth.require(user, "business")
    with db.get_conn() as conn:
        return groups.list_for(conn, user["id"])


@router.get("/groups")
def all_groups(user: dict = Depends(user_admin)):
    with db.get_conn() as conn:
        return groups.list_all(conn)


@router.post("/groups")
def create(body: NameBody, user: dict = Depends(user_admin)):
    with db.get_conn() as conn:
        return _run(lambda: groups.create(conn, body.name))


@router.get("/groups/{group_id}")
def view(group_id: str, user: dict = Depends(auth.current_user)):
    with db.get_conn() as conn:
        g = _group(conn, user, group_id)
    return g | {"can_manage": auth.can(user, "user_admin")}


@router.put("/groups/{group_id}")
def rename(group_id: str, body: NameBody, user: dict = Depends(user_admin)):
    with db.get_conn() as conn:
        _group(conn, user, group_id)
        return _run(lambda: groups.rename(conn, group_id, body.name))


@router.delete("/groups/{group_id}")
def delete(group_id: str, user: dict = Depends(user_admin)):
    with db.get_conn() as conn:
        _group(conn, user, group_id)
        groups.delete(conn, group_id)
    return {"ok": True}


@router.get("/groups/{group_id}/candidates")
def candidates(group_id: str, q: str = "", user: dict = Depends(user_admin)):
    with db.get_conn() as conn:
        _group(conn, user, group_id)
        return groups.search_users(conn, group_id, q)


@router.post("/groups/{group_id}/members")
def add_member(group_id: str, body: UserBody, user: dict = Depends(user_admin)):
    with db.get_conn() as conn:
        _group(conn, user, group_id)
        return _run(lambda: groups.add_member(conn, user, group_id, body.user_id))


@router.delete("/groups/{group_id}/members/{user_id}")
def remove_member(group_id: str, user_id: str, user: dict = Depends(user_admin)):
    with db.get_conn() as conn:
        _group(conn, user, group_id)
        return _run(lambda: groups.remove_member(conn, user, group_id, user_id))


# ------------------------------------------------------------------ tài khoản

@router.get("/accounts")
def accounts(user: dict = Depends(user_admin)):
    with db.get_conn() as conn:
        return groups.list_accounts(conn)


@router.post("/accounts/{user_id}/deactivate")
def deactivate(user_id: str, user: dict = Depends(user_admin)):
    with db.get_conn() as conn:
        return _run(lambda: groups.deactivate(conn, user, user_id))


@router.get("/membership-log")
def membership_log(group_id: str = "", user_id: str = "", start: Optional[date] = None, end: Optional[date] = None,
                   user: dict = Depends(user_admin)):
    if start and end and end < start:
        raise HTTPException(400, "The end date is before the start date.")
    with db.get_conn() as conn:
        return groups.membership_log(conn, group_id, user_id, start, end)
