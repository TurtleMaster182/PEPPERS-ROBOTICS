#!/usr/bin/env python3
"""Run a local editor for the Peppers Projects & Awards section."""

import argparse
import hashlib
import json
import secrets
import tempfile
import webbrowser
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread
from urllib.parse import parse_qsl, urlsplit


SHOWCASE = Path(__file__).resolve().parents[1] / "public/data/showcase.json"
GROUPS = {"awards": "Award", "projects": "Project"}
FIELDS = ("title", "type", "season", "description")
NOTICES = {"saved": "Saved.", "deleted": "Deleted."}
MAX_FORM_BYTES = 128 * 1024
SAVE_LOCK = Lock()


def read_showcase():
    raw = SHOWCASE.read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def write_showcase(data):
    # Write a complete copy first so a site refresh cannot read a partial save.
    with tempfile.TemporaryDirectory(dir=SHOWCASE.parent, prefix=".showcase-") as directory:
        path = Path(directory) / SHOWCASE.name
        with path.open("w", encoding="utf-8", newline="\n") as temporary:
            json.dump(data, temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")
        path.chmod(SHOWCASE.stat().st_mode & 0o777)
        path.replace(SHOWCASE)


def selection(params, data):
    group = params.get("group", "awards")
    if group not in GROUPS:
        raise ValueError("Choose Projects or Awards.")
    item = params.get("item", "new")
    if item == "new":
        return group, None
    if not item.isascii() or not item.isdecimal() or int(item) >= len(data[group]):
        raise ValueError("This entry could not be found. Reopen the editor.")
    return group, int(item)


def editor_url(group, index=None):
    return f"/?group={group}&item={index if index is not None else 'new'}"


def current_page(active):
    return ' aria-current="page"' if active else ""


def editor_page(data, group, index, revision, token, notice, confirm_delete):
    label = GROUPS[group]
    entry = data[group][index] if index is not None else {}
    title, kind, year, description = (escape(entry.get(field, "")) for field in FIELDS)
    tabs = "".join(
        f'<a href="{escape(editor_url(key))}"{current_page(key == group)}>{name}s</a>'
        for key, name in GROUPS.items()
    )
    rows = "".join(
        f'<li><a href="{escape(editor_url(group, i))}"{current_page(i == index)}>'
        f'{escape(row["title"])}<small>{escape(row["type"])}</small></a></li>'
        for i, row in enumerate(data[group])
    )
    status = f'<p role="status">{notice} Refresh the website preview to see the change.</p>' if notice else ""
    entry_url = editor_url(group, index)
    form_fields = f"""
      <input type="hidden" name="group" value="{group}">
      <input type="hidden" name="item" value="{index if index is not None else 'new'}">
      <input type="hidden" name="revision" value="{revision}">
      <input type="hidden" name="token" value="{token}">
"""
    if confirm_delete:
        heading = f"Delete {label.lower()}?"
        form = f"""
    <p>Remove <strong>{title}</strong> ({kind}) from the website?</p>
    <form method="post" action="/">
      {form_fields}
      <button type="submit" name="action" value="delete">Delete {label.lower()}</button>
      <a class="form-link" href="{escape(entry_url)}">Cancel</a>
    </form>
"""
    else:
        heading = f'{"Edit" if index is not None else "New"} {label.lower()}'
        delete_link = ""
        if index is not None:
            delete_url = escape(f"{entry_url}&confirm=delete&revision={revision}")
            delete_link = f'<a class="form-link" href="{delete_url}">Delete {label.lower()}…</a>'
        form = f"""
    <form method="post" action="/">
      {form_fields}
      <label for="title">Prize title</label>
      <input id="title" name="title" type="text" value="{title}" required>
      <label for="type">Prize type</label>
      <input id="type" name="type" type="text" value="{kind}" required>
      <label for="season">Year</label>
      <input id="season" name="season" type="text" value="{year}" placeholder="e.g. 2026 or 2025–26">
      <label for="description">Description</label>
      <textarea id="description" name="description" rows="6">{description}</textarea>
      <button type="submit">Save {label.lower()}</button>
      {delete_link}
    </form>
"""
    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Projects &amp; Awards Editor</title>
<style>
  :root {{ color-scheme: light dark; font: 16px/1.5 system-ui, sans-serif; }}
  body {{ max-width: 850px; margin: 2rem auto; padding: 0 1rem; }}
  h1, h2 {{ line-height: 1.2; }}
  h1 {{ margin-bottom: 1rem; }}
  h2 {{ font-size: 1.15rem; margin: 0 0 1rem; }}
  nav {{ display: flex; gap: .4rem; margin-bottom: 1rem; }}
  main {{ display: grid; grid-template-columns: minmax(12rem, 1fr) minmax(0, 2fr); gap: 1rem; }}
  section, aside {{ border: 1px solid GrayText; border-radius: .6rem; padding: 1rem; min-width: 0; }}
  aside {{ grid-column: 1; grid-row: 1; }}
  ul {{ list-style: none; padding: 0; margin: .5rem 0 0; }}
  a {{ color: inherit; }}
  nav a, li a {{ display: block; padding: .35rem .55rem; border-radius: .3rem; overflow-wrap: anywhere; }}
  a[aria-current="page"] {{ background: Highlight; color: HighlightText; }}
  small {{ display: block; }}
  label {{ display: block; margin: .75rem 0 .25rem; font-weight: 600; }}
  input, textarea, button {{ font: inherit; padding: .45rem .6rem; }}
  input, textarea {{ width: 100%; box-sizing: border-box; }}
  textarea {{ resize: vertical; }}
  button {{ margin-top: .8rem; cursor: pointer; }}
  .form-link {{ display: inline-block; margin-left: .6rem; }}
  @media (max-width: 620px) {{
    main {{ grid-template-columns: minmax(0, 1fr); }}
    aside {{ grid-row: auto; }}
  }}
</style>
<h1>Projects &amp; Awards Editor</h1>
<nav aria-label="Section">{tabs}</nav>
<main>
  <section aria-labelledby="form-title">
    <h2 id="form-title">{heading}</h2>
    {status}
    {form}
  </section>
  <aside aria-labelledby="entries-title">
    <h2 id="entries-title">{label}s</h2>
    <a href="{escape(editor_url(group))}">Add {label.lower()}</a>
    <ul>{rows}</ul>
  </aside>
</main>
</html>
"""


class EditorHandler(BaseHTTPRequestHandler):
    def send_page(self, status, content, content_type="text/html"):
        body = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def error(self, status, message):
        self.send_page(status, message, "text/plain")

    def local_request(self):
        if self.headers.get("Host") != self.server.authority:
            self.error(403, "Open the editor at the address printed in the terminal.")
            return False
        if urlsplit(self.path).path != "/":
            self.send_error(404)
            return False
        return True

    def do_GET(self):
        if not self.local_request():
            return
        try:
            params = dict(parse_qsl(urlsplit(self.path).query, max_num_fields=16))
            data, revision = read_showcase()
            group, index = selection(params, data)
        except (OSError, json.JSONDecodeError, UnicodeError):
            self.error(500, "Could not read public/data/showcase.json.")
            return
        except ValueError as error:
            self.error(400, str(error))
            return
        confirm_delete = params.get("confirm") == "delete"
        if confirm_delete and (index is None or params.get("revision") != revision):
            self.error(409, "The entries changed while this form was open. Reopen the entry and try again.")
            return
        notice = NOTICES.get(params.get("notice"), "")
        page = editor_page(data, group, index, revision, self.server.token, notice, confirm_delete)
        self.send_page(200, page)

    def do_POST(self):
        if not self.local_request():
            return
        if self.headers.get("Origin", self.server.url) != self.server.url:
            self.error(403, "Open the editor directly to save an entry.")
            return
        if self.headers.get_content_type() != "application/x-www-form-urlencoded":
            self.error(415, "Submit the editor form to save an entry.")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_FORM_BYTES:
                self.error(413, "This form is empty or too large.")
                return
            body = self.rfile.read(length).decode("utf-8")
            params = dict(parse_qsl(body, keep_blank_values=True, max_num_fields=16, errors="strict"))
            token = params.get("token", "")
            if not token.isascii() or not secrets.compare_digest(token, self.server.token):
                self.error(403, "Reopen the editor to start a fresh session.")
                return
            action = params.get("action", "save")
            if action not in ("save", "delete"):
                raise ValueError("Choose Save or Delete.")
            fields = {name: params.get(name, "").strip() for name in FIELDS}
            if action == "save" and (not fields["title"] or not fields["type"]):
                raise ValueError("Enter both a prize title and a prize type.")

            with SAVE_LOCK:
                data, revision = read_showcase()
                if revision != params.get("revision"):
                    self.error(409, "The entries changed while this form was open. Refresh the editor and try again.")
                    return
                group, index = selection(params, data)
                entries = data[group]
                if action == "delete":
                    if index is None:
                        raise ValueError("Select an existing entry to delete.")
                    del entries[index]
                    index = None
                elif index is None:
                    index = 0 if group == "awards" else len(entries)
                    entries.insert(index, fields)
                else:
                    entry = entries[index]
                    if entry["title"] != fields["title"] or entry["type"] != fields["type"]:
                        entry.pop("chatTitle", None)
                    entry.update(fields)
                write_showcase(data)
        except (OSError, json.JSONDecodeError):
            self.error(500, "Could not save public/data/showcase.json.")
            return
        except ValueError as error:
            self.error(400, str(error))
            return
        self.send_response(303)
        notice = "deleted" if action == "delete" else "saved"
        self.send_header("Location", editor_url(group, index) + f"&notice={notice}")
        self.send_header("Content-Length", "0")
        self.end_headers()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=4174, help="local port (default: 4174)")
    parser.add_argument("--no-browser", action="store_true", help="print the address without opening a tab")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("port must be between 0 and 65535")
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), EditorHandler)
    except OSError as error:
        parser.exit(1, f"Could not start the editor on port {args.port}: {error}\n")
    with server:
        server.authority = f"127.0.0.1:{server.server_port}"
        server.url = f"http://{server.authority}"
        server.token = secrets.token_urlsafe()
        print(f"Projects & Awards editor: {server.url}", flush=True)
        print("Press Ctrl+C to stop.", flush=True)
        if not args.no_browser:
            Thread(target=webbrowser.open, args=(server.url,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
