"""Detecção simples de linguagem predominante a partir das extensões."""

from __future__ import annotations

from collections import Counter

EXTENSION_MAP: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".java": "java",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "csharp",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".hpp": "cpp",
    ".swift": "swift",
    ".scala": "scala",
    ".sh": "shell",
    ".bash": "shell",
    ".sql": "sql",
    ".html": "html",
    ".css": "css",
    ".scss": "scss",
    ".vue": "vue",
    ".dart": "dart",
    ".ex": "elixir",
    ".exs": "elixir",
}


def detect_language(paths: list[str]) -> str:
    """Retorna a linguagem mais frequente entre os caminhos informados."""
    counter: Counter[str] = Counter()
    for path in paths:
        lowered = path.lower()
        for ext, lang in EXTENSION_MAP.items():
            if lowered.endswith(ext):
                counter[lang] += 1
                break
    if not counter:
        return "unknown"
    return counter.most_common(1)[0][0]
