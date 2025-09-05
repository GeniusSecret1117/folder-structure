#!/usr/bin/env python3
# dirmap.py
"""
Usage:
  python dirmap.py [ROOT] [--max-depth N] [--include-hidden] [--follow-symlinks]
                   [--max-entries-per-dir N] [--label "YOUR LABEL"]
                   [--json-compact] [--no-counts] [--no-omitted]

Examples:
  python dirmap.py .
  python dirmap.py "C:\\Projects\\app" --max-depth 4 > filemap.txt
"""

from __future__ import annotations
import argparse, json, os, sys
from dataclasses import dataclass, field
from typing import List, Optional, Literal

EntryType = Literal["file", "dir"]

DEFAULT_IGNORE_NAMES = {".DS_Store", "Thumbs.db"}
DEFAULT_IGNORE_PATHS = {
    ".git", "node_modules", ".next", "dist", "build", "coverage",
    ".cache", ".venv", "__pycache__", ".idea", ".vscode"
}
DEFAULT_IGNORE_EXTS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg",
    ".mp4", ".mov", ".mkv", ".mp3", ".wav", ".ogg",
    ".zip", ".gz", ".bz2", ".7z", ".rar",
    ".exe", ".dll", ".bin", ".iso", ".dmg", ".pdf"
}

def to_posix(p: str) -> str:
    return p.replace("\\", "/")

def is_hidden_dot(name: str) -> bool:
    return name.startswith(".")

@dataclass
class Entry:
    type: EntryType
    name: str
    relPath: str
    children: Optional[List["Entry"]] = field(default_factory=list)
    omitted: Optional[int] = None

def should_ignore(rel_path: str, name: str, is_dir: bool, *,
                  include_hidden: bool,
                  ignore_exts: set[str], ignore_names: set[str], ignore_paths: set[str]) -> bool:
    if not include_hidden and is_hidden_dot(name):
        return True
    if name in ignore_names:
        return True
    parts = [seg for seg in to_posix(rel_path).split("/") if seg]
    if any(seg in ignore_paths for seg in parts):
        return True
    if not is_dir:
        _, ext = os.path.splitext(name)
        if ext.lower() in ignore_exts:
            return True
    return False

def read_dir_tree(root: str, *,
                  max_depth: int = 3,
                  include_hidden: bool = False,
                  follow_symlinks: bool = False,
                  max_entries_per_dir: int = 500,
                  ignore_names: set[str] = DEFAULT_IGNORE_NAMES,
                  ignore_exts: set[str] = DEFAULT_IGNORE_EXTS,
                  ignore_paths: set[str] = DEFAULT_IGNORE_PATHS) -> Entry:
    root_abs = os.path.abspath(root)

    def walk(abs_dir: str, rel_dir: str, depth: int) -> Entry:
        try:
            with os.scandir(abs_dir) as it:
                entries = list(it)
        except PermissionError:
            return Entry(type="dir", name=os.path.basename(abs_dir) or "/", relPath=rel_dir, children=[])

        # Sort: dirs first, then files; case-insensitive, natural-ish
        entries.sort(key=lambda de: (0 if de.is_dir(follow_symlinks=False) else 1, de.name.lower()))

        children: List[Entry] = []
        omitted = 0

        for de in entries:
            name = de.name
            child_abs = os.path.join(abs_dir, name)
            child_rel = to_posix(os.path.join(rel_dir, name)) if rel_dir else name

            # Skip symlinks unless following
            if de.is_symlink():
                if not follow_symlinks:
                    continue
                try:
                    stat_is_dir = os.stat(child_abs).st_mode & 0o170000 == 0o040000
                except OSError:
                    continue
                is_dir = stat_is_dir
            else:
                is_dir = de.is_dir(follow_symlinks=False)

            if should_ignore(child_rel, name, is_dir,
                             include_hidden=include_hidden,
                             ignore_exts=ignore_exts, ignore_names=ignore_names, ignore_paths=ignore_paths):
                continue

            if len(children) >= max_entries_per_dir:
                omitted += 1
                continue

            if is_dir:
                node = Entry(type="dir", name=name, relPath=child_rel, children=[])
                if depth < max_depth:
                    sub = walk(child_abs, child_rel, depth + 1)
                    node.children = sub.children
                    if sub.omitted:
                        node.omitted = (node.omitted or 0) + sub.omitted
                children.append(node)
            else:
                children.append(Entry(type="file", name=name, relPath=child_rel, children=None))

        here = Entry(type="dir", name=os.path.basename(abs_dir) or "/", relPath=rel_dir, children=children)
        if omitted:
            here.omitted = omitted
        return here

    return walk(root_abs, "", 0)

