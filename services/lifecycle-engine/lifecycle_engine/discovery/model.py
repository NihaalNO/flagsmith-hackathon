"""The parsed-file model shared by discovery, analysis and cleanup.

Small and stable on purpose: `ecmascript.py` fills these structures, everything
downstream reads them. Nothing here knows how references are extracted.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from tree_sitter import Node, Tree

from ..schemas.common import SourceSpan
from ..schemas.discovery import FlagsmithSdk
from . import ast_utils as A
from .sdk_patterns import MODULE_SDK, BindingKind

TEST_FILE_RE = re.compile(r"(^|/)(__tests__|tests?)/|\.(test|spec)\.[cm]?[jt]sx?$")

ConstValue = str | dict[str, str]


def is_test_file(path: str) -> bool:
    return bool(TEST_FILE_RE.search(path))


def sha256(content: bytes) -> str:
    """Hex digest identifying a file's content (patch generation and verification compare it)."""
    return hashlib.sha256(content).hexdigest()


@dataclass
class Binding:
    kind: BindingKind
    sdk: FlagsmithSdk
    evidence: str
    flag_name: str | None = None  # for REACT_FLAG bindings


@dataclass
class ImportRecord:
    local: str
    specifier: str
    imported: str  # "default", "*", or exported name
    line: int


@dataclass
class ModuleInfo:
    repository: str
    path: str  # posix, relative to repo root
    src: bytes
    tree: Tree
    imports: list[ImportRecord] = field(default_factory=list)
    constants: dict[str, ConstValue] = field(default_factory=dict)
    exports: dict[str, str] = field(default_factory=dict)  # exported name -> local name
    reexports: dict[str, tuple[str, str]] = field(default_factory=dict)  # exported -> (specifier, imported)
    bindings: dict[str, Binding] = field(default_factory=dict)
    field_bindings: dict[str, Binding] = field(default_factory=dict)  # this.<name>

    @property
    def root(self) -> Node:
        return self.tree.root_node

    @property
    def has_flagsmith_import(self) -> bool:
        return any(i.specifier in MODULE_SDK for i in self.imports) or bool(self.bindings)


def span_for(node: Node, m: ModuleInfo) -> SourceSpan:
    """The source span of a syntax node (1-based lines, character columns, byte offsets)."""
    sr, sc = node.start_point
    er, ec = node.end_point
    return SourceSpan(
        repository=m.repository,
        file_path=m.path,
        line=sr + 1,
        column=A.char_column(m.src, sr, sc),
        end_line=er + 1,
        end_column=A.char_column(m.src, er, ec),
        start_byte=node.start_byte,
        end_byte=node.end_byte,
    )
