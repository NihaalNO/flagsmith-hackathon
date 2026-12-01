"""Small helpers over Tree-sitter nodes (shared by discovery, analysis and cleanup)."""

from __future__ import annotations

from collections import Counter
from typing import Iterable, Iterator

from tree_sitter import Node

# Expression wrappers that do not change the runtime value of the inner expression.
TRANSPARENT_WRAPPERS = frozenset({
    "parenthesized_expression",
    "as_expression",
    "satisfies_expression",
    "non_null_expression",
    "type_assertion",
})
# Wrappers whose truthiness equals the inner expression's (the transparent ones plus `await`).
# Branch detection and cleanup transforms climb through exactly these.
VALUE_WRAPPERS = TRANSPARENT_WRAPPERS | {"await_expression"}

# Statements that leave the enclosing block; a block holding only one of them is a guard clause.
EXIT_STATEMENTS = frozenset({"return_statement", "throw_statement", "continue_statement", "break_statement"})

FUNCTION_NODES = {
    "function_declaration",
    "generator_function_declaration",
    "function_expression",
    "function",
    "arrow_function",
    "method_definition",
}


def text(node: Node | None, src: bytes) -> str:
    if node is None:
        return ""
    return src[node.start_byte : node.end_byte].decode("utf-8", "replace")


def unwrap(node: Node | None) -> Node | None:
    """Strip parentheses / `as` / `satisfies` / `!` / `await` wrappers."""
    while node is not None and node.type in VALUE_WRAPPERS:
        inner = [c for c in node.named_children if c.type not in ("type_annotation",) and not c.type.endswith("_type")]
        if not inner:
            break
        node = inner[0]
    return node


def string_value(node: Node | None, src: bytes) -> str | None:
    """Return the value of a string literal or substitution-free template string."""
    node = unwrap(node)
    if node is None:
        return None
    if node.type == "string":
        return "".join(text(c, src) for c in node.named_children if c.type in ("string_fragment", "escape_sequence"))
    if node.type == "template_string":
        if any(c.type == "template_substitution" for c in node.named_children):
            return None
        return "".join(text(c, src) for c in node.named_children if c.type in ("string_fragment", "escape_sequence"))
    return None


def block_statements(node: Node | None) -> list[Node]:
    """The statements of a `{ ... }` block (comments skipped), or the single statement itself."""
    if node is None:
        return []
    if node.type == "statement_block":
        return [c for c in node.named_children if c.type != "comment"]
    return [node]


def is_guard_body(node: Node | None) -> bool:
    """True when the block's only statement leaves it (return/throw/continue/break)."""
    stmts = block_statements(node)
    return len(stmts) == 1 and stmts[0].type in EXIT_STATEMENTS


def walk(node: Node) -> Iterator[Node]:
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


def ancestors(node: Node) -> Iterator[Node]:
    p = node.parent
    while p is not None:
        yield p
        p = p.parent


def in_import(node: Node) -> bool:
    return any(a.type == "import_statement" for a in ancestors(node))


def identifiers(root: Node, kinds: Iterable[str] = ("identifier",), *, outside_imports: bool = False) -> Iterator[Node]:
    """Identifier-like nodes of the given node types under `root`, optionally skipping import statements."""
    kinds = frozenset(kinds)
    for n in walk(root):
        if n.type in kinds and not (outside_imports and in_import(n)):
            yield n


def identifier_counts(root: Node, src: bytes, kinds: Iterable[str] = ("identifier",), *,
                      outside_imports: bool = False) -> Counter:
    """How often each identifier text occurs under `root` (see `identifiers`)."""
    return Counter(text(n, src) for n in identifiers(root, kinds, outside_imports=outside_imports))


def function_name(fn: Node, src: bytes) -> str | None:
    """Best-effort name for a function-like node."""
    name = fn.child_by_field_name("name")
    if name is not None:
        base = text(name, src)
        if fn.type == "method_definition":
            for a in ancestors(fn):
                if a.type in ("class_declaration", "class"):
                    cname = a.child_by_field_name("name")
                    if cname is not None:
                        return f"{text(cname, src)}.{base}"
                    break
        return base
    parent = fn.parent
    # const Foo = () => ..., possibly wrapped e.g. React.memo(() => ...)
    while parent is not None and parent.type in ("arguments", "call_expression", "parenthesized_expression"):
        parent = parent.parent
    if parent is not None and parent.type == "variable_declarator":
        return text(parent.child_by_field_name("name"), src) or None
    if parent is not None and parent.type in ("pair", "public_field_definition", "assignment_expression"):
        key = parent.child_by_field_name("key") or parent.child_by_field_name("name") or parent.child_by_field_name("left")
        return text(key, src) or None
    return None


def enclosing_function(node: Node) -> Node | None:
    for a in ancestors(node):
        if a.type in FUNCTION_NODES:
            return a
    return None


def enclosing_function_name(node: Node, src: bytes) -> str | None:
    for a in ancestors(node):
        if a.type in FUNCTION_NODES:
            n = function_name(a, src)
            if n:
                return n
    return None


def line_text(src: bytes, row: int) -> str:
    lines = src.split(b"\n")
    if 0 <= row < len(lines):
        return lines[row].decode("utf-8", "replace").rstrip("\r")
    return ""


def char_column(src: bytes, row: int, byte_col: int) -> int:
    """Convert a 0-based byte column to a 1-based character column."""
    lines = src.split(b"\n")
    if 0 <= row < len(lines):
        return len(lines[row][:byte_col].decode("utf-8", "replace")) + 1
    return byte_col + 1


def line_indent(src: bytes, byte_offset: int) -> str:
    start = src.rfind(b"\n", 0, byte_offset) + 1
    i = start
    while i < len(src) and src[i : i + 1] in (b" ", b"\t"):
        i += 1
    return src[start:i].decode("utf-8")


def whole_line_removal(src: bytes, start: int, end: int) -> tuple[int, int]:
    """Extend a removal to the full line(s) when nothing else remains on them."""
    ls = src.rfind(b"\n", 0, start) + 1
    le = src.find(b"\n", end)
    le = len(src) if le == -1 else le
    if src[ls:start].strip() == b"" and src[end:le].strip() in (b"", b";"):
        return ls, min(le + 1, len(src))
    return start, end
