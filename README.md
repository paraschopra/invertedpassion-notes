# Notes of InvertedPassion: archive

A static, self-hosted replica of **https://notes.invertedpassion.com**, which was published with
Obsidian Publish until it was archived on 3 December 2026. It is built for GitHub Pages: the
look, the navigation and every page URL match the original, so existing links and Google's index
keep working once DNS points at GitHub.

## What's in here

| Path | What it is |
| --- | --- |
| `vault/` | The published notes exactly as Obsidian Publish served them: 84 Markdown notes and 98 attachments, in their original folders. You can open this folder as an Obsidian vault. |
| `docs/` | The generated website that GitHub Pages serves. **Do not edit by hand**; run `build.py`. |
| `build.py` | Turns `vault/` into `docs/`. |
| `theme/` | Stylesheet, script and icons for the site (copied into `docs/assets/`). |
| `serve.py` | Local preview server that resolves URLs the way GitHub Pages does. |

Only notes that were public on Obsidian Publish are included. Nothing else from the private vault is.

## How it matches the original

- **URLs:** every page keeps its Obsidian Publish address, e.g. `/Goodness/What+is+pain%3F` is the
  file `docs/Goodness/What+is+pain?.html`. GitHub Pages serves `X.html` for `/X`, so no redirects are
  needed. `/` shows the start page, as before. `sitemap.xml` lists the same 84 URLs.
- **Look:** the same three-column layout (file tree, note, "On this page" outline), fonts, colours,
  light and dark themes (the visitor's saved theme preference carries over), mobile menu, hover previews of linked notes,
  "Links to this page" backlinks, MathJax maths, embedded images and PDFs.
- **Rendering:** wikilinks, embeds, tags, footnotes and soft line breaks follow Obsidian's rules,
  including a few non-CommonMark quirks (for example, `**bold **` with a trailing space still renders bold).
  The generated pages were diffed against the live site: 83 of 84 notes produce identical content,
  and the last differs only by an invisible trailing line break.
- **Additions:** a one-line archive notice at the top of every page, canonical URLs and
  descriptions for search engines, and a 404 page that redirects URL variants (different case,
  `%20` instead of `+`, a trailing `.md` or `/`) to the right note.
- The original Google Analytics tag (`G-0QTRK0E5LW`) is kept. Set `GA_ID = ""` in `build.py` to remove it.

## Rebuild after editing

```bash
pip install -r requirements.txt
python build.py        # regenerates docs/ from vault/
python serve.py        # preview at http://127.0.0.1:8000/
```

The archive date, banner text and site name are constants at the top of `build.py`.

## Moving the domain from Obsidian Publish to GitHub Pages

1. Push this repository to GitHub, e.g. `paraschopra/notes-archive` (public, or private on a paid plan).
2. On GitHub, go to **Settings → Pages**. Set **Source: Deploy from a branch** with branch `main` and folder `/docs`.
   GitHub reads `docs/CNAME` and sets the custom domain to `notes.invertedpassion.com`.
3. *(Recommended)* Under **GitHub Settings → Pages → Verified domains**, verify `invertedpassion.com`,
   so no other GitHub account can claim the subdomain.
4. In **Cloudflare DNS** for `invertedpassion.com`, replace the existing `notes` record (it currently points
   at Obsidian) with:

   | Type | Name | Target | Proxy |
   | --- | --- | --- | --- |
   | CNAME | `notes` | `paraschopra.github.io` | **DNS only** (grey cloud) |

   Keep it DNS-only until GitHub has issued the HTTPS certificate. Proxied records stop the certificate from being issued.
5. Back in **Settings → Pages**, wait for the DNS check to pass, then tick **Enforce HTTPS**.
   This usually takes from a few minutes to an hour.
6. Check a few old URLs, e.g. `/`, `/_Start+here_`, `/Goodness/What+is+pain%3F`,
   `/AI+and+deep+learning/Introduction+to+%F0%9F%AB%90+Blueberry`.
7. *(Optional)* In Google Search Console, resubmit `https://notes.invertedpassion.com/sitemap.xml`.
8. Only after the new site is live, let the Obsidian Publish subscription lapse. Unpublishing
   while DNS still points at Obsidian would take the old site down early.
