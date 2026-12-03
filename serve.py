#!/usr/bin/env python3
"""Preview ./docs locally the way GitHub Pages serves it.

    python serve.py            # then open http://127.0.0.1:8000/

Like GitHub Pages: '/Some+Note' is served from 'Some+Note.html' ('+' stays a literal plus),
'/dir/' from 'dir/index.html', and anything else gets 404.html with status 404.
(Unlike GitHub Pages, a case-insensitive disk such as macOS's will also match wrongly-cased URLs.)
"""
import http.server
import mimetypes
import os
import sys
import urllib.parse

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs")
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8000


class Handler(http.server.BaseHTTPRequestHandler):
    def send_file(self, path, code=200):
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(code)
        self.send_header("Content-Type", mimetypes.guess_type(path)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def do_GET(self):
        raw = self.path.split("?", 1)[0].split("#", 1)[0]
        rel = urllib.parse.unquote(raw).lstrip("/")
        full = os.path.join(ROOT, rel)
        if os.path.realpath(full).startswith(os.path.realpath(ROOT)):
            if raw.endswith("/"):
                candidates = [os.path.join(full, "index.html")]
            else:
                candidates = [full, full + ".html", os.path.join(full, "index.html")]
            for cand in candidates:
                if os.path.isfile(cand):
                    return self.send_file(cand)
        return self.send_file(os.path.join(ROOT, "404.html"), 404)

    do_HEAD = do_GET


if __name__ == "__main__":
    print(f"Serving {ROOT} at http://127.0.0.1:{PORT}/ (Ctrl+C to stop)")
    http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
