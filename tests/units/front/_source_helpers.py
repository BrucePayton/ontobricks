"""English literal copy for structural contracts, without executing UI code.

Contracts that inspect markup should not depend on translation-call syntax.
Locale rendering and interpolation are exercised separately in localization tests.
"""

import ast
import html
import re
from pathlib import Path

_LITERAL = r'''("(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*')'''


def read_ui_source(path: Path) -> str:
    source = path.read_text(encoding="utf-8")
    patterns = (
        r"\{\{\s*_\(\s*" + _LITERAL + r"\s*\)\s*\}\}",
        r"\$\{escapeHtml\(window\.OB\.i18n\.t\(\s*" + _LITERAL + r"\s*\)\)\}",
    )
    for pattern in patterns:
        source = re.sub(pattern, lambda match: html.escape(ast.literal_eval(match[1]), quote=False), source)
    if path.suffix == '.js':
        source = re.sub(
            r"escapeHtml\(window\.OB\.i18n\.t\(\s*" + _LITERAL + r"\s*\)\)",
            lambda match: repr(html.escape(ast.literal_eval(match[1]), quote=False)), source)
        source = re.sub(
            r"window\.OB\.i18n\.t\(\s*" + _LITERAL + r"\s*\)",
            lambda match: repr(ast.literal_eval(match[1])), source)
        # Fold only literal concatenations; expressions and runtime values stay opaque.
        for _ in range(12):
            previous = source
            source = re.sub(_LITERAL + r"\s*\+\s*" + _LITERAL,
                            lambda match: repr(ast.literal_eval(match[1]) + ast.literal_eval(match[2])), source)
            source = re.sub(r"([=?:+(]\s*)\(\s*" + _LITERAL + r"\s*\)", lambda match: match[1] + match[2], source)
            if source == previous:
                break
    return source
