#!/usr/bin/env python3
"""Window for dropping a scanned PDF and getting an EPUB beside it."""

from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from pipeline import convert

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    BaseTk = TkinterDnD.Tk
    HAS_DND = True
except Exception:
    BaseTk = tk.Tk
    HAS_DND = False


class App:
    def __init__(self, initial: list[Path]) -> None:
        self.root = BaseTk()
        self.root.title("PDF 转 EPUB")
        self.root.geometry("560x640")
        self.root.minsize(480, 520)
        self.root.configure(bg="#f3efe6")
        self.jobs: queue.Queue[Path] = queue.Queue()
        self.messages: queue.Queue[tuple[str, str]] = queue.Queue()
        self.running = False
        self._build()
        for pdf in initial:
            self.enqueue(pdf)
        self.root.after(120, self._poll)

    def _build(self) -> None:
        outer = tk.Frame(self.root, bg="#f3efe6", padx=22, pady=18)
        outer.pack(fill="both", expand=True)

        tk.Label(
            outer,
            text="PDF 转 EPUB",
            bg="#f3efe6",
            fg="#1c1915",
            font=("PingFang SC", 22, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            outer,
            text="把扫描版 PDF 拖进下面的区域，或拖到程序图标上。\nEPUB 会生成在原 PDF 旁边。几百页大约要半小时。",
            bg="#f3efe6",
            fg="#4a453c",
            font=("PingFang SC", 13),
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(6, 14))

        self.drop = tk.Label(
            outer,
            text="把 PDF 拖到这里",
            bg="#fffdf8",
            fg="#1c1915",
            font=("PingFang SC", 16),
            relief="solid",
            bd=1,
            highlightthickness=0,
            padx=16,
            pady=36,
        )
        self.drop.pack(fill="x")
        if HAS_DND:
            self.drop.drop_target_register(DND_FILES)
            self.drop.dnd_bind("<<Drop>>", self._on_drop)
        else:
            self.drop.configure(text="点下面的按钮选择 PDF")

        self.status = tk.Label(
            outer,
            text="空闲",
            bg="#f3efe6",
            fg="#6b4b2a",
            font=("PingFang SC", 13),
            anchor="w",
        )
        self.status.pack(fill="x", pady=(12, 8))

        buttons = tk.Frame(outer, bg="#f3efe6")
        buttons.pack(fill="x")
        ttk.Button(buttons, text="选择 PDF", command=self._choose).pack(side="left")

        self.log = tk.Text(
            outer,
            height=16,
            bg="#1c1915",
            fg="#f3efe6",
            insertbackground="#f3efe6",
            font=("Menlo", 11),
            relief="flat",
            padx=10,
            pady=10,
            wrap="word",
        )
        self.log.pack(fill="both", expand=True, pady=(12, 0))
        self.log.configure(state="disabled")

    def _choose(self) -> None:
        selected = filedialog.askopenfilenames(
            title="选择扫描版 PDF",
            filetypes=[("PDF", "*.pdf")],
        )
        for name in selected:
            self.enqueue(Path(name))

    def _on_drop(self, event) -> None:
        for name in self.root.tk.splitlist(event.data):
            self.enqueue(Path(name))

    def enqueue(self, pdf: Path) -> None:
        if pdf.suffix.lower() != ".pdf" or not pdf.is_file():
            self._write(f"跳过，不是 PDF：{pdf}")
            return
        self.jobs.put(pdf)
        self._write(f"已加入：{pdf.name}")
        self._kick()

    def _kick(self) -> None:
        if self.running or self.jobs.empty():
            return
        pdf = self.jobs.get()
        self.running = True
        self.status.configure(text=f"正在转：{pdf.name}")
        threading.Thread(target=self._work, args=(pdf,), daemon=True).start()

    def _work(self, pdf: Path) -> None:
        try:
            epub = convert(
                pdf,
                pages="all",
                epub_path=pdf.with_suffix(".epub"),
                log=lambda line: self.messages.put(("log", line)),
            )
            self.messages.put(("done", str(epub)))
        except Exception as exc:
            self.messages.put(("fail", f"{pdf.name}\n{exc}"))

    def _poll(self) -> None:
        try:
            while True:
                kind, text = self.messages.get_nowait()
                if kind == "log":
                    self._write(text)
                    if text.startswith("进度："):
                        self.status.configure(text=text)
                elif kind == "done":
                    self.running = False
                    self.status.configure(text="完成")
                    self._write(f"EPUB 已放在 PDF 旁边：\n{text}")
                    self._reveal(Path(text))
                    self._kick()
                elif kind == "fail":
                    self.running = False
                    self.status.configure(text="失败")
                    self._write(f"失败：\n{text}")
                    self._kick()
        except queue.Empty:
            pass
        self.root.after(120, self._poll)

    def _write(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text.rstrip() + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _reveal(self, epub: Path) -> None:
        import subprocess

        subprocess.Popen(["open", "-R", str(epub)])

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    if "--check" in sys.argv:
        from pipeline import MINERU, _pandoc

        print(f"mineru={MINERU.is_file()} pandoc={Path(_pandoc()).is_file()} dnd={HAS_DND}")
        return
    initial = [Path(arg) for arg in sys.argv[1:] if not arg.startswith("-")]
    App(initial).run()


if __name__ == "__main__":
    main()
