"""Stable enterprise import. Only application startup depends on the HTTP host."""

from .. import sdk
from ..sdk import *  # noqa: F403 - preserve the public SDK export list

__all__ = sdk.__all__ + ["run"]


def run(apps: sdk.Registry, argv=None):
    from ..cli import main

    with apps.activate():
        return main(argv)
