"""Ingestão de código: extração de .zip, parsing de git diff e filtro de ruído."""

from __future__ import annotations

import io
import logging
import re
import zipfile

from app.config import Settings
from app.schemas.agent_io import ScannedFile

logger = logging.getLogger(__name__)

# Diretórios que nunca interessam para análise estática.
IGNORED_DIRS = {
    ".git", "node_modules", "venv", ".venv", "env", "__pycache__", "dist",
    "build", "target", "vendor", ".next", ".nuxt", ".idea", ".vscode",
    "coverage", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox",
    "bin", "obj", ".gradle", ".terraform",
}

# Lockfiles e arquivos gerados.
IGNORED_FILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "npm-shrinkwrap.json",
    "poetry.lock", "pipfile.lock", "composer.lock", "gemfile.lock",
    "cargo.lock", "go.sum", "gradle.lockfile", "packages.lock.json",
}

# Extensões binárias / irrelevantes.
IGNORED_EXTENSIONS = {
    ".pyc", ".pyo", ".class", ".o", ".obj", ".so", ".dll", ".dylib", ".exe",
    ".bin", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".svg", ".webp",
    ".pdf", ".zip", ".tar", ".gz", ".rar", ".7z", ".mp3", ".mp4", ".mov",
    ".avi", ".woff", ".woff2", ".ttf", ".eot", ".otf", ".map", ".min.js",
    ".min.css", ".lock", ".log", ".db", ".sqlite", ".sqlite3", ".DS_Store",
}

MAX_COMPRESSION_RATIO = 200  # proteção contra zip-bomb


class IngestError(ValueError):
    """Erro de ingestão (payload inválido, grande demais, etc.)."""


def normalize_path(path: str) -> str:
    """Normaliza separadores e remove prefixos './' e '/' sem destruir nomes como '.git'."""
    normalized = path.replace("\\", "/").strip()
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized.lstrip("/")


def is_relevant_path(path: str) -> bool:
    """Retorna True se o arquivo deve ser analisado."""
    normalized = normalize_path(path)
    if not normalized:
        return False

    parts = normalized.split("/")
    if any(part in IGNORED_DIRS for part in parts[:-1]):
        return False

    filename = parts[-1]
    if filename in IGNORED_FILES or filename.lower() in {f.lower() for f in IGNORED_FILES}:
        return False

    lowered = normalized.lower()
    if any(lowered.endswith(ext) for ext in IGNORED_EXTENSIONS):
        return False

    return True


def _truncate(content: str, limit: int) -> str:
    if len(content) <= limit:
        return content
    return content[:limit] + "\n... [truncado: excedeu o limite de caracteres da análise]\n"


def extract_zip(data: bytes, settings: Settings) -> list[ScannedFile]:
    """Extrai arquivos relevantes de um .zip, com proteção contra zip-bomb e path traversal."""
    files: list[ScannedFile] = []
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise IngestError(f"Arquivo .zip inválido: {exc}") from exc

    with archive:
        for info in archive.infolist():
            if info.is_dir():
                continue

            name = info.filename.replace("\\", "/")
            # Proteção contra path traversal.
            if name.startswith("/") or ".." in name.split("/"):
                logger.warning("Ignorando caminho suspeito no zip: %s", name)
                continue
            if not is_relevant_path(name):
                continue

            # Proteção contra zip-bomb por razão de compressão.
            if info.compress_size > 0 and (info.file_size / max(info.compress_size, 1)) > MAX_COMPRESSION_RATIO:
                logger.warning("Possível zip-bomb detectado em %s — ignorando.", name)
                continue

            if len(files) >= settings.max_files:
                logger.warning("Limite de %d arquivos atingido; truncando ingestão.", settings.max_files)
                break

            try:
                raw = archive.read(info)
            except (RuntimeError, zipfile.BadZipFile) as exc:
                logger.warning("Falha ao ler %s do zip: %s", name, exc)
                continue

            text = _decode(raw)
            if text is None:
                continue

            files.append(
                ScannedFile(
                    path=normalize_path(name),
                    content=_truncate(text, settings.max_chars_per_file),
                    is_new=True,
                )
            )

    return files


def _decode(raw: bytes) -> str | None:
    """Decodifica bytes como texto UTF-8; devolve None para binários."""
    if b"\x00" in raw[:1024]:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return raw.decode("latin-1")
        except UnicodeDecodeError:
            return None


_HUNK_HEADER = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_DIFF_FILE = re.compile(r"^\+\+\+ b?(/.*)$")


def parse_diff(diff_text: str, settings: Settings) -> list[ScannedFile]:
    """Converte um unified diff em arquivos com apenas as linhas relevantes (economia de tokens)."""
    if not diff_text.strip():
        raise IngestError("Diff vazio.")

    files: dict[str, ScannedFile] = {}
    current: ScannedFile | None = None
    new_line_no = 0

    for line in diff_text.splitlines():
        file_match = _DIFF_FILE.match(line)
        if file_match:
            path = normalize_path(file_match.group(1))
            if path == "dev/null" or not is_relevant_path(path):
                current = None
                continue
            current = ScannedFile(path=path, content="", changed_ranges=[])
            files[path] = current
            continue

        hunk_match = _HUNK_HEADER.match(line)
        if hunk_match:
            new_line_no = int(hunk_match.group(1))
            continue

        if current is None:
            continue

        if not line:
            # Linha em branco dentro do hunk mantém a numeração.
            current.content += "\n"
            new_line_no += 1
            continue

        marker, text = line[0], line[1:]
        if marker == "+":
            start = new_line_no
            current.content += text + "\n"
            current.changed_ranges.append((start, start))
            new_line_no += 1
        elif marker == " ":
            current.content += text + "\n"
            new_line_no += 1
        # '-' (linha removida) é ignorado — não existe no head.

    result: list[ScannedFile] = []
    for scanned in files.values():
        if not scanned.content.strip():
            continue
        scanned.content = _truncate(scanned.content, settings.max_chars_per_file)
        result.append(scanned)
        if len(result) >= settings.max_files:
            break
    return result


def enforce_total_limit(files: list[ScannedFile], settings: Settings) -> list[ScannedFile]:
    """Corta o conjunto de arquivos para respeitar o orçamento total de caracteres."""
    total = 0
    kept: list[ScannedFile] = []
    for scanned in files:
        size = len(scanned.content)
        if total + size > settings.max_total_chars and kept:
            break
        kept.append(scanned)
        total += size
    return kept
