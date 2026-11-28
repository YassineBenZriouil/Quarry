"""Headless command-line interface: ``quarry`` (also ``python -m quarry``).

Commands::

    quarry extract <inputs...> [options]     OCR / extract files and folders
    quarry search <query>                    full-text search of the library
    quarry library list|show|delete|export|stats|vacuum|jobs
    quarry engines                           OCR engines, availability, languages
    quarry doctor                            environment diagnostics (support tickets)
    quarry gui                               launch the desktop app
    quarry --version

Backward compatibility with the original ``Main.py``: ``quarry extract <folder or
files>`` without ``-f`` writes ``extracted_text.txt`` (in the current directory, or
``-o``) in the classic ``--- name ---`` format.

Exit codes: 0 success · 1 some files/exports failed or a library item was not found ·
2 usage error / nothing to process · 130 cancelled (Ctrl+C). Plain stdout, no colours.
Human progress goes to stderr; ``--json-progress`` writes JSON lines to stdout.
Built on argparse + ``quarry.core`` only (Qt is imported only by ``gui``).
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform as _py_platform
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import datetime
from importlib import metadata
from pathlib import Path
from typing import Any, TextIO

from quarry import __version__
from quarry.core import platform as qplatform
from quarry.core import settings as qsettings
from quarry.core.corrections import classic_text, document_text
from quarry.core.pipeline_types import (
    CancelToken,
    EnhanceOptions,
    EnhancePreset,
    ExportFormat,
    ExportTarget,
    JobCancelled,
    JobSpec,
    PdfMode,
    ProgressEvent,
)

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_CANCELLED = 130

CLASSIC = "classic"
CLASSIC_FILENAME = "extracted_text.txt"
CLASSIC_ERROR_TEXT = "Error reading image."

__all__ = ["main", "build_parser", "write_classic"]


# =========================================================================== helpers


class _Usage(Exception):
    """User error -> message on stderr, exit code 2."""


def _out() -> TextIO:
    return sys.stdout


def _err(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _setup_streams() -> None:
    """Never crash on a console that cannot encode a character (Windows cp1252)."""
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError, OSError):
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]


def _parse_langs(value: str) -> list[str]:
    langs = [p.strip() for p in value.replace(",", "+").split("+") if p.strip()]
    if not langs:
        raise argparse.ArgumentTypeError("expected language codes like eng or eng+fra")
    return langs


def _open_library(args: argparse.Namespace):  # -> Library
    from quarry.core.library import Library

    return Library(Path(args.db) if args.db else None)


def _json_default(o: Any) -> Any:
    if isinstance(o, datetime):
        return o.isoformat()
    if isinstance(o, Path):
        return str(o)
    raise TypeError(type(o).__name__)


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, default=_json_default), file=_out())


def _atomic_write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path


@contextlib.contextmanager
def _sigint_cancels(token: CancelToken):
    """First Ctrl+C cancels gracefully (between pages), a second one aborts hard.

    Works on Windows consoles too (Python maps CTRL_C_EVENT to SIGINT in the main thread).
    """

    def handler(signum: int, frame: Any) -> None:
        if token.cancelled:
            raise KeyboardInterrupt
        token.cancel()
        _err("Cancelling after the current page… (press Ctrl+C again to abort)")

    if threading.current_thread() is not threading.main_thread():
        yield
        return
    previous = signal.signal(signal.SIGINT, handler)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, previous)


# =========================================================================== classic txt


def write_classic(
    files: Sequence[Path],
    texts: dict[str, str | None],
    dest: Path,
) -> Path:
    """Write the original ``Main.py`` format: for each file ``--- name ---\\n<text>\\n\\n``.
    ``texts`` maps ``str(path)`` to its text, or None for a file that failed (written as
    ``Error reading image.`` like the original)."""
    parts = []
    for f in files:
        text = texts.get(str(f))
        parts.append(f"--- {Path(f).name} ---\n{CLASSIC_ERROR_TEXT if text is None else text}\n\n")
    return _atomic_write_text(dest, "".join(parts))


def _classic_dest(output: str | None) -> Path:
    if not output:
        return Path.cwd() / CLASSIC_FILENAME
    out = Path(output)
    if out.is_dir() or output.endswith(("/", "\\")) or not out.suffix:
        return out / CLASSIC_FILENAME
    return out


def _export_targets(
    formats: list[ExportFormat], output: str | None, merge: bool, inputs: list[Path]
) -> list[ExportTarget]:
    out = Path(output) if output else Path.cwd()
    looks_like_file = bool(output) and bool(out.suffix) and not out.is_dir()
    targets: list[ExportTarget] = []
    for fmt in formats:
        if merge or looks_like_file:
            if looks_like_file:
                path = out if len(formats) == 1 else out.with_suffix(fmt.extension)
            else:
                path = out / qplatform.sanitize_filename(f"merged{fmt.extension}")
            targets.append(ExportTarget(fmt, path, {"single_file": True}))
        else:
            targets.append(ExportTarget(fmt, out))
    many = len(inputs) > 1 or any(p.is_dir() for p in inputs)
    if formats and looks_like_file and not merge and many:
        raise _Usage("-o points to a file but several inputs were given: add --merge or use a dir")
    return targets


# =========================================================================== extract


class _ProgressPrinter:
    def __init__(self, json_mode: bool, quiet: bool) -> None:
        self.json_mode = json_mode
        self.quiet = quiet

    def __call__(self, ev: ProgressEvent) -> None:
        if self.json_mode:
            payload = {"type": "progress", **asdict(ev)}
            payload["status"] = ev.status.value
            print(json.dumps(payload, ensure_ascii=False), file=_out(), flush=True)
            return
        if self.quiet:
            if ev.error:
                _err(f"error: {ev.file or ''} {ev.error}".strip())
            return
        _err(f"[{int(ev.fraction * 100):3d}%] {ev.message}")


def cmd_extract(args: argparse.Namespace) -> int:
    from quarry.core import pipeline
    from quarry.core.engines.base import OcrOptions, PageLayout

    s = qsettings.load()
    template = _load_template(args.template) if args.template else None
    # With --template and no -f, only the fields file is written (no classic txt).
    raw_formats: list[str] = args.format or ([] if template is not None else [CLASSIC])
    classic = CLASSIC in raw_formats
    formats = [ExportFormat(f) for f in dict.fromkeys(raw_formats) if f != CLASSIC]
    try:
        layout = PageLayout(s.layout)
    except ValueError:
        layout = PageLayout.AUTO
    ocr = OcrOptions(
        languages=args.lang or list(s.languages) or ["eng"],
        layout=layout,
        psm=args.psm,
        handwriting=args.handwriting or s.handwriting,
        dpi=args.dpi or s.dpi,
        min_confidence=args.min_confidence if args.min_confidence is not None else s.min_confidence,
    )
    try:
        preset = EnhancePreset(args.enhance or s.enhance_preset)
        pdf_mode = PdfMode(args.pdf_mode or s.pdf_mode)
    except ValueError as exc:
        raise _Usage(str(exc)) from exc
    inputs = [Path(p) for p in args.inputs]
    targets = _export_targets(formats, args.output, args.merge, inputs)
    spec = JobSpec(
        inputs=inputs,
        engine=args.engine or s.engine,
        ocr=ocr,
        enhance=EnhanceOptions(preset=preset),
        pdf_mode=pdf_mode,
        detect_tables=bool(args.tables),
        extract_entities=bool(args.entities),
        exports=targets,
        save_to_library=not args.no_library and s.save_to_library,
        recursive=args.recursive,
    )
    library = _open_library(args) if spec.save_to_library else None
    printer = _ProgressPrinter(args.json_progress, args.quiet)
    token = CancelToken()
    try:
        with _sigint_cancels(token):
            outcome = pipeline.run_job_detailed(
                spec,
                printer,
                token,
                max_workers=max(1, args.jobs),
                use_cache=args.cache,
                library=library,
            )
    except (JobCancelled, KeyboardInterrupt):
        if args.json_progress:
            print(json.dumps({"type": "summary", "status": "cancelled"}), file=_out())
        else:
            _err("Cancelled.")
        return EXIT_CANCELLED
    except Exception as exc:  # whole-job failure (e.g. ingest unavailable)
        _err(f"error: {type(exc).__name__}: {exc}")
        return EXIT_FAILED
    finally:
        if library is not None:
            library.close()

    if not outcome.files and not outcome.failures:
        _err("error: no supported files found in the given inputs")
        return EXIT_USAGE

    written = list(outcome.exported)
    if classic:
        texts: dict[str, str | None] = {
            r.document.source_path: classic_text(r.document) for r in outcome.results
        }
        for f in outcome.failures:
            texts.setdefault(f.path, None)
        order = list(outcome.files) + [
            Path(f.path) for f in outcome.failures if Path(f.path) not in outcome.files
        ]
        try:
            written.append(write_classic(order, texts, _classic_dest(args.output)))
        except OSError as exc:
            outcome.export_errors.append(f"classic txt failed: {exc}")

    fields_rows: list[dict[str, Any]] = []
    if template is not None:
        try:
            path, fields_rows = _write_fields(template, outcome.results, args)
            written.append(path)
        except (OSError, ValueError) as exc:
            outcome.export_errors.append(f"template fields export failed: {exc}")

    if args.json_progress:
        print(
            json.dumps(
                {
                    "type": "summary",
                    "status": outcome.status.value,
                    "job_id": outcome.job_id,
                    "files": len(outcome.files),
                    "processed": len(outcome.results),
                    "pages": outcome.page_count,
                    "failed": [f.to_dict() for f in outcome.failures],
                    "cached": outcome.cached,
                    "exported": [str(p) for p in written],
                    "export_errors": outcome.export_errors,
                    "doc_ids": outcome.doc_ids,
                    "elapsed_ms": round(outcome.elapsed_ms, 1),
                    **({"fields": fields_rows} if template is not None else {}),
                },
                ensure_ascii=False,
            ),
            file=_out(),
            flush=True,
        )
    else:
        for f in outcome.failures:
            _err(f"failed: {f.path}: {f.error}")
        for e in outcome.export_errors:
            _err(f"error: {e}")
        if not args.quiet:
            for p in written:
                print(f"Wrote {p}", file=_out())
            print(
                f"{len(outcome.results)} file(s), {outcome.page_count} page(s) in "
                f"{outcome.elapsed_ms / 1000:.1f}s"
                + (f", {len(outcome.failures)} failed" if outcome.failures else ""),
                file=_out(),
            )
    return EXIT_FAILED if outcome.failures or outcome.export_errors else EXIT_OK


def _load_template(path_str: str) -> Any:
    from quarry.core.extract import TemplateError, load_template

    try:
        return load_template(Path(path_str))
    except FileNotFoundError as exc:
        raise _Usage(f"template not found: {path_str}") from exc
    except (TemplateError, ValueError, OSError) as exc:
        raise _Usage(f"invalid template {path_str}: {exc}") from exc


def _fields_dest(args: argparse.Namespace) -> Path:
    """``--fields-out`` as given, else ``fields.<fmt>`` in the -o directory (or next to
    the -o file, or the current directory)."""
    fmt = args.fields_format
    if args.fields_out:
        dest = Path(args.fields_out)
        if dest.suffix or not fmt:
            return dest
        return dest / f"fields.{fmt}"
    out = Path(args.output) if args.output else Path.cwd()
    if out.suffix and not out.is_dir():
        out = out.parent
    return out / f"fields.{fmt or 'csv'}"


def _write_fields(
    template: Any, results: list[Any], args: argparse.Namespace
) -> tuple[Path, list[dict[str, Any]]]:
    from quarry.core.export import write_template_rows
    from quarry.core.extract import apply_template_batch

    rows = apply_template_batch(results, template)
    dest = _fields_dest(args)
    path = write_template_rows(
        rows,
        dest,
        args.fields_format if not dest.suffix else None,
        fields=[f.name for f in template.fields],
        template_name=template.name,
    )
    return path, rows


# =========================================================================== search/library


def _resolve(lib: Any, doc_id: str) -> str | None:
    if lib.summary(doc_id) is not None:
        return doc_id
    return lib.resolve_id(doc_id)


def cmd_search(args: argparse.Namespace) -> int:
    query = " ".join(args.query)
    with _open_library(args) as lib:
        hits = lib.search(
            query,
            limit=args.limit,
            offset=args.offset,
            kind=args.kind,
            tag=args.tag,
            entity_kind=args.entity,
            date_from=args.date_from,
            date_to=args.date_to,
        )
    if args.json:
        _print_json([asdict(h) for h in hits])
        return EXIT_OK
    if not hits:
        print("No matches.", file=_out())
        return EXIT_OK
    for h in hits:
        print(f"{h.title}  (page {h.page + 1})  {h.doc_id}", file=_out())
        print(f"    {h.snippet}", file=_out())
    return EXIT_OK


def _summary_dict(s: Any) -> dict[str, Any]:
    return asdict(s)


def cmd_library(args: argparse.Namespace) -> int:
    action = args.library_cmd
    with _open_library(args) as lib:
        if action == "list":
            docs = lib.list_documents(
                args.sort,
                args.limit,
                args.offset,
                kind=args.kind,
                tag=args.tag,
                favorite=True if args.favorites else None,
            )
            if args.json:
                _print_json([_summary_dict(d) for d in docs])
            else:
                if not docs:
                    print("Library is empty.", file=_out())
                for d in docs:
                    tags = f"  [{', '.join(d.tags)}]" if d.tags else ""
                    star = "* " if d.favorite else ""
                    print(
                        f"{d.doc_id}  {d.created_at:%Y-%m-%d %H:%M}  {d.kind:<5} "
                        f"{d.page_count:>3}p  {star}{d.title}{tags}",
                        file=_out(),
                    )
            return EXIT_OK
        if action == "show":
            doc_id = _resolve(lib, args.doc_id)
            res = lib.get(doc_id) if doc_id else None
            if res is None:
                _err(f"error: no document {args.doc_id!r}")
                return EXIT_FAILED
            if args.json:
                _print_json(res.to_dict())
            elif args.text:
                print(document_text(res.document), file=_out())
            else:
                s = lib.summary(doc_id)
                print(f"id:       {doc_id}", file=_out())
                print(f"title:    {s.title}", file=_out())
                print(f"source:   {s.source_path}", file=_out())
                print(f"kind:     {s.kind}, {s.page_count} page(s), engine {s.engine}", file=_out())
                print(f"added:    {s.created_at.isoformat()}", file=_out())
                print(f"tags:     {', '.join(s.tags) or '-'}", file=_out())
                if s.notes:
                    print(f"notes:    {s.notes}", file=_out())
                print(f"entities: {len(res.entities)}", file=_out())
                for e in res.entities[:20]:
                    print(f"  {e.kind.value:<9} {e.normalized or e.value}", file=_out())
                print("", file=_out())
                print(document_text(res.document), file=_out())
            return EXIT_OK
        if action == "delete":
            code = EXIT_OK
            for raw in args.doc_ids:
                doc_id = _resolve(lib, raw)
                if doc_id and lib.delete(doc_id):
                    print(f"Deleted {doc_id}", file=_out())
                else:
                    _err(f"error: no document {raw!r}")
                    code = EXIT_FAILED
            return code
        if action == "export":
            dest = Path(args.dest)
            fmt = args.format or ("json" if dest.suffix.lower() == ".json" else "sqlite")
            path = lib.export_json(dest) if fmt == "json" else lib.backup(dest)
            print(f"Wrote {path}", file=_out())
            return EXIT_OK
        if action == "stats":
            st = lib.stats()
            if args.json:
                _print_json(asdict(st))
            else:
                for k, v in asdict(st).items():
                    print(f"{k}: {v}", file=_out())
            return EXIT_OK
        if action == "vacuum":
            lib.vacuum()
            print("Library compacted.", file=_out())
            return EXIT_OK
        if action == "jobs":
            if args.clear:
                n = lib.clear_jobs()
                print(f"Cleared {n} job(s).", file=_out())
                return EXIT_OK
            jobs = lib.list_jobs(args.limit)
            if args.json:
                _print_json([asdict(j) for j in jobs])
            else:
                for j in jobs:
                    print(
                        f"{j.job_id}  {j.created_at:%Y-%m-%d %H:%M}  {j.status:<9} "
                        f"{j.n_done}/{j.n_files} files  {j.n_failed} failed  "
                        f"{j.elapsed_ms / 1000:.1f}s",
                        file=_out(),
                    )
            return EXIT_OK
    raise _Usage(f"unknown library command {action!r}")


# =========================================================================== engines/doctor


def _engine_rows() -> list[dict[str, Any]]:
    from quarry.core.engines import registry

    rows: list[dict[str, Any]] = []
    for info in registry.list_engines():
        row: dict[str, Any] = {
            "name": info.name,
            "display_name": info.display_name,
            "available": info.available,
            "handwriting": info.supports_handwriting,
            "reason": info.reason,
            "languages": [],
            "version": None,
        }
        if info.available:
            try:
                eng = registry.get(info.name)
                row["languages"] = list(eng.available_languages())
                row["version"] = eng.version()
            except Exception as exc:
                row["reason"] = f"{type(exc).__name__}: {exc}"
        rows.append(row)
    return rows


def cmd_engines(args: argparse.Namespace) -> int:
    rows = _engine_rows()
    tess = qplatform.find_tesseract()
    if args.json:
        _print_json({"engines": rows, "tesseract_path": tess})
        return EXIT_OK
    for r in rows:
        state = "available" if r["available"] else f"unavailable ({r['reason'] or 'unknown'})"
        ver = f" {r['version']}" if r["version"] else ""
        print(f"{r['name']:<10} {r['display_name']}{ver}: {state}", file=_out())
        if r["languages"]:
            langs = r["languages"]
            shown = ", ".join(langs[:30]) + (f" … (+{len(langs) - 30})" if len(langs) > 30 else "")
            print(f"           languages: {shown}", file=_out())
    print(f"tesseract binary: {tess or 'not found'}", file=_out())
    return EXIT_OK


def _run_quiet(cmd: list[str], timeout: float = 15.0) -> str | None:
    try:
        proc = subprocess.run(  # noqa: S603 - fixed argument list, no shell
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            **qplatform.subprocess_kwargs(),  # type: ignore[arg-type]
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return (proc.stdout or "") + (proc.stderr or "")


def _pkg_version(*names: str) -> str | None:
    for n in names:
        with contextlib.suppress(metadata.PackageNotFoundError):
            return metadata.version(n)
    return None


def _writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path, prefix=".quarry-probe-", delete=True):
            pass
        return True
    except OSError:
        return False


def doctor_info(db: Path | None = None) -> dict[str, Any]:
    """Collect environment diagnostics as a JSON-safe dict (never raises)."""
    from quarry.core.library import fts5_available

    os_name = (
        "windows"
        if qplatform.IS_WINDOWS
        else "macos"
        if qplatform.IS_MAC
        else "linux"
        if qplatform.IS_LINUX
        else "other"
    )
    info: dict[str, Any] = {
        "quarry": __version__,
        "frozen": qplatform.is_frozen(),
        "os": os_name,
        "platform": _py_platform.platform(),
        "machine": _py_platform.machine(),
        "python": sys.version.split()[0],
        "executable": sys.executable,
    }
    tess = qplatform.find_tesseract()
    tinfo: dict[str, Any] = {"path": tess, "version": None, "languages": [], "tessdata": None}
    if tess:
        out = _run_quiet([tess, "--version"])
        if out:
            tinfo["version"] = out.strip().splitlines()[0]
        out = _run_quiet([tess, "--list-langs"])
        if out:
            tinfo["languages"] = [
                ln.strip() for ln in out.splitlines()[1:] if ln.strip() and " " not in ln.strip()
            ]
        tinfo["tessdata"] = qplatform.tessdata_dir(tess)
    else:
        tinfo["candidates"] = qplatform.tesseract_candidates()
    info["tesseract"] = tinfo
    info["packages"] = {
        "numpy": _pkg_version("numpy"),
        "opencv": _pkg_version("opencv-python", "opencv-python-headless"),
        "pymupdf": _pkg_version("pymupdf", "PyMuPDF"),
        "onnxruntime": _pkg_version("onnxruntime"),
        "rapidocr-onnxruntime": _pkg_version("rapidocr-onnxruntime", "rapidocr_onnxruntime"),
        "pillow": _pkg_version("pillow", "Pillow"),
        "PySide6": _pkg_version("PySide6"),
        "openpyxl": _pkg_version("openpyxl"),
        "python-docx": _pkg_version("python-docx"),
        "platformdirs": _pkg_version("platformdirs"),
        "torch": _pkg_version("torch"),
        "transformers": _pkg_version("transformers"),
    }
    try:
        import onnxruntime  # noqa: F401 - import check only

        info["onnxruntime_providers"] = list(onnxruntime.get_available_providers())
    except Exception as exc:
        info["onnxruntime_providers"] = f"unavailable: {type(exc).__name__}: {exc}"
    info["sqlite"] = {"version": sqlite3.sqlite_version, "fts5": fts5_available()}
    dirs: dict[str, Any] = {}
    for name, fn in (
        ("config", qsettings.config_dir),
        ("data", qsettings.data_dir),
        ("cache", qsettings.cache_dir),
        ("models", qsettings.models_dir),
    ):
        try:
            p = fn()
            dirs[name] = {"path": str(p), "writable": _writable(p)}
        except Exception as exc:
            dirs[name] = {"path": None, "writable": False, "error": str(exc)}
    info["dirs"] = dirs
    try:
        db_path = db or qsettings.library_db_path()
        info["library"] = {
            "path": str(db_path),
            "exists": db_path.exists(),
            "size_bytes": db_path.stat().st_size if db_path.exists() else 0,
        }
    except Exception as exc:
        info["library"] = {"error": str(exc)}
    try:
        info["engines"] = [
            {k: r[k] for k in ("name", "available", "reason", "version")} for r in _engine_rows()
        ]
    except Exception as exc:
        info["engines"] = f"error: {exc}"
    info["env"] = {
        k: os.environ.get(k) for k in ("QUARRY_HOME", "TESSDATA_PREFIX") if os.environ.get(k)
    }
    return info


def cmd_doctor(args: argparse.Namespace) -> int:
    info = doctor_info(Path(args.db) if args.db else None)
    if args.json:
        _print_json(info)
        return EXIT_OK

    def emit(prefix: str, value: Any) -> None:
        if isinstance(value, dict):
            for k, v in value.items():
                emit(f"{prefix}.{k}" if prefix else k, v)
        elif isinstance(value, list) and value and isinstance(value[0], dict):
            for item in value:
                name = item.get("name", "?")
                rest = ", ".join(f"{k}={v}" for k, v in item.items() if k != "name")
                print(f"{prefix}.{name}: {rest}", file=_out())
        elif isinstance(value, list):
            print(f"{prefix}: {', '.join(map(str, value)) or '-'}", file=_out())
        else:
            print(f"{prefix}: {value}", file=_out())

    print(f"Quarry {__version__} diagnostics", file=_out())
    emit("", info)
    return EXIT_OK


def cmd_gui(args: argparse.Namespace) -> int:
    from quarry.app import main as gui_main

    return int(gui_main(list(args.qt_args)) or 0)


# =========================================================================== parser


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="quarry",
        description="Quarry: local-first image & document intelligence (OCR, tables, search).",
    )
    p.add_argument("--version", action="version", version=f"quarry {__version__}")
    p.add_argument("--db", metavar="PATH", help="library database (default: user data dir)")
    sub = p.add_subparsers(dest="command", metavar="COMMAND")

    fmt_choices = [CLASSIC, *(f.value for f in ExportFormat)]
    x = sub.add_parser(
        "extract",
        aliases=["ocr"],
        help="extract text/tables/entities from images and PDFs",
        description="Without -f, writes extracted_text.txt in the classic Img-To-Txt format.",
    )
    x.add_argument("inputs", nargs="+", help="files and/or folders")
    x.add_argument("--engine", help="auto, tesseract, rapidocr, trocr… (default: settings)")
    x.add_argument("--lang", type=_parse_langs, help="languages, e.g. eng or eng+fra")
    x.add_argument("--enhance", choices=[e.value for e in EnhancePreset], help="enhance preset")
    x.add_argument("--pdf-mode", choices=[m.value for m in PdfMode], help="PDF text layer mode")
    x.add_argument(
        "--tables", action=argparse.BooleanOptionalAction, default=False, help="detect tables"
    )
    x.add_argument(
        "--entities",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="extract entities (emails, dates, amounts…)",
    )
    x.add_argument("--handwriting", action="store_true", help="prefer handwriting recognition")
    x.add_argument("--dpi", type=int, help="render/OCR resolution (default: settings)")
    x.add_argument("--psm", type=int, help="explicit Tesseract page segmentation mode")
    x.add_argument("--min-confidence", type=float, help="drop words below this (0..1)")
    x.add_argument(
        "-f",
        "--format",
        action="append",
        choices=fmt_choices,
        help="output format (repeatable); default: classic extracted_text.txt",
    )
    x.add_argument("-o", "--output", help="output directory (or file with --merge)")
    x.add_argument("--merge", action="store_true", help="merge all inputs into one file/format")
    x.add_argument("-r", "--recursive", action="store_true", help="scan folders recursively")
    x.add_argument("--no-library", action="store_true", help="do not save into the library")
    x.add_argument("-j", "--jobs", type=int, default=1, help="files processed in parallel")
    x.add_argument(
        "--cache", action="store_true", help="reuse library results for identical files and options"
    )
    x.add_argument(
        "--json-progress", action="store_true", help="machine-readable JSON lines on stdout"
    )
    x.add_argument(
        "--template",
        metavar="FILE",
        help="field template (JSON): write one row of extracted fields per document; "
        "without -f only the fields file is written",
    )
    x.add_argument(
        "--fields-out",
        metavar="PATH",
        help="fields file (format from its suffix), default: <output dir>/fields.csv",
    )
    x.add_argument(
        "--fields-format",
        choices=["csv", "xlsx", "json"],
        help="fields file format when --fields-out has no suffix (default csv)",
    )
    x.add_argument("-q", "--quiet", action="store_true", help="only print errors")
    x.set_defaults(func=cmd_extract)

    s = sub.add_parser("search", help="full-text search of the library")
    s.add_argument("query", nargs="+")
    s.add_argument("--limit", type=int, default=20)
    s.add_argument("--offset", type=int, default=0)
    s.add_argument("--kind", choices=["image", "pdf", "tiff"])
    s.add_argument("--tag", action="append")
    s.add_argument("--entity", help="only documents with an entity of this kind (email, date…)")
    s.add_argument("--from", dest="date_from", help="added on/after YYYY-MM-DD")
    s.add_argument("--to", dest="date_to", help="added on/before YYYY-MM-DD")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_search)

    lib = sub.add_parser("library", help="manage the local library")
    lsub = lib.add_subparsers(dest="library_cmd", metavar="ACTION", required=True)
    ll = lsub.add_parser("list", help="list documents")
    ll.add_argument(
        "--sort",
        default="created_desc",
        choices=[
            "created_desc",
            "created_asc",
            "updated_desc",
            "title_asc",
            "title_desc",
            "pages_desc",
            "favorites_first",
        ],
    )
    ll.add_argument("--limit", type=int, default=50)
    ll.add_argument("--offset", type=int, default=0)
    ll.add_argument("--kind", choices=["image", "pdf", "tiff"])
    ll.add_argument("--tag", action="append")
    ll.add_argument("--favorites", action="store_true")
    ll.add_argument("--json", action="store_true")
    ls = lsub.add_parser("show", help="show one document")
    ls.add_argument("doc_id", help="document id (or unique prefix)")
    g = ls.add_mutually_exclusive_group()
    g.add_argument("--text", action="store_true", help="plain text only")
    g.add_argument("--json", action="store_true", help="full JSON result")
    ld = lsub.add_parser("delete", help="delete documents")
    ld.add_argument("doc_ids", nargs="+")
    le = lsub.add_parser("export", help="back up the library (SQLite copy or JSON dump)")
    le.add_argument("dest")
    le.add_argument(
        "--format",
        choices=["sqlite", "json"],
        help="default: json if DEST ends with .json, else sqlite",
    )
    lst = lsub.add_parser("stats", help="library statistics")
    lst.add_argument("--json", action="store_true")
    lsub.add_parser("vacuum", help="compact the database")
    lj = lsub.add_parser("jobs", help="job history")
    lj.add_argument("--limit", type=int, default=50)
    lj.add_argument("--clear", action="store_true", help="delete the job history")
    lj.add_argument("--json", action="store_true")
    lib.set_defaults(func=cmd_library)

    e = sub.add_parser("engines", help="list OCR engines and languages")
    e.add_argument("--json", action="store_true")
    e.set_defaults(func=cmd_engines)

    d = sub.add_parser("doctor", help="environment diagnostics")
    d.add_argument("--json", action="store_true")
    d.set_defaults(func=cmd_doctor)

    gui = sub.add_parser("gui", help="launch the desktop app")
    gui.add_argument("qt_args", nargs=argparse.REMAINDER)
    gui.set_defaults(func=cmd_gui)
    return p


def main(argv: list[str] | None = None) -> int:
    """CLI entry point; returns the process exit code."""
    _setup_streams()
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse: --help/--version (0) or usage error (2)
        return int(exc.code or 0) if isinstance(exc.code, int) else EXIT_USAGE
    func: Callable[[argparse.Namespace], int] | None = getattr(args, "func", None)
    if func is None:
        parser.print_help(sys.stderr)
        return EXIT_USAGE
    try:
        return int(func(args))
    except _Usage as exc:
        _err(f"quarry: error: {exc}")
        return EXIT_USAGE
    except KeyboardInterrupt:
        _err("Interrupted.")
        return EXIT_CANCELLED
    except BrokenPipeError:  # e.g. `quarry search x | head`
        with contextlib.suppress(Exception):
            sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
        return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
