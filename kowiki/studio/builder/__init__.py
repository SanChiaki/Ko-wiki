"""Studio builder HTTP facade. Project roles do not confer access to a team."""

from __future__ import annotations

from ..store import Forbidden

LAB_USERS = {"林悦": "expert", "陈航": "expert", "沈宁": "reviewer", "程越": "publisher", "周岚": "author"}


def laboratory(store, enabled):
    """A deliberately separate loopback sandbox. No role picker in a shared deployment."""
    marker = store.root / ".builder-lab"
    if not enabled:
        if marker.exists():
            raise Forbidden("此工作区只供构建演练使用")
        return {}
    if not marker.exists():
        with store.connection() as db:
            if db.execute("SELECT 1 FROM users UNION SELECT 1 FROM versions LIMIT 1").fetchone():
                raise Forbidden("请为演练提供一个独立的空工作区")
        marker.touch(exist_ok=False)
    credentials = {}
    for person, role in LAB_USERS.items():
        projects = ["team-studio"]
        with store.connection() as db:
            rows = db.execute(
                """SELECT project FROM versions WHERE rev=1 AND actor=?
                               AND json_extract(data,'$.demo')=1 AND json_extract(data,'$.selection.agent') IS NOT NULL""",
                (person,),
            )
            projects.extend(row["project"] for row in rows)
        credentials[person] = store.grant(person, role, projects)
    return credentials
