#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Confirmed Memory: project facts that are saved only after the user confirms them.

Standard library only. No network access. Python 3.9 or later.
"""
import argparse
import json
import os
import re
import sqlite3
import sys
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

MAX_KEY, MAX_VALUE = 80, 500
SCHEMA = (
    """CREATE TABLE facts (key TEXT PRIMARY KEY, label TEXT NOT NULL, value TEXT,
       revision INTEGER NOT NULL, updated TEXT NOT NULL)""",
    """CREATE TABLE changes (revision INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL,
       action TEXT NOT NULL, updated TEXT NOT NULL)""",
)
STOP_WORDS = set("a an and are as at be can do does for from how i in is it me my of on or our "
                 "please the this to we what which with you your".split())
SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY|\b(?:gsk_|sk-|xai-|ghp_|gho_|github_pat_|glpat-|xox[abprs]-|pypi-)[\w-]{16,}"
    r"|\bAKIA[0-9A-Z]{16}\b|://[^/\s:@]+:[^/\s@]+@")
SECRET_KEY = re.compile(r"\b(?:password|passwd|passphrase|api[ _.-]?key|secret|access[ _.-]?token|private[ _.-]?key)s?$",
                        re.IGNORECASE)


class MemoryProblem(Exception):
    """The request was refused. Nothing was changed."""


def clean(text, maximum, name):
    text = " ".join(unicodedata.normalize("NFKC", text).split())
    if not 0 < len(text) <= maximum:
        raise MemoryProblem(f"The {name} must have 1 to {maximum} characters.")
    return text


def words(text):
    found = set(re.findall(r"[^\W_]+", text.casefold())) - STOP_WORDS
    return {w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in found}


def alike(first, second):
    """True if two keys probably name the same topic. Only used to ask, never to merge."""
    a, b = words(first), words(second)
    if not a or not b:
        return False
    if a <= b or b <= a:
        return True
    return len(a) == len(b) == 1 and os.path.commonprefix([min(a), min(b)]) in (min(a), min(b)) \
        and min(len(min(a)), len(min(b))) >= 5


def project_root():
    here = Path.cwd().resolve()
    for folder in (here, *here.parents):
        if (folder / ".confirmed-memory").is_dir() or (folder / ".git").exists():
            return folder
    return here


class Memory:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.path = self.folder / "memory.sqlite3"

    @contextmanager
    def open(self, write=False):
        """One transaction. Reading never creates a store, so a lookup leaves no files behind."""
        if not write and not self.path.exists():
            yield None
            return
        if write:
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            ignore = self.folder / ".gitignore"
            if not ignore.exists():
                ignore.write_text("*\n", encoding="utf-8")
            os.close(os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600))
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0 and write:
                for statement in SCHEMA:
                    db.execute(statement)
                db.execute("PRAGMA user_version=1")
            elif version == 0:
                db.rollback()
                yield None
                return
            elif version != 1:
                raise MemoryProblem(f"This store uses unsupported format {version}.")
            yield db
            db.commit()
        except BaseException:
            if db.in_transaction:
                db.rollback()
            raise
        finally:
            db.close()

    def get(self, key):
        with self.open() as db:
            row = db and db.execute("SELECT * FROM facts WHERE key=?",
                                    (clean(key, MAX_KEY, "key").casefold(),)).fetchone()
            return dict(row) if row else None

    def facts(self):
        with self.open() as db:
            return [dict(r) for r in db.execute(
                "SELECT label,value,revision,updated FROM facts WHERE value IS NOT NULL ORDER BY key")] if db else []

    def history(self, key):
        with self.open() as db:
            return [dict(r) for r in db.execute(
                "SELECT revision,action,updated FROM changes WHERE key=? ORDER BY revision",
                (clean(key, MAX_KEY, "key").casefold(),))] if db else []

    def change(self, action, label, value=None, new=False):
        label = clean(label, MAX_KEY, "key")
        key = label.casefold()
        if value is not None:
            value = clean(value, MAX_VALUE, "value")
            if SECRET.search(value) or SECRET.search(label) or SECRET_KEY.search(label):
                raise MemoryProblem("This looks like a password, key or token. Secrets do not belong in memory.")
        if action != "remember" and not self.path.exists():
            raise MemoryProblem(f"No confirmed memory for {label}.")
        with self.open(write=True) as db:
            row = db.execute("SELECT * FROM facts WHERE key=?", (key,)).fetchone()
            active = bool(row and row["value"] is not None)
            if action != "remember" and not active:
                raise MemoryProblem(f"No confirmed memory for {label}.")
            if active and value == row["value"]:
                return dict(row)
            if action == "remember":
                if active:
                    raise MemoryProblem(f"{row['label']} already has the value: {row['value']}. "
                                        "Ask the user, then use correct to replace it.")
                if not row and not new:
                    near = [r["label"] for r in db.execute("SELECT label FROM facts WHERE value IS NOT NULL ORDER BY key")
                            if alike(label, r["label"])]
                    if near:
                        raise MemoryProblem(f"Similar key already saved: {', '.join(near)}. Ask the user whether to "
                                            "correct that one or save a separate fact with --new.")
            stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
            revision = db.execute("INSERT INTO changes(key,action,updated) VALUES(?,?,?)",
                                  (key, action, stamp)).lastrowid
            db.execute("""INSERT INTO facts(key,label,value,revision,updated) VALUES(?,?,?,?,?)
                       ON CONFLICT(key) DO UPDATE SET label=excluded.label,value=excluded.value,
                       revision=excluded.revision,updated=excluded.updated""", (key, label, value, revision, stamp))
            return {"label": label, "value": value, "revision": revision, "updated": stamp}

    def clear(self):
        if not self.path.exists():
            return
        with self.open(write=True) as db:
            db.execute("DELETE FROM facts")
            db.execute("DELETE FROM changes")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="memory.py", description="Project facts the user has confirmed.")
    parser.add_argument("--user", action="store_true", help="change or show only facts for all of this user's projects")
    parser.add_argument("--json", action="store_true", help="print JSON")
    commands = parser.add_subparsers(dest="command", required=True)
    remember = commands.add_parser("remember", help="save a new fact the user confirmed")
    remember.add_argument("--new", action="store_true", help="the user confirmed this is separate from a similar key")
    correct = commands.add_parser("correct", help="replace the value of a saved fact")
    for command in (remember, correct):
        command.add_argument("key")
        command.add_argument("value")
    for name, text in (("recall", "show one fact"), ("forget", "erase one fact"),
                       ("history", "list changes without old values")):
        commands.add_parser(name, help=text).add_argument("key")
    commands.add_parser("list", help="show all facts")
    commands.add_parser("path", help="show where the store is")
    commands.add_parser("clear", help="erase everything").add_argument("--yes", action="store_true", required=True)
    args = parser.parse_args(argv)

    # Different folder names, so a project below the home folder never picks up the user-wide store.
    shared = Memory(Path.home() / ".confirmed-memory-user")
    memory = shared if args.user else Memory(project_root() / ".confirmed-memory")
    try:
        if args.command in ("remember", "correct", "forget"):
            result = memory.change(args.command, args.key, getattr(args, "value", None), getattr(args, "new", False))
            text = f"Forgot {result['label']}." if args.command == "forget" else \
                f"Saved {result['label']} = {result['value']} (revision {result['revision']})."
        elif args.command == "recall":
            # A project fact wins over a fact for all projects.
            result = None
            for store, scope in ((memory, "all projects" if args.user else "project"), (shared, "all projects")):
                row = store.get(args.key)
                if row and row["value"] is not None:
                    result = {"label": row["label"], "value": row["value"], "scope": scope}
                    break
            text = f"{result['label']} = {result['value']} ({result['scope']})" if result else \
                f"No confirmed memory for {args.key}."
        elif args.command == "list":
            result = [] if args.user else [dict(r, scope="project") for r in memory.facts()]
            result += [dict(r, scope="all projects") for r in shared.facts()]
            text = "\n".join(f"{r['label']} = {r['value']} ({r['scope']})" for r in result) or \
                "No confirmed memories yet."
        elif args.command == "history":
            result = memory.history(args.key)
            text = "\n".join(f"{r['revision']}  {r['action']}  {r['updated']}" for r in result) or "No history."
        elif args.command == "path":
            result = text = str(memory.path)
        else:
            memory.clear()
            result, text = True, "Erased all confirmed memories in this store."
    except MemoryProblem as problem:
        print(json.dumps({"error": str(problem)}) if args.json else f"Not saved. {problem}"
              if args.command in ("remember", "correct") else str(problem), file=sys.stderr)
        return 2
    except (sqlite3.Error, OSError) as error:
        print(f"The memory store is unavailable ({type(error).__name__}). Nothing was changed.", file=sys.stderr)
        return 3
    print(json.dumps(result, ensure_ascii=False) if args.json else text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
