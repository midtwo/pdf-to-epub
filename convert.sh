#!/usr/bin/env bash
# Scan PDF -> Markdown (MinerU) -> light cleanup -> EPUB (Pandoc)
# Usage: ./convert.sh "/path/to/book.pdf" [pages] [outdir]
# Pages: "8-15", "1-12,20", or "all". Default: 8-15.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

PDF="${1:-}"
PAGES="${2:-8-15}"
OUTDIR="${3:-out/sample}"

if [[ -z "$PDF" ]]; then
  echo "用法: ./convert.sh <扫描PDF> [页码] [输出目录]" >&2
  echo "也可以直接把 PDF 拖到「PDF转EPUB」这个程序上。" >&2
  exit 1
fi

export PATH="$HOME/.local/bin:$PATH"
exec "$ROOT/.venv/bin/python" "$ROOT/pipeline.py" "$PDF" "$PAGES" "$OUTDIR"
