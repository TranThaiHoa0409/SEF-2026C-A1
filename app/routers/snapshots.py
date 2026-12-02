"""Snapshot dashboard: chụp, danh sách (của tôi và Shared with me), xem, xóa, chia sẻ cho nhóm."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import auth, db, shares, snapshots
from .deps import business_user

router = APIRouter(prefix="/api/snapshots", tags=["snapshots"])


class GroupsBody(BaseModel):
    group_ids: list[str] = []


def _snap(conn, user: dict, snapshot_id: int, action: str, with_data: bool = False) -> dict:
    s = snapshots.get(conn, snapshot_id, with_data)
    auth.require(user, action, s)
    return s


@router.post("")
def capture(user: dict = Depends(business_user)):
    try:
        with db.get_conn() as conn:
            return snapshots.capture(conn, user)
    except snapshots.CaptureError as e:
        raise HTTPException(500, str(e))


@router.get("")
def list_snapshots(user: dict = Depends(business_user)):
    with db.get_conn() as conn:
        return snapshots.list_for(conn, user["id"])


@router.get("/{snapshot_id}")
def view(snapshot_id: int, user: dict = Depends(auth.current_user)):
    with db.get_conn() as conn:
        s = _snap(conn, user, snapshot_id, "view_snapshot", with_data=True)
        is_owner = s["owner_id"] == user["id"]
        out = s | {"is_owner": is_owner}
        if is_owner:
            out["shares"] = shares.list_shares(conn, "snapshot", snapshot_id)
            out["my_groups"] = shares.user_groups(conn, user["id"])
        return out


@router.delete("/{snapshot_id}")
def delete(snapshot_id: int, user: dict = Depends(business_user)):
    with db.get_conn() as conn:
        _snap(conn, user, snapshot_id, "delete_snapshot")
        snapshots.delete(conn, snapshot_id)
    return {"ok": True}


@router.post("/{snapshot_id}/shares")
def share(snapshot_id: int, body: GroupsBody, user: dict = Depends(business_user)):
    with db.get_conn() as conn:
        s = _snap(conn, user, snapshot_id, "share_snapshot")
        try:
            return shares.share(conn, user, s, "snapshot", body.group_ids)
        except shares.ShareError as e:
            raise HTTPException(e.status, e.message)


@router.delete("/{snapshot_id}/shares/{group_id}")
def stop_sharing(snapshot_id: int, group_id: str, user: dict = Depends(business_user)):
    with db.get_conn() as conn:
        _snap(conn, user, snapshot_id, "share_snapshot")
        shares.stop(conn, "snapshot", snapshot_id, group_id)
        return shares.list_shares(conn, "snapshot", snapshot_id)
