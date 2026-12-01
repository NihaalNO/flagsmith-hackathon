from __future__ import annotations

from tree_sitter import Node

from ..discovery.model import ModuleInfo, span_for
from ..schemas.common import SourceSpan

__all__ = ["contains", "excerpt", "span_between", "span_for"]


def span_between(first: Node, last: Node, m: ModuleInfo) -> SourceSpan:
    s = span_for(first, m)
    e = span_for(last, m)
    return s.model_copy(update={"end_line": e.end_line, "end_column": e.end_column, "end_byte": e.end_byte})


def excerpt(m: ModuleInfo, start_byte: int, end_byte: int, max_lines: int = 8) -> str:
    raw = m.src[start_byte:end_byte].decode("utf-8", "replace").replace("\r\n", "\n")
    lines = raw.split("\n")
    if len(lines) > max_lines:
        lines = lines[:max_lines] + [f"… ({len(lines) - max_lines} more lines)"]
    return "\n".join(lines)


def contains(outer: SourceSpan, inner: SourceSpan) -> bool:
    return (
        outer.repository == inner.repository
        and outer.file_path == inner.file_path
        and outer.start_byte is not None
        and inner.start_byte is not None
        and outer.start_byte <= inner.start_byte
        and inner.end_byte <= outer.end_byte
    )
