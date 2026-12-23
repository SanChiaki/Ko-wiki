"""Explicit Studio SDK v1 import surface for application hosts.

The host constructs Registry and trusts the registered code as its own. Importing
this module never scans files or activates an application.
"""

from .. import acquisition, registry
from ..decisions import append as append_decision
from ..ontology import Catalog, require
from ..runtime import Host
from . import files
from .applications import (
    API,
    UI,
    Application,
    Check,
    Delivery,
    Export,
    Registry,
    Tool,
    Workshop,
)
from .assessment import install as install_checks
from .assessment import score
from .assistant import delta, explanation
from .bindings import apply as apply_bindings
from .bindings import template as binding_template
from .deck import (
    BLUE,
    GRAY,
    INK,
    LIGHT,
    TEAL,
    WHITE,
    add,
    heading,
    page,
    validate_item,
    wire,
)
from .deck import package as export_package
from .model import bind, display, empty, facts, resolve, separate_decisions
from .projects import new as create_project
from .reports import readable as report_html
from .rubric import COLUMNS, parse_probes, parse_rows
from .rubric import workbook as rubric_workbook
from .service import modify as update_project
from .service import state as project_state
from .store import Actor, Store
from .tasks.catalog import Capability, SourceMapping
from .tasks.material import verify_export as verify_results
from .tooling import preview as preview_tool
from .tooling import receipt as tool_receipt

GROWTH_API = 1

__all__ = [
    "GROWTH_API",
    "API",
    "BLUE",
    "COLUMNS",
    "GRAY",
    "INK",
    "LIGHT",
    "TEAL",
    "UI",
    "WHITE",
    "Actor",
    "Application",
    "Catalog",
    "Capability",
    "SourceMapping",
    "Check",
    "Delivery",
    "Export",
    "Host",
    "Registry",
    "Store",
    "Tool",
    "Workshop",
    "acquisition",
    "add",
    "append_decision",
    "apply_bindings",
    "bind",
    "binding_template",
    "create_project",
    "delta",
    "display",
    "empty",
    "explanation",
    "export_package",
    "facts",
    "files",
    "heading",
    "install_checks",
    "page",
    "parse_probes",
    "parse_rows",
    "preview_tool",
    "project_state",
    "registry",
    "report_html",
    "require",
    "resolve",
    "separate_decisions",
    "rubric_workbook",
    "run",
    "score",
    "tool_receipt",
    "update_project",
    "validate_item",
    "verify_results",
    "wire",
]


def run(apps: Registry, argv=None):
    """Run the unchanged Ko-wiki CLI with an explicit application registry."""
    from ..cli import main

    with apps.activate():
        return main(argv)
