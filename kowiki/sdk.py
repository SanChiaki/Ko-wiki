"""Independent application SDK v1 import surface for application hosts.

The host constructs Registry and trusts the registered code as its own. Importing
this module never scans files or activates an application.
"""

from . import acquisition, registry
from .adaptive.assistant import delta, explanation
from .decisions import append as append_decision
from .ontology import Catalog, require
from .quality.assessment import install as install_checks
from .quality.assessment import score
from .quality.reports import readable as report_html
from .quality.rubric import COLUMNS, parse_probes, parse_rows
from .quality.rubric import workbook as rubric_workbook
from .runtime import Host
from .tasks.catalog import Capability, SourceMapping
from .tasks.material import verify_export as verify_results
from .workspace import ROLES, files
from .workspace.applications import (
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
from .workspace.bindings import apply as apply_bindings
from .workspace.bindings import template as binding_template
from .workspace.deck import (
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
from .workspace.deck import package as export_package
from .workspace.diagrams import add_diagram
from .workspace.model import bind, display, empty, facts, resolve, separate_decisions
from .workspace.projects import new as create_project
from .workspace.service import modify as update_project
from .workspace.service import state as project_state
from .workspace.store import Actor, Store
from .workspace.tooling import preview as preview_tool
from .workspace.tooling import receipt as tool_receipt

GROWTH_API = 1
ROLE_IDS = frozenset(ROLES)

__all__ = [
    "API",
    "BLUE",
    "COLUMNS",
    "GRAY",
    "GROWTH_API",
    "INK",
    "LIGHT",
    "ROLE_IDS",
    "TEAL",
    "UI",
    "WHITE",
    "Actor",
    "Application",
    "Capability",
    "Catalog",
    "Check",
    "Delivery",
    "Export",
    "Host",
    "Registry",
    "SourceMapping",
    "Store",
    "Tool",
    "Workshop",
    "acquisition",
    "add",
    "add_diagram",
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
    "rubric_workbook",
    "score",
    "separate_decisions",
    "tool_receipt",
    "update_project",
    "validate_item",
    "verify_results",
    "wire",
]
