#!/usr/bin/env python3
"""Scan PDF -> MinerU markdown -> light cleanup -> EPUB."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CSS = ROOT / "epub.css"
MINERU = ROOT / ".venv" / "bin" / "mineru-kit"
PYTHON = ROOT / ".venv" / "bin" / "python"


def convert(
    pdf: Path,
    *,
    pages: str = "all",
    outdir: Path | None = None,
    epub_path: Path | None = None,
    log=print,
) -> Path:
    pdf = pdf.expanduser().resolve()
    if not pdf.is_file():
        raise FileNotFoundError(pdf)
    if pdf.suffix.lower() != ".pdf":
        raise ValueError("请丢入 PDF 文件")

    _require_tools()
    title, author = _pdf_meta(pdf)
    if not author:
        author = _author_from_filename(pdf.stem)
    header = _header_from_names(title, pdf.stem)
    work = outdir or (ROOT / "out" / _slug(pdf.stem))
    work.mkdir(parents=True, exist_ok=True)
    raw = work / "raw.md"
    cleaned = work / "book.md"
    meta = work / "metadata.yaml"
    epub = epub_path or (work / "book.epub")
    epub.parent.mkdir(parents=True, exist_ok=True)

    log(f"书名：{title}")
    if author:
        log(f"作者：{author}")
    log(f"页码：{pages}")
    log("开始识别。几百页大约要半小时，电脑请保持开机。")

    env = os.environ.copy()
    env["PATH"] = f"{Path.home() / '.local' / 'bin'}:/opt/homebrew/bin:" + env.get("PATH", "")
    env["MINERU_MODEL_SOURCE"] = env.get("MINERU_MODEL_SOURCE", "modelscope")
    cmd = [
        str(MINERU),
        "parse",
        str(pdf),
        "-o",
        str(raw),
        "--pages",
        pages,
        "--tier",
        "standard",
        "--ocr-mode",
        "ocr",
        "-v",
    ]
    _run(cmd, env, log, work)
    if not raw.is_file():
        raise RuntimeError("识别结束了，但没有生成 Markdown")

    log("正在整理标题、列表、页码和空白页。")
    clean_cmd = [str(PYTHON), str(ROOT / "clean_md.py"), str(raw), str(cleaned)]
    if header:
        clean_cmd.append(header)
        log(f"页眉按「{header}」去掉。")
    subprocess.run(clean_cmd, check=True, cwd=ROOT)

    meta.write_text(
        "---\n"
        f"title: {_yaml(title)}\n"
        f"author: {_yaml(author or '未知')}\n"
        "lang: zh-CN\n"
        "toc-title: 目录\n"
        "---\n",
        encoding="utf-8",
    )
    log("正在生成 EPUB。")
    pandoc = _pandoc()
    _run(
        [
            pandoc,
            str(meta),
            str(cleaned),
            "-o",
            str(epub),
            "--toc",
            "--toc-depth=2",
            "--split-level=1",
            f"--css={CSS}",
            f"--resource-path={work}",
        ],
        env,
        log,
        work,
    )
    log(f"完成：{epub}")
    return epub


def _require_tools() -> None:
    if not MINERU.is_file():
        raise RuntimeError(f"找不到 MinerU：{MINERU}")
    if shutil.which(_pandoc()) is None and not Path(_pandoc()).is_file():
        raise RuntimeError("找不到 pandoc。它应该在 ~/.local/bin/pandoc")


def _pandoc() -> str:
    local = Path.home() / ".local" / "bin" / "pandoc"
    if local.is_file():
        return str(local)
    found = shutil.which("pandoc")
    if found:
        return found
    return "pandoc"


def _pdf_meta(pdf: Path) -> tuple[str, str]:
    title = pdf.stem
    author = ""
    pdfinfo = shutil.which("pdfinfo") or "/opt/homebrew/bin/pdfinfo"
    if not Path(pdfinfo).is_file() and shutil.which("pdfinfo") is None:
        return _tidy_title(title), author
    try:
        out = subprocess.run(
            [pdfinfo, str(pdf)],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    except (subprocess.CalledProcessError, OSError):
        return _tidy_title(title), author
    for line in out.splitlines():
        if line.startswith("Title:"):
            value = _plain(line.split(":", 1)[1]).strip()
            if value:
                title = value
        elif line.startswith("Author:"):
            author = _plain(line.split(":", 1)[1]).strip().removesuffix("著").strip()
    return _tidy_title(title), author


def _author_from_filename(stem: str) -> str:
    for part in re.findall(r"[（(]([^）)]+)[）)]", stem):
        part = part.strip()
        lowered = part.lower()
        if any(token in lowered for token in ("lib.", "library", "z-lib", "zlib", "1lib")):
            continue
        if re.search(r"[A-Za-z\u4e00-\u9fff]", part) and 2 <= len(part) <= 40:
            return part
    return ""


def _tidy_title(title: str) -> str:
    title = re.sub(r"\s+", " ", title).strip()
    title = re.split(r"\s+[\(（]", title, maxsplit=1)[0].strip()
    return title or "未命名"


def _header_from_names(title: str, filename: str) -> str:
    for source in (filename, title):
        short = re.split(r"[：:（(]", source, maxsplit=1)[0].strip()
        short = re.sub(r"\s+", "", short)
        if 2 <= len(short) <= 16:
            return short
    return ""


def _slug(name: str) -> str:
    slug = re.sub(r"[^\w\u4e00-\u9fff.-]+", "-", name).strip("-")
    return (slug[:40] or "book")


def _plain(value: str) -> str:
    # Some scanned PDFs end Title/Author with a NUL. YAML rejects that character.
    return "".join(char for char in value if char == "\t" or ord(char) >= 32)


def _yaml(value: str) -> str:
    value = _plain(value)
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _run(cmd: list[str], env: dict[str, str], log, cwd: Path) -> None:
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    assert proc.stdout is not None
    interesting = ("INFO", "Error", "error", "Traceback", "window", "完成", "已解析", "YAML", "pandoc:")
    recent: list[str] = []
    for line in proc.stdout:
        text = line.replace("\r", "\n").strip()
        if not text:
            continue
        recent.append(text[:400])
        del recent[:-12]
        if any(token in text for token in interesting):
            log(text)
        match = re.search(r"window\s+(\d+)/(\d+).*pages\s+(\d+)-(\d+)/(\d+)", text)
        if match:
            log(f"进度：第 {match.group(1)}/{match.group(2)} 段，页 {match.group(3)}–{match.group(4)} / {match.group(5)}")
    code = proc.wait()
    if code != 0:
        detail = "\n".join(recent[-6:])
        raise RuntimeError(f"命令失败（退出码 {code}）：{cmd[0]}\n{detail}")


def main() -> None:
    if len(sys.argv) < 2:
        print("用法: python pipeline.py <PDF> [页码] [输出目录]", file=sys.stderr)
        sys.exit(2)
    pdf = Path(sys.argv[1])
    pages = sys.argv[2] if len(sys.argv) > 2 else "all"
    outdir = Path(sys.argv[3]) if len(sys.argv) > 3 else None
    convert(pdf, pages=pages, outdir=outdir)


if __name__ == "__main__":
    main()
