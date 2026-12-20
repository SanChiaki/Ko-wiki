"""Shared diagnostics and file syntax. No Wiki or domain definitions."""
import re
from dataclasses import dataclass

FRONTMATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n(.*))?\Z", re.DOTALL)
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*$")


@dataclass
class Problem:
    level: str  # "error" | "warning" | "info"
    code: str
    where: str
    message: str

    def as_dict(self) -> dict:
        return {"level": self.level, "code": self.code, "where": self.where, "message": self.message}

    def __str__(self) -> str:
        return f"[{self.level}] {self.where}: {self.message} ({self.code})"