def flatten_files(node: Entry) -> List[dict]:
    out: List[dict] = []
    def visit(e: Entry):
        out.append({"path": e.relPath or e.name, "type": e.type})
        if e.type == "dir" and e.children:
            for c in e.children:
                visit(c)
    visit(node)
    return out

def draw_tree(node: Entry) -> str:
    lines: List[str] = []
    root_label = "/" if node.relPath == "" else node.relPath
    lines.append(root_label)

    def draw(children: List[Entry], prefix: str):
        last_idx = len(children) - 1
        for i, child in enumerate(children):
            is_last = i == last_idx
            branch = "└── " if is_last else "├── "
            next_prefix = prefix + ("    " if is_last else "│   ")
            label = f"{child.name}/" if child.type == "dir" else child.name
            lines.append(prefix + branch + label)
            if child.type == "dir" and child.children:
                draw(child.children, next_prefix)
            if child.type == "dir" and child.omitted:
                lines.append(next_prefix + f"… (+{child.omitted} omitted)")
    if node.children:
        draw(node.children, "")
    if node.omitted:
        lines.append(f"… (+{node.omitted} omitted at root)")
    return "\n".join(lines)

def render_for_gpt(tree: Entry, *,
                   show_counts: bool = True,
                   show_omitted: bool = True,
                   json_pretty: bool = True,
                   header_label: str = "PROJECT FILE MAP") -> str:
    files = flatten_files(tree)
    total_files = sum(1 for f in files if f["type"] == "file")
    total_dirs = sum(1 for f in files if f["type"] == "dir") - 1  # minus root
    tree_txt = draw_tree(tree)
    json_txt = json.dumps(files, indent=2 if json_pretty else None)

    header_bits = [f"BEGIN {header_label}"]
    if show_counts:
        header_bits.append(f"dirs={total_dirs} files={total_files}")
    if show_omitted:
        header_bits.append("note=Directories may include '(+N omitted)'.")
    header = " | ".join(header_bits)

    return "\n".join([
        header,
        "```text",
        tree_txt,
        "```",
        "```json",
        json_txt,
        "```",
        f"END {header_label}"
    ])

def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("root", nargs="?", default=".", help="Root folder (default: .)")
    ap.add_argument("--max-depth", type=int, default=3)
    ap.add_argument("--include-hidden", action="store_true")
    ap.add_argument("--follow-symlinks", action="store_true")
    ap.add_argument("--max-entries-per-dir", type=int, default=500)
    ap.add_argument("--label", default="PROJECT FILE MAP")
    ap.add_argument("--json-compact", action="store_true")
    ap.add_argument("--no-counts", action="store_true")
    ap.add_argument("--no-omitted", action="store_true")
    ap.add_argument("--ignore-names", nargs="*", default=[])
    ap.add_argument("--ignore-exts", nargs="*", default=[])
    ap.add_argument("--ignore-paths", nargs="*", default=[])
    args = ap.parse_args()

    ignore_names = DEFAULT_IGNORE_NAMES | set(args.ignore_names)
    ignore_exts  = DEFAULT_IGNORE_EXTS  | {e.lower() for e in args.ignore_exts}
    ignore_paths = DEFAULT_IGNORE_PATHS | set(args.ignore_paths)

    tree = read_dir_tree(
        args.root,
        max_depth=args.max_depth,
        include_hidden=args.include_hidden,
        follow_symlinks=args.follow_symlinks,
        max_entries_per_dir=args.max_entries_per_dir,
        ignore_names=ignore_names,
        ignore_exts=ignore_exts,
        ignore_paths=ignore_paths,
    )

    bundle = render_for_gpt(
        tree,
        show_counts=not args.no_counts,
        show_omitted=not args.no_omitted,
        json_pretty=not args.json_compact,
        header_label=args.label,
    )
    # Ensure UTF-8 output on Windows terminals
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass
    print(bundle)

if __name__ == "__main__":
    main()
