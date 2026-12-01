"""Language registry: maps file extensions to Tree-sitter grammars.

The single source for which files are source code: the scanner, import resolution,
symbol analysis and LLM-output validation all derive their extensions from here.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import PurePosixPath
from typing import Callable

from tree_sitter import Language, Parser, Tree


@dataclass(frozen=True)
class LanguageSupport:
    name: str
    extensions: tuple[str, ...]
    loader: Callable[[], object]


def _ts():
    import tree_sitter_typescript as m

    return m.language_typescript()


def _tsx():
    import tree_sitter_typescript as m

    return m.language_tsx()


def _js():
    import tree_sitter_javascript as m

    return m.language()


TYPESCRIPT = LanguageSupport("typescript", (".ts", ".mts", ".cts"), _ts)
TSX = LanguageSupport("tsx", (".tsx",), _tsx)
JAVASCRIPT = LanguageSupport("javascript", (".js", ".jsx", ".mjs", ".cjs"), _js)
LANGUAGES: list[LanguageSupport] = [TYPESCRIPT, TSX, JAVASCRIPT]

SOURCE_EXTENSIONS: frozenset[str] = frozenset(ext for lang in LANGUAGES for ext in lang.extensions)
# Order in which an extension-less relative import ('./cart') is resolved to a file.
RESOLVE_EXTENSIONS: tuple[str, ...] = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
# Files whose components can render JSX.
JSX_EXTENSIONS: tuple[str, ...] = (".tsx", ".jsx")
EXCLUDED_SUFFIXES = (".d.ts", ".min.js")

assert set(RESOLVE_EXTENSIONS) == SOURCE_EXTENSIONS, "every source extension must have a resolution order"
assert set(JSX_EXTENSIONS) <= SOURCE_EXTENSIONS


def language_for_path(path: str) -> LanguageSupport | None:
    """The language of a source file, or None for anything that is not scanned source."""
    lower = path.lower()
    if lower.endswith(EXCLUDED_SUFFIXES):
        return None
    suffix = PurePosixPath(lower).suffix
    for lang in LANGUAGES:
        if suffix in lang.extensions:
            return lang
    return None


@lru_cache(maxsize=None)
def _parser(name: str) -> Parser:
    lang = next(l for l in LANGUAGES if l.name == name)
    return Parser(Language(lang.loader()))


def parse(source: bytes, lang: LanguageSupport) -> Tree:
    return _parser(lang.name).parse(source)
