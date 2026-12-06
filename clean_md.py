#!/usr/bin/env python3
"""Light cleanup for MinerU markdown from a scanned Chinese book.

Keeps structure. Drops page furniture, decorative junk, and repeated labels.
Joins split chapter titles. Turns MinerU HTML footnotes into Markdown notes.
Turns bullet lines MinerU left as plain text into Markdown lists.
Does not try to proofread OCR errors.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

HEADER = "儿童健康讲记"
PAGE_NUM = re.compile(r"^\d{1,4}$")
FW_PAGE = re.compile(r"^[０-９]{1,4}$")
CJK = re.compile(r"[\u4e00-\u9fff]")
HASH = re.compile(r"^(#{1,6})\s+(.*)$")
UNIT = r"第[一二三四五六七八九十百零〇0-9]+(?:篇|章|讲|节|个练习)"
UNIT_RE = re.compile(rf"^({UNIT})(.*)$")
BLANK_PAGE = re.compile(
    r"^(The image provided is completely blank\b.*|"
    r"The quick brown fox jumps over the lazy dog\.|"
    r"The Ground Truth image displays\b.*)$",
    re.IGNORECASE,
)
FOOTNOTE = re.compile(
    r"^<small>\s*<span\b[^>]*\bdocvortex-page-footnote\b[^>]*>(.*)</span>\s*</small>\s*$",
    re.IGNORECASE | re.DOTALL,
)
DOT_BULLET = re.compile(r"^[·•・●○]\s*(.*)$")
DASH_BULLET = re.compile(r"^\\-\s+(.*)$")
SUP = re.compile(r"\$\^\{(\d+)\}\$")
BOOK_PARTS = {
    "开场白",
    "前言",
    "序",
    "序言",
    "自序",
    "引言",
    "楔子",
    "导言",
    "尾声",
    "后记",
    "跋",
    "致谢",
    "附录",
    "参考文献",
    "关于作者",
    "作者简介",
}
META_HINTS = (
    "cip",
    "isbn",
    "版权",
    "著作权",
    "copyright",
    "translation published",
    "all rights reserved",
    "核字",
)


def clean(text: str, header: str | None = None) -> str:
    if header is None:
        header = HEADER
    lines = [line.rstrip() for line in text.splitlines()]
    kept, notes = _walk(lines, header)
    kept = _normalize_headings(kept, header)
    kept = _demote_repeated(kept)
    kept = _promote_lists(kept)
    if notes:
        kept.extend(["", *notes])
    kept = [_fix_colon(line) for line in kept]
    text = "\n".join(kept)
    text = re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
    text = text.replace("　", "")
    return text


def _walk(lines: list[str], header: str) -> tuple[list[str], list[str]]:
    kept: list[str] = []
    notes: list[str] = []
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        if _is_header_line(stripped, header) or _is_page_num(stripped) or BLANK_PAGE.match(stripped):
            i += 1
            continue
        footnote = _parse_footnote(stripped)
        if footnote is not None:
            i = _take_footnote(lines, i, kept, notes, footnote)
            continue
        if not stripped:
            kept.append("")
            i += 1
            continue
        simplified = _apply_math(stripped)
        body = _heading_body(simplified)
        if body is None or not body.strip(" ;；."):
            i += 1
            continue
        if _is_short_chapter(body):
            unit = _split_unit(body)
            if unit is not None and not unit[1]:
                title, nxt = _next_chapter_title(lines, i + 1)
                if title:
                    kept.extend(["", f"# {unit[0]} {title}"])
                    i = nxt
                    continue
                kept.extend(["", f"# {unit[0]}"])
                i += 1
                continue
            if unit is not None:
                kept.extend(["", f"# {unit[0]} {unit[1]}".rstrip()])
                i += 1
                continue
        kept.append(simplified)
        i += 1
    kept = [SUP.sub("", line) for line in kept]
    return kept, notes


def _take_footnote(
    lines: list[str],
    index: int,
    kept: list[str],
    notes: list[str],
    footnote: tuple[str | None, str],
) -> int:
    number, body = footnote
    if not body:
        return index + 1
    fid = f"f{len(notes) + 1}"
    notes.append(f"[^{fid}]: {body}")
    attached = _attach_marker(kept, number, fid)
    while kept and kept[-1] == "":
        kept.pop()
    nxt = index + 1
    while nxt < len(lines) and not lines[nxt].strip():
        nxt += 1
    if nxt < len(lines) and kept and _can_join(kept[-1], lines[nxt].strip()):
        kept[-1] = kept[-1].rstrip() + _simplify_math(lines[nxt].strip())
        nxt += 1
    elif not attached and kept and _is_prose(kept[-1]):
        prev = kept[-1].rstrip()
        if number:
            prev = re.sub(rf"{re.escape(number)}[)）]?$", "", prev)
        kept[-1] = prev + f"[^{fid}]"
    return nxt


def _attach_marker(kept: list[str], number: str | None, fid: str) -> bool:
    if not number:
        return False
    token = f"$^{{{number}}}$"
    seen = 0
    for idx in range(len(kept) - 1, -1, -1):
        if not kept[idx].strip():
            continue
        seen += 1
        if token in kept[idx]:
            kept[idx] = kept[idx].replace(token, f"[^{fid}]", 1)
            return True
        if seen >= 12:
            break
    return False


def _parse_footnote(line: str) -> tuple[str | None, str] | None:
    match = FOOTNOTE.match(line)
    if not match:
        return None
    text = re.sub(r"<[^>]+>", "", match.group(1))
    text = _simplify_math(text).strip()
    numbered = re.match(r"^(?:\$\^\{(\d+)\}\$|(\d+))\s*(.*)$", text)
    if not numbered:
        return None, text
    number = numbered.group(1) or numbered.group(2)
    return number, numbered.group(3).strip()


def _normalize_headings(lines: list[str], header: str) -> list[str]:
    out: list[str] = []
    for line in lines:
        match = HASH.match(line.strip())
        if not match:
            out.append(line)
            continue
        level = len(match.group(1))
        text = match.group(2).strip()
        rewritten = _rewrite_heading(level, text, header)
        if rewritten:
            out.append(rewritten)
    return out


def _rewrite_heading(level: int, text: str, header: str) -> str | None:
    if _is_decorative(text):
        return None
    if header and _starts_with_header(text, header) and _split_unit(text) is None:
        return None
    if len(text) > 80 or _is_metadata_heading(text):
        return text
    if _is_short_chapter(text) and (_split_unit(text) or text in BOOK_PARTS or _is_appendix(text)):
        unit = _split_unit(text)
        if unit:
            title = f"{unit[0]} {unit[1]}".rstrip()
        else:
            title = text
        return f"# {title}"
    if level == 1:
        level = 2
    return f"{'#' * level} {text}"


def _demote_repeated(lines: list[str]) -> list[str]:
    texts = [match.group(2).strip() for line in lines if (match := HASH.match(line.strip()))]
    counts = Counter(texts)
    out: list[str] = []
    for line in lines:
        match = HASH.match(line.strip())
        if match and counts[match.group(2).strip()] >= 3:
            out.append(f"**{match.group(2).strip()}**")
        else:
            out.append(line)
    return out


def _promote_lists(lines: list[str]) -> list[str]:
    """Make plain-text bullets into Markdown lists.

    MinerU writes each bullet as its own paragraph, usually starting with ·.
    A bullet it read as a hyphen is escaped as ``\\- ``, so Markdown would not
    treat it as a list either. A run of those lines becomes one list. A lone
    escaped hyphen stays prose.
    """
    parsed: list[tuple[str, str, str]] = []
    for line in lines:
        stripped = line.strip()
        dot = DOT_BULLET.match(stripped)
        dash = DASH_BULLET.match(stripped)
        if dot and dot.group(1).strip():
            parsed.append(("dot", dot.group(1).strip(), line))
        elif dash and dash.group(1).strip():
            parsed.append(("dash", dash.group(1).strip(), line))
        elif not stripped:
            parsed.append(("blank", "", line))
        else:
            parsed.append(("other", "", line))

    promote = [False] * len(parsed)
    index = 0
    while index < len(parsed):
        if parsed[index][0] not in {"dot", "dash", "blank"}:
            index += 1
            continue
        end = index
        while end < len(parsed) and parsed[end][0] in {"dot", "dash", "blank"}:
            end += 1
        start, stop = index, end
        while start < stop and parsed[start][0] == "blank":
            start += 1
        while stop > start and parsed[stop - 1][0] == "blank":
            stop -= 1
        kinds = [parsed[pos][0] for pos in range(start, stop) if parsed[pos][0] != "blank"]
        take_dash = "dot" in kinds or kinds.count("dash") >= 2
        if "dot" in kinds or take_dash:
            for pos in range(start, stop):
                kind = parsed[pos][0]
                if kind == "dot" or (kind == "dash" and take_dash):
                    promote[pos] = True
        index = end

    out: list[str] = []
    for pos, (kind, body, raw) in enumerate(parsed):
        if promote[pos]:
            out.append(f"- {body}")
            continue
        if kind == "blank" and out and out[-1].startswith("- "):
            nxt = pos + 1
            while nxt < len(parsed) and parsed[nxt][0] == "blank":
                nxt += 1
            if nxt < len(parsed) and promote[nxt]:
                continue
        out.append(raw)
    return out


def _next_chapter_title(lines: list[str], start: int) -> tuple[str | None, int]:
    for j in range(start, min(start + 4, len(lines))):
        stripped = lines[j].strip()
        if not stripped or stripped in {"•", "·", "-"} or BLANK_PAGE.match(stripped):
            continue
        if _parse_footnote(stripped) or _is_page_num(stripped):
            continue
        body = _heading_body(_apply_math(stripped))
        if body and _is_short_title(body) and _split_unit(body) is None:
            return body, j + 1
        return None, start
    return None, start


def _is_short_title(text: str) -> bool:
    if not text or len(text) > 24 or text.endswith(("。", "！", "？", ".")):
        return False
    return not (text.endswith(("!", "?")) and len(text) > 16)


def _is_short_chapter(text: str) -> bool:
    if not text or len(text) > 36 or re.search(r"[。！？.]", text):
        return False
    return not (re.search(r"[!?]", text) and len(text) > 28)


def _split_unit(text: str) -> tuple[str, str] | None:
    match = UNIT_RE.match(text.strip())
    if not match:
        return None
    return match.group(1), match.group(2).strip()


def _is_appendix(text: str) -> bool:
    return text.startswith("附") and len(text) <= 30 and (len(text) == 1 or text[1] in "：: ")


def _starts_with_header(text: str, header: str) -> bool:
    return text.replace(" ", "").startswith(header.replace(" ", ""))


def _is_header_line(stripped: str, header: str) -> bool:
    if not header:
        return False
    if stripped in {header, f"# {header}", f"## {header}"}:
        return True
    return bool(re.fullmatch(rf"{re.escape(header)}\s*\d{{0,4}}", stripped))


def _is_page_num(stripped: str) -> bool:
    return bool(PAGE_NUM.match(stripped) or FW_PAGE.match(stripped))


def _is_decorative(text: str) -> bool:
    chars = [char for char in text if not char.isspace()]
    if len(chars) < 12:
        return False
    most = max(chars.count(char) for char in set(chars))
    if most / len(chars) < 0.7:
        return False
    return most / len(chars) >= 0.85 or not CJK.search(text)


def _is_metadata_heading(text: str) -> bool:
    lowered = text.lower()
    if any(hint in lowered for hint in META_HINTS):
        return True
    cjk = len(CJK.findall(text))
    if len(text) > 60 and cjk < 4:
        return True
    if cjk == 0 and ("..." in text or len(text) > 24):
        return True
    if cjk == 0 and re.fullmatch(r"[A-Za-z][A-Za-z.'’\- ]{1,60}", text):
        words = text.split()
        return 2 <= len(words) <= 6
    return False


def _heading_body(line: str) -> str | None:
    match = HASH.match(line.strip())
    if match:
        return match.group(2).strip()
    return line.strip()


def _apply_math(line: str) -> str:
    match = HASH.match(line.strip())
    if not match:
        return _simplify_math(line.strip())
    return f"{match.group(1)} {_simplify_math(match.group(2)).strip()}".rstrip()


def _simplify_math(line: str) -> str:
    def repl(match: re.Match[str]) -> str:
        inner = match.group(1).strip()
        if re.fullmatch(r"\^\{(\d+)\}", inner):
            return match.group(0)
        if re.search(r"\\(?:frac|therefore)|\\therefore", inner):
            return ""
        inner = inner.replace(r"\times", "×").replace(r"\cdot", "·")
        inner = re.sub(r"\\mathrm\{([^{}]*)\}", r"\1", inner)
        inner = re.sub(r"\\[a-zA-Z]+", "", inner)
        return inner.replace("{", "").replace("}", "")

    return re.sub(r"\$([^$]+)\$", repl, line)


def _can_join(prev: str, nxt: str) -> bool:
    prev = prev.strip()
    nxt = nxt.strip()
    if not _is_prose(prev) or not _is_prose(nxt):
        return False
    if prev.endswith(("。", "！", "？", ".", "!", "?", "：", ":", "；", ";", "）", ")")):
        return False
    return nxt[:1] in "（("


def _is_prose(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    return not stripped.startswith(("#", "!", "|", ">", "<", "- ", "* ", "•", "[", "**"))


def _fix_colon(line: str) -> str:
    prefix = ""
    match = re.match(r"^(\[\^[^\]]+\]:)(.*)$", line)
    if match:
        prefix, line = match.group(1), match.group(2)
    if "http://" in line or "https://" in line or "$" in line or "<" in line:
        return prefix + line
    if not CJK.search(line):
        return prefix + line
    return prefix + line.replace(":", "：")


def main() -> None:
    if len(sys.argv) not in (3, 4):
        print("usage: clean_md.py RAW.md OUT.md [页眉]", file=sys.stderr)
        sys.exit(2)
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    header = sys.argv[3] if len(sys.argv) == 4 else None
    dst.write_text(clean(src.read_text(encoding="utf-8"), header), encoding="utf-8")
    print(f"cleaned {dst} ({dst.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
