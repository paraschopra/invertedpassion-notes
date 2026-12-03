#!/usr/bin/env python3
"""
Static replica of https://notes.invertedpassion.com (originally an Obsidian Publish site).

Reads the published Obsidian vault in ./vault and writes a static website to ./docs,
which GitHub Pages serves as-is. Page URLs are identical to the Obsidian Publish ones
(e.g. /Goodness/What+is+pain%3F), so existing links and search results keep working.

    pip install -r requirements.txt
    python build.py
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import posixpath
import re
import shutil
import urllib.parse
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from markdown_it import MarkdownIt
from markdown_it.rules_inline.state_inline import StateInline
from mdit_py_plugins.dollarmath import dollarmath_plugin
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.front_matter import front_matter_plugin

ROOT = Path(__file__).resolve().parent
VAULT = ROOT / "vault"
THEME = ROOT / "theme"
OUT = ROOT / "docs"

SITE_NAME = "Notes of InvertedPassion"
SITE_URL = "https://notes.invertedpassion.com"
CNAME = "notes.invertedpassion.com"
INDEX_NOTE = "_Start here_.md"
ARCHIVED_ON = "3 December 2026"
MAIN_SITE = "https://invertedpassion.com/"
GA_ID = "G-0QTRK0E5LW"
MATHJAX_URL = "https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-chtml.js"

IMAGE_EXT = {"png", "jpg", "jpeg", "gif", "webp", "svg", "bmp", "avif"}
IFRAME_SANDBOX = "allow-forms allow-modals allow-presentation allow-popups allow-same-origin allow-scripts"

esc = lambda s: html.escape(s, quote=True)

# --------------------------------------------------------------------------- icons (lucide, ISC licence)
_SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" class="svg-icon {cls}">{body}</svg>'
ICON = {
    "chevron": _SVG.format(cls="right-triangle", body='<path d="M3 8L12 17L21 8"></path>'),
    "moon": _SVG.format(cls="lucide-moon", body='<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"></path>'),
    "sun": _SVG.format(cls="lucide-sun", body='<circle cx="12" cy="12" r="4"></circle><path d="M12 2v2"></path><path d="M12 20v2"></path><path d="m4.93 4.93 1.41 1.41"></path><path d="m17.66 17.66 1.41 1.41"></path><path d="M2 12h2"></path><path d="M20 12h2"></path><path d="m6.34 17.66-1.41 1.41"></path><path d="m19.07 4.93-1.41 1.41"></path>'),
    "menu": _SVG.format(cls="lucide-menu", body='<path d="M4 5h16"></path><path d="M4 12h16"></path><path d="M4 19h16"></path>'),
    "link": _SVG.format(cls="lucide-link", body='<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"></path><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"></path>'),
}


# --------------------------------------------------------------------------- URLs
def enc_seg(seg: str) -> str:
    """Encode one path segment the way Obsidian Publish does: encodeURIComponent, then %20 -> '+'."""
    return urllib.parse.quote(seg, safe="!'()*-._~").replace("%20", "+")


def note_url(path: str) -> str:
    """'Goodness/What is pain?.md' -> 'Goodness/What+is+pain%3F' (site-relative, no leading slash)."""
    return "/".join(enc_seg(s) for s in path[: -len(".md")].split("/"))


def note_out_file(path: str) -> str:
    """File that GitHub Pages serves for note_url(path): the percent-decoded URL path plus '.html'."""
    return urllib.parse.unquote(note_url(path)) + ".html"


def file_url(path: str) -> str:
    """Attachment URL: plain percent-encoding (spaces as %20, never '+')."""
    return urllib.parse.quote(path, safe="/!'()*-._~")


def title_of(path: str) -> str:
    return posixpath.basename(path)[: -len(".md")] if path.endswith(".md") else posixpath.basename(path)


def sort_key(s: str):
    """Approximates JavaScript localeCompare, which Obsidian uses for sorting:
    punctuation/space before digits before letters, case-insensitive."""
    key = []
    for ch in s:
        if ch.isalpha():
            key.append((2, ch.casefold()))
        elif ch.isdigit():
            key.append((1, ch))
        else:
            key.append((0, ch))
    return key


# --------------------------------------------------------------------------- vault + link resolution
class Vault:
    def __init__(self, root: Path):
        self.root = root
        self.files = sorted(
            p.relative_to(root).as_posix()
            for p in root.rglob("*")
            if p.is_file() and not any(part.startswith(".") for part in p.relative_to(root).parts)
        )
        self.notes = [f for f in self.files if f.endswith(".md")]
        self.attachments = [f for f in self.files if not f.endswith(".md")]
        self.by_lower = {f.lower(): f for f in self.files}

    def resolve(self, link: str, source: str) -> str | None:
        """Obsidian-style link resolution: exact vault path, then relative to the
        linking note, then shortest path whose tail matches (case-insensitive)."""
        link = link.strip()
        if not link:
            return None
        low = link.lower().lstrip("/")
        for cand in (low, low + ".md"):
            if cand in self.by_lower:
                return self.by_lower[cand]
        src_dir = posixpath.dirname(source)
        rel = posixpath.normpath(posixpath.join(src_dir, link)).lower()
        for cand in (rel, rel + ".md"):
            if cand in self.by_lower:
                return self.by_lower[cand]
        matches = [
            f for f in self.files
            if any(f.lower() == c or f.lower().endswith("/" + c) for c in (low, low + ".md"))
        ]
        if not matches:
            return None
        matches.sort(key=lambda f: (posixpath.dirname(f) != src_dir, f.count("/"), len(f), f))
        return matches[0]


# --------------------------------------------------------------------------- markdown extensions
_commonmark_scan_delims = StateInline.scanDelims


def _obsidian_scan_delims(self, start, canSplitWord):
    """Obsidian is more lenient than CommonMark about '*' emphasis: a run followed by a space
    may still open, and a run preceded by a space may still close
    ("gamma * mass * c", "**a question? **", "universe,** looking far**")."""
    res = _commonmark_scan_delims(self, start, canSplitWord)
    if self.src[start] != "*":
        return res
    after = start + res.length
    can_open = res.can_open or (after < self.posMax and self.src[after] in " \t")
    can_close = res.can_close or (start > 0 and self.src[start - 1] in " \t")
    return type(res)(can_open, can_close, res.length)


StateInline.scanDelims = _obsidian_scan_delims

def wikilink_rule(state, silent):
    src, pos = state.src, state.pos
    if src.startswith("![[", pos):
        embed, start = True, pos + 3
    elif src.startswith("[[", pos):
        embed, start = False, pos + 2
    else:
        return False
    end = src.find("]]", start)
    if end < 0:
        return False
    inner = src[start:end]
    if not inner.strip() or "\n" in inner or "[[" in inner:
        return False
    if not silent:
        tok = state.push("wikilink", "", 0)
        tok.meta = {"inner": inner, "embed": embed}
    state.pos = end + 2
    return True


TAG_RE = re.compile(r"#([^\s#!\"$%&'()*+,.:;<=>?@\[\\\]^`{|}~]+)")


def tag_rule(state, silent):
    pos = state.pos
    if state.src[pos] != "#" or (pos > 0 and not state.src[pos - 1].isspace()):
        return False
    m = TAG_RE.match(state.src, pos)
    if not m or re.fullmatch(r"[0-9/]+", m.group(1)):
        return False
    if not silent:
        tok = state.push("obsidian_tag", "", 0)
        tok.content = m.group(1)
    state.pos = m.end()
    return True


LIST_ITEM_RE = re.compile(r"^([ \t]*)([-*+]|\d+[.)])([ \t]+)")


def nest_quotes_in_list_items(text: str) -> str:
    """Obsidian keeps a '>' line that directly follows a list item inside that item
    (CommonMark would end the list). Indent such lines so the quote nests the same way."""
    lines = text.split("\n")
    indent = None
    for i, line in enumerate(lines):
        m = LIST_ITEM_RE.match(line)
        if m:
            indent = len(m.group(0).expandtabs(4))
        elif not line.strip():
            indent = None
        elif indent is not None and line.startswith(">"):
            lines[i] = " " * indent + line
    return "\n".join(lines)


def split_wikilink(inner: str):
    target, _, alias = inner.partition("|")
    target, alias = target.strip(), alias.strip()
    path, _, sub = target.partition("#")
    return target, path.strip(), sub.strip(), alias


def wikilink_text(inner: str) -> str:
    target, path, sub, alias = split_wikilink(inner)
    if alias:
        return alias
    if path and sub:
        return f"{path} > {sub}"
    return sub or path


def inline_plain(children) -> str:
    out = []
    for t in children or []:
        if t.type in ("text", "code_inline", "math_inline"):
            out.append(t.content)
        elif t.type in ("softbreak", "hardbreak"):
            out.append(" ")
        elif t.type == "wikilink":
            out.append(wikilink_text(t.meta["inner"]))
        elif t.type == "obsidian_tag":
            out.append("#" + t.content)
        elif t.type == "image":
            out.append(inline_plain(t.children))
    return "".join(out)


def add_iframe_sandbox(markup: str) -> str:
    # Obsidian Publish sandboxes iframes written in notes; keep the same behaviour.
    return re.sub(r"<iframe\b(?![^>]*\bsandbox=)", f'<iframe sandbox="{IFRAME_SANDBOX}"', markup, flags=re.I)


@dataclass
class Page:
    path: str
    title: str
    url: str
    out_file: str
    depth: int
    body: str = ""
    headings: list = field(default_factory=list)
    links: set = field(default_factory=set)
    has_math: bool = False
    description: str = ""
    image: str = ""


class Renderer:
    def __init__(self, vault: Vault):
        self.vault = vault
        md = MarkdownIt("commonmark", {"html": True, "breaks": True, "linkify": True, "typographer": False})
        md.enable(["linkify", "strikethrough", "table"])
        md.linkify.set({"fuzzy_link": False, "fuzzy_email": False, "fuzzy_ip": False})
        md.normalizeLinkText = lambda url: url  # show bare URLs exactly as written (Obsidian does not decode them)
        front_matter_plugin(md)
        footnote_plugin(md)
        dollarmath_plugin(md, allow_space=False, allow_digits=False, double_inline=True)
        md.inline.ruler.before("link", "wikilink", wikilink_rule)
        md.inline.ruler.before("link", "obsidian_tag", tag_rule)
        for name in dir(self):
            if name.startswith("r_"):  # r_<token type> -> render rule, called as (tokens, idx, options, env)
                md.renderer.rules[name[2:]] = getattr(self, name)
        self.md = md

    # helpers ---------------------------------------------------------------
    def href_for_note(self, dest: str, env, sub: str = "") -> str:
        h = env["root"] + note_url(dest)
        if sub:
            h += "#" + urllib.parse.quote(sub, safe="")
        return h

    def embed_html(self, target: str, path: str, alias: str, env) -> str:
        dest = self.vault.resolve(path, env["page"].path)
        ext = (dest or path).rsplit(".", 1)[-1].lower() if "." in (dest or path) else ""
        size = re.fullmatch(r"(\d+)(?:x(\d+))?", alias or "")
        alt = target if (size or not alias) else alias
        if dest and ext in IMAGE_EXT:
            url = env["root"] + file_url(dest)
            dims = ""
            if size:
                dims = f' width="{size.group(1)}"' + (f' height="{size.group(2)}"' if size.group(2) else "")
            env["page"].image = env["page"].image or dest
            return (f'<span class="internal-embed image-embed is-loaded" src="{esc(target)}" alt="{esc(alt)}">'
                    f'<img src="{esc(url)}" alt="{esc(alt)}"{dims}></span>')
        if dest and ext == "pdf":
            url = env["root"] + file_url(dest)
            return (f'<span class="internal-embed pdf-embed is-loaded" src="{esc(target)}" alt="{esc(alt)}">'
                    f'<iframe src="{esc(url)}" style="width: 100%; height: 100%;"></iframe></span>')
        if dest and dest.endswith(".md"):
            env["page"].links.add(dest)
            return (f'<a class="internal-link" data-href="{esc(target)}" href="{esc(self.href_for_note(dest, env))}">'
                    f'{esc(alias or target)}</a>')
        if dest:
            return f'<a class="internal-link" href="{esc(env["root"] + file_url(dest))}">{esc(alias or target)}</a>'
        return f'<span class="internal-embed file-embed mod-empty is-unresolved" src="{esc(target)}">{esc(alias or target)}</span>'

    # render rules ------------------------------------------------------------
    def r_wikilink(self, tokens, idx, options, env):
        inner, embed = tokens[idx].meta["inner"], tokens[idx].meta["embed"]
        target, path, sub, alias = split_wikilink(inner)
        if embed:
            return self.embed_html(target, path, alias, env)
        page = env["page"]
        dest = self.vault.resolve(path, page.path) if path else page.path
        text = esc(wikilink_text(inner))
        if dest and dest.endswith(".md"):
            if dest != page.path:
                page.links.add(dest)
            href = self.href_for_note(dest, env, sub) if path else "#" + urllib.parse.quote(sub, safe="")
            return f'<a class="internal-link" data-href="{esc(target)}" href="{esc(href)}">{text}</a>'
        if dest:
            return f'<a class="internal-link" data-href="{esc(target)}" href="{esc(env["root"] + file_url(dest))}">{text}</a>'
        href = env["root"] + "/".join(enc_seg(s) for s in path.split("/"))
        return f'<a class="internal-link is-unresolved" data-href="{esc(target)}" href="{esc(href)}">{text}</a>'

    def r_obsidian_tag(self, tokens, idx, options, env):
        tag = tokens[idx].content
        return f'<a href="#{esc(tag)}" class="tag" target="_blank" rel="noopener nofollow">#{esc(tag)}</a>'

    def r_image(self, tokens, idx, options, env):
        tok = tokens[idx]
        src = tok.attrGet("src") or ""
        alt = inline_plain(tok.children)
        if re.match(r"^[a-z][a-z0-9+.-]*:", src, re.I):
            return f'<img src="{esc(src)}" alt="{esc(alt)}">'
        dest = self.vault.resolve(urllib.parse.unquote(src), env["page"].path)
        if not dest:
            return f'<img src="{esc(src)}" alt="{esc(alt)}">'
        env["page"].image = env["page"].image or dest
        url = env["root"] + file_url(dest)
        span_alt = f' alt="{esc(alt)}"' if alt else ""
        return (f'<span class="internal-embed image-embed is-loaded" src="{esc(src)}"{span_alt}>'
                f'<img src="{esc(url)}" alt="{esc(alt or src)}"></span>')

    def r_link_open(self, tokens, idx, options, env):
        tok = tokens[idx]
        href = tok.attrGet("href") or ""
        if not href:  # "[text]()" -- Obsidian renders a dead external link
            tok.attrSet("href", "#")
            tok.attrSet("class", "external-link")
            tok.attrSet("rel", "noopener nofollow")
        elif re.match(r"^[a-z][a-z0-9+.-]*:", href, re.I):
            tok.attrSet("class", "external-link")
            tok.attrSet("rel", "noopener nofollow")
            tok.attrSet("target", "_blank")
        elif href and not href.startswith("#"):
            path, _, sub = urllib.parse.unquote(href).partition("#")
            dest = self.vault.resolve(path, env["page"].path)
            if dest and dest.endswith(".md"):
                env["page"].links.add(dest)
                tok.attrSet("href", self.href_for_note(dest, env, sub))
                tok.attrSet("class", "internal-link")
                tok.attrSet("data-href", href)
            elif dest:
                tok.attrSet("href", env["root"] + file_url(dest))
        return self.md.renderer.renderToken(tokens, idx, options, env)

    def r_heading_open(self, tokens, idx, options, env):
        tok = tokens[idx]
        text = inline_plain(tokens[idx + 1].children).strip()
        if tok.level > 0:  # headings nested in lists/quotes: no outline entry or copy-link (as in Obsidian)
            return f'<{tok.tag} data-heading="{esc(text)}" dir="auto" id="{esc(text)}">'
        env["page"].headings.append((int(tok.tag[1]), text))
        return f'<{tok.tag} data-heading="{esc(text)}" dir="auto" class="publish-article-heading" id="{esc(text)}">'

    def r_heading_close(self, tokens, idx, options, env):
        if tokens[idx].level > 0:
            return f"</{tokens[idx].tag}>\n"
        return f' <span class="clickable-icon" aria-label="Copy link">{ICON["link"]}</span></{tokens[idx].tag}>\n'

    def r_paragraph_open(self, tokens, idx, options, env):
        return "" if tokens[idx].hidden else '<p dir="auto">'

    def r_list_item_open(self, tokens, idx, options, env):
        return '<li dir="auto">'

    def r_html_block(self, tokens, idx, options, env):
        return add_iframe_sandbox(tokens[idx].content)

    def r_html_inline(self, tokens, idx, options, env):
        return add_iframe_sandbox(tokens[idx].content)

    def r_front_matter(self, tokens, idx, options, env):
        return ""

    def r_math_inline(self, tokens, idx, options, env):
        env["page"].has_math = True
        return f'<span class="math math-inline is-loaded">\\({esc(tokens[idx].content)}\\)</span>'

    def r_math_inline_double(self, tokens, idx, options, env):
        env["page"].has_math = True
        return f'<span class="math math-block is-loaded">\\[{esc(tokens[idx].content)}\\]</span>'

    def r_math_block(self, tokens, idx, options, env):
        env["page"].has_math = True
        return f'<div class="math math-block is-loaded">\\[{esc(tokens[idx].content)}\\]</div>\n'

    def r_math_block_label(self, tokens, idx, options, env):
        return self.r_math_block(tokens, idx, options, env)

    # Obsidian-style footnotes
    def _fid(self, tokens, idx, env):
        meta = tokens[idx].meta
        n = meta["id"] + 1
        sub = f"-{meta['subId']}" if meta.get("subId", 0) > 0 else ""
        return n, f"{n}{sub}-{env['fn_hash']}"

    def r_footnote_ref(self, tokens, idx, options, env):
        n, fid = self._fid(tokens, idx, env)
        label = tokens[idx].meta.get("label", str(n))
        return (f'<sup class="footnote-ref" data-footnote-id="fnref-{fid}" id="fnref-{fid}">'
                f'<a class="footnote-link" href="#fn-{fid}" data-footref="{esc(label)}">[{n}]</a></sup>')

    def r_footnote_block_open(self, tokens, idx, options, env):
        return '<section class="footnotes"><hr>\n<ol>\n'

    def r_footnote_block_close(self, tokens, idx, options, env):
        return "</ol>\n</section>\n"

    def r_footnote_open(self, tokens, idx, options, env):
        n = tokens[idx].meta["id"] + 1
        fid = f"{n}-{env['fn_hash']}"
        return f'<li data-footnote-id="fn-{fid}" id="fn-{fid}" dir="auto">'

    def r_footnote_close(self, tokens, idx, options, env):
        return "</li>\n"

    def r_footnote_anchor(self, tokens, idx, options, env):
        n, fid = self._fid(tokens, idx, env)
        return f'<a class="footnote-backref footnote-link" href="#fnref-{fid}">↩︎</a>'

    # whole document ---------------------------------------------------------------
    def render(self, page: Page) -> None:
        text = nest_quotes_in_list_items((VAULT / page.path).read_text(encoding="utf-8"))
        env = {"page": page, "root": "../" * page.depth,
               "fn_hash": hashlib.sha1(page.path.encode()).hexdigest()[:16]}
        tokens = self.md.parse(text, env)
        blocks, i = [], 0
        while i < len(tokens):
            j, depth = i, 0
            while True:
                depth += tokens[j].nesting
                if depth <= 0:
                    break
                j += 1
            chunk, first = tokens[i:j + 1], tokens[i]
            i = j + 1
            if first.type == "front_matter":
                continue
            inner = self.md.renderer.render(chunk, self.md.options, env)
            blocks.append((self.block_class(first), inner))
            if not page.description and first.type == "paragraph_open":
                plain = " ".join(inline_plain(chunk[1].children).split())
                if len(plain) > 30:
                    page.description = plain if len(plain) <= 200 else plain[:197].rsplit(" ", 1)[0] + "…"
        page.body = "".join(f'<div class="{cls}">{inner}</div>' for cls, inner in blocks)

    @staticmethod
    def block_class(tok) -> str:
        t = tok.type
        if t == "paragraph_open":
            return "el-p"
        if t == "heading_open":
            return "el-" + tok.tag
        if t in ("bullet_list_open", "ordered_list_open", "blockquote_open", "table_open"):
            return "el-" + tok.tag
        if t == "hr":
            return "el-hr"
        if t in ("fence", "code_block"):
            return "el-pre"
        if t == "footnote_block_open":
            return "el-section"
        if t == "html_block":
            m = re.match(r"\s*<\s*([a-zA-Z][a-zA-Z0-9-]*)", tok.content)
            return "el-" + (m.group(1).lower() if m else "div")
        return "el-div"


# --------------------------------------------------------------------------- page chrome
def nav_tree(notes: list[str]) -> dict:
    tree = {"folders": {}, "files": []}
    for n in notes:
        node = tree
        parts = n.split("/")
        for part in parts[:-1]:
            node = node["folders"].setdefault(part, {"folders": {}, "files": []})
        node["files"].append(n)
    return tree


def render_nav(tree: dict, active: str | None, root: str, prefix: str = "") -> str:
    out = []
    for name in sorted(tree["folders"], key=sort_key):
        sub = tree["folders"][name]
        fpath = prefix + name
        open_ = bool(active and active.startswith(fpath + "/"))
        c = "" if open_ else " is-collapsed"
        out.append(
            f'<div class="tree-item{c}"><div class="tree-item-self mod-collapsible is-clickable" data-path="{esc(fpath)}" role="button" tabindex="0" aria-expanded="{"true" if open_ else "false"}">'
            f'<div class="tree-item-icon collapse-icon{c}">{ICON["chevron"]}</div>'
            f'<div class="tree-item-inner">{esc(name)}</div></div>'
            f'<div class="tree-item-children">{render_nav(sub, active, root, fpath + "/")}</div></div>'
        )
    for f in sorted(tree["files"], key=lambda f: sort_key(title_of(f))):
        act = " mod-active" if f == active else ""
        out.append(
            f'<div class="tree-item"><div class="tree-item-self is-clickable{act}" data-path="{esc(f)}">'
            f'<div class="tree-item-inner"><a href="{esc(root + note_url(f))}">{esc(title_of(f))}</a></div></div></div>'
        )
    return "".join(out)


def render_outline(headings: list) -> str:
    root = {"level": 0, "children": []}
    stack = [root]
    for level, text in headings:
        node = {"level": level, "text": text, "children": []}
        while stack[-1]["level"] >= level:
            stack.pop()
        stack[-1]["children"].append(node)
        stack.append(node)

    def walk(nodes):
        return "".join(
            f'<div class="tree-item"><div class="tree-item-self is-clickable" data-heading="{esc(n["text"])}">'
            f'<a class="tree-item-inner" href="#{esc(urllib.parse.quote(n["text"], safe=""))}">{esc(n["text"])}</a></div>'
            f'<div class="tree-item-children">{walk(n["children"])}</div></div>'
            for n in nodes
        )

    return walk(root["children"])


def render_backlinks(sources: list[str], root: str) -> str:
    if not sources:
        return ""
    items = "".join(
        f'<div class="backlink-item"><a class="internal-link" data-href="{esc(s)}" href="{esc(root + note_url(s))}">{esc(title_of(s))}</a></div>'
        for s in sources
    )
    return ('<div class="backlinks"><div class="published-section-header"><span>Links to this page</span></div>'
            f'<div class="backlink-items-container">{items}</div></div>')


HEAD_SCRIPT = ("<script>(function(){try{var t=localStorage.getItem('site-theme');if(t&&t!=='light'){"
               "document.documentElement.classList.add('theme-'+t+'-preload')}}catch(e){}})();</script>")
BODY_SCRIPT = ("<script>(function(){var t=null;try{t=localStorage.getItem('site-theme')}catch(e){}"
               "var c=document.body.classList;if(t&&t!=='light'){c.remove('theme-light');c.add('theme-'+t)}})();</script>")


def page_html(*, title: str, root: str, canonical: str, description: str, image: str, body: str,
              nav: str, outline: str, footer: str, has_math: bool, not_found: bool = False) -> str:
    full_title = f"{title} - {SITE_NAME}"
    desc = description or full_title
    og_image = f'<meta property="og:image" content="{esc(SITE_URL + "/" + file_url(image))}">' if image else ""
    ga = (f'<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>'
          "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
          f"gtag('js',new Date());gtag('config','{GA_ID}');</script>") if GA_ID else ""
    math = ("<script>window.MathJax={tex:{inlineMath:[['\\\\(','\\\\)']],displayMath:[['\\\\[','\\\\]']]},"
            "options:{ignoreHtmlClass:'published-container',processHtmlClass:'math'},"
            "chtml:{scale:1}};</script>"
            f'<script defer src="{MATHJAX_URL}"></script>') if has_math else ""
    canonical_tag = f'<link rel="canonical" href="{esc(canonical)}">' if canonical else ""
    robots = '<meta name="robots" content="noindex">' if not_found else ""
    right = ("" if not outline else
             '<div class="outline-view-outer"><div class="list-item published-section-header"><span>On this page</span></div>'
             f'<div class="outline-view">{outline}</div></div>')
    main = (body if not not_found else
            '<div class="not-found-container"><div class="not-found-title">Not found</div>'
            '<div class="not-found-description">This page does not exist</div></div>')
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(full_title)}</title>
<meta name="description" content="{esc(desc)}">
{canonical_tag}{robots}
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:site_name" content="{esc(SITE_NAME)}">
<meta property="og:type" content="article">
{f'<meta property="og:url" content="{esc(canonical)}">' if canonical else ''}{og_image}
<meta name="twitter:card" content="summary">
<link rel="icon" href="{root}assets/favicon-32.jpg" sizes="32x32">
<link rel="apple-touch-icon" href="{root}assets/apple-touch-icon.jpg">
<link rel="stylesheet" href="{root}assets/publish.css">
{HEAD_SCRIPT}{ga}{math}
</head>
<body class="theme-light">
{BODY_SCRIPT}
<div class="archive-banner" role="note">These notes were archived on {ARCHIVED_ON} and are kept here for archival purposes. For my latest writing, see <a href="{MAIN_SITE}">invertedpassion.com</a>.</div>
<div class="published-container is-readable-line-width has-navigation{' has-outline' if outline else ''}{' has-not-found' if not_found else ''}">
<div class="site-body">
<div class="site-body-left-column"><div class="site-body-left-column-inner">
<a class="site-body-left-column-site-name" href="{root or './'}">{esc(SITE_NAME)}</a>
<div class="site-body-left-column-site-theme-toggle"><span class="option mod-dark">{ICON["moon"]}</span><div class="checkbox-container" role="switch" aria-label="Toggle dark mode" tabindex="0"></div><span class="option mod-light">{ICON["sun"]}</span></div>
<nav class="nav-view-outer"><div class="nav-view"><div class="tree-item"><div class="tree-item-children">{nav}</div></div></div></nav>
</div></div>
<div class="site-body-center-column">
<div class="site-header"><div class="clickable-icon" role="button" aria-label="Open navigation" tabindex="0">{ICON["menu"]}</div><a class="site-header-text" href="{root or './'}">{esc(SITE_NAME)}</a></div>
<div class="render-container"><div class="render-container-inner"><div class="publish-renderer">
<main class="markdown-preview-view markdown-rendered"><div class="markdown-preview-sizer markdown-preview-section">
{'' if not_found else f'<div class="mod-header mod-ui"><h1 class="page-header">{esc(title)}</h1></div>'}
{main}
<div class="mod-footer mod-ui">{footer}</div>
</div></main>
</div></div>
<div class="site-body-right-column"><div class="site-body-right-column-inner">{right}</div></div>
</div>
</div>
</div>
<div class="site-footer"><a href="{MAIN_SITE}">Archived from Obsidian Publish</a></div>
<div class="nav-backdrop"></div>
</div>
<script src="{root}assets/publish.js" defer></script>
</body>
</html>
"""


