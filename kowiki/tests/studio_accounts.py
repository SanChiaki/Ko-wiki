"""Create synthetic password accounts only in isolated Studio test workspaces."""

from secrets import token_urlsafe


def account(store, username, role, projects):
    password = token_urlsafe(24)
    store.set_password(username, password, role, projects)
    return {"username": username, "password": password}


def session(store, username, role, projects):
    user = account(store, username, role, projects)
    return store.sign_in(username, user["password"])
