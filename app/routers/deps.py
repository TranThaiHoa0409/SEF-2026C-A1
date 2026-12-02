"""Dependency theo vai trò: thiếu quyền luôn trả 403 "No access" qua auth.require."""
from fastapi import Depends

from .. import auth


def business_user(user: dict = Depends(auth.current_user)) -> dict:
    auth.require(user, "business")
    return user


def user_admin(user: dict = Depends(auth.current_user)) -> dict:
    auth.require(user, "user_admin")
    return user


def data_manager(user: dict = Depends(auth.current_user)) -> dict:
    auth.require(user, "data_manager")
    return user