# --------------------------------------------------------------------------- build
def link_or_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)  # hard link: no extra disk space; git stores the content once either way
    except OSError:
        shutil.copy2(src, dst)


def clean_output() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()


def build() -> None:
    vault = Vault(VAULT)
    renderer = Renderer(vault)
    pages: dict[str, Page] = {}
    for path in vault.notes:
        url = note_url(path)
        pages[path] = Page(path=path, title=title_of(path), url=url, out_file=note_out_file(path),
                           depth=url.count("/"))
    for page in pages.values():
        renderer.render(page)

    backlinks = defaultdict(set)
    for page in pages.values():
        for dest in page.links:
            if dest in pages and dest != page.path:
                backlinks[dest].add(page.path)

    clean_output()
    tree = nav_tree(vault.notes)
    for page in pages.values():
        root = "../" * page.depth
        is_index = page.path == INDEX_NOTE
        kwargs = dict(
            title=page.title, root=root, description=page.description, image=page.image, body=page.body,
            nav=render_nav(tree, page.path, root), outline=render_outline(page.headings),
            footer=render_backlinks(sorted(backlinks[page.path], key=lambda p: sort_key(title_of(p))), root), has_math=page.has_math,
        )
        out = OUT / page.out_file
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(page_html(canonical=f"{SITE_URL}/{'' if is_index else page.url}", **kwargs), encoding="utf-8")
        if is_index:  # the site root shows the start page, as on Obsidian Publish
            (OUT / "index.html").write_text(page_html(canonical=f"{SITE_URL}/", **kwargs), encoding="utf-8")

    # 404 page: absolute URLs (it is served at arbitrary paths) + client-side fallback for URL variants
    known = {}
    for page in pages.values():
        key = urllib.parse.unquote(page.url).replace("+", " ").lower()
        known[key] = page.url
    not_found = page_html(title="Not found", root="/", canonical="", description="", image="", body="",
                          nav=render_nav(tree, None, "/"), outline="", footer="", has_math=False, not_found=True)
    redirect = ("<script>(function(){var K=" + json.dumps(known, ensure_ascii=False) + ";"
                "var p=location.pathname.replace(/^\\/+|\\/+$/g,'');"
                "try{p=decodeURIComponent(p.replace(/\\+/g,' '))}catch(e){p=p.replace(/\\+/g,' ')}"
                "p=p.replace(/\\.(md|html)$/i,'').toLowerCase();"
                "var u=K[p];if(u!==undefined&&'/'+u!==location.pathname){location.replace('/'+u+location.hash)}})();</script>")
    (OUT / "404.html").write_text(not_found.replace("</head>", redirect + "\n</head>", 1), encoding="utf-8")

    # attachments, theme assets, GitHub Pages files
    for f in vault.attachments:
        link_or_copy(VAULT / f, OUT / f)
    (OUT / "assets").mkdir(exist_ok=True)
    for f in THEME.iterdir():
        if f.is_file() and not f.name.startswith("."):
            shutil.copy2(f, OUT / "assets" / f.name)
    (OUT / "CNAME").write_text(CNAME + "\n")
    (OUT / ".nojekyll").write_text("")  # serve files/folders starting with "_" (e.g. /_Start+here_)
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}/sitemap.xml\n")
    sitemap_order = sorted(pages.values(), key=lambda p: (p.path != INDEX_NOTE,))
    locs = "".join(f"<url><loc>{esc(SITE_URL + '/' + p.url)}</loc></url>" for p in sitemap_order)
    (OUT / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{locs}</urlset>\n')

    print(f"Built {len(pages)} pages and {len(vault.attachments)} attachments into {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    build()
