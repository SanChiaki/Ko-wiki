"""Only trusted host code registers applications. No import path is accepted from project data."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..ontology import require
from . import station, stock


@dataclass(frozen=True)
class Application:
    label: str
    init: Callable
    derive: Callable
    build: Callable


# 'generic' is the document workspace and import path. No business policy runs there.
APPLICATIONS = {
    "station": Application("站点方案 LLD", station.init, station.derive, station.build),
    "stock": Application("盘点复核", stock.init, stock.derive, stock.build),
}


def choices():
    return [[key, app.label] for key, app in APPLICATIONS.items()] + [
        ["generic", "通用工作台 · 从资料起步"]
    ]


def select(kind):
    require(kind in APPLICATIONS, "当前宿主未注册此业务类型")
    return APPLICATIONS[kind]
