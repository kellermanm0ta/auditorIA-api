"""Renderização do relatório HTML autocontido."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.schemas.agent_io import ConsolidatedReport

_TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"

_env = Environment(
    loader=FileSystemLoader(str(_TEMPLATE_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
    trim_blocks=True,
    lstrip_blocks=True,
)


def render_report(report: ConsolidatedReport, narrative: str | None = None) -> str:
    """Gera o HTML final do relatório."""
    template = _env.get_template("report.html.jinja")
    # Escapa '<' para evitar fechamento prematuro de <script> dentro do JSON.
    report_json = report.model_dump_json().replace("<", "\\u003c")
    return template.render(report=report, report_json=report_json, narrative=narrative)


def render_status_page(title: str, message: str, scan_id: str, *, refresh: bool = False) -> str:
    """Página simples autocontida para estados transitórios/erro (404, processing...)."""
    refresh_tag = '<meta http-equiv="refresh" content="5">' if refresh else ""
    spinner = (
        '<div class="mt-6 h-8 w-8 animate-spin rounded-full border-4 border-slate-300 '
        'border-t-slate-800 mx-auto"></div>'
        if refresh
        else ""
    )
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
{refresh_tag}
<title>{title}</title>
<script src="https://cdn.tailwindcss.com"></script></head>
<body class="bg-slate-100 grid place-items-center min-h-screen">
  <div class="bg-white rounded-2xl shadow-sm border border-slate-200 p-10 text-center max-w-md">
    <h1 class="text-xl font-semibold text-slate-800">{title}</h1>
    <p class="text-slate-600 mt-2 text-sm">{message}</p>
    <p class="text-xs text-slate-400 mt-4 font-mono">scan_id: {scan_id}</p>
    {spinner}
  </div>
</body></html>"""
