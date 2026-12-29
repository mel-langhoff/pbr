# PBR – Publishing Studio
> Prepare your completed manuscript for publication.

**0.2.1: local development and hosted-beta setup release** of the new browser-based
publishing workshop inspired by Author Alchemy. PBR can now be configured for an invite-only hosted beta. It is not deployed
or production-hardened by this package. See [VERCEL-SETUP.md](VERCEL-SETUP.md)
for persistence, account provisioning and deployment instructions. Do not upload
confidential manuscripts until your hosted deployment is secured and validated.

## What's new in Proofreading Studio (0.2.0)

- Three manuscript editing modes: working pages, full manuscript, and rich
  text with bold, italic, underline, clear formatting and native undo/redo.
  Select text to format it; formatting is saved in draft history and exported
  to PDF and Word. Basic inline emphasis is also read from DOCX.
- Jump to a detected chapter from the manuscript toolbar.
- A dedicated grammar review finds selected common English mistakes.
  Check individual suggestions, edit the replacement, and apply only approved
  changes. Use current page, current chapter or whole manuscript scope.
- The same review desk supports dialogue, chapter spacing, excess spaces,
  trailing spaces, extra blank lines and exact find/replace matches.
  Ctrl+H still opens the familiar find and replace panel.
- Reading view shows the actual generated PDF in single-page or facing-page
  spreads with page navigation and zoom. Its page numbers are the PDF's
  physical page positions, not necessarily printed page labels.
- Read with Norbert: local browser voice, rate, play, pause/resume and stop.
  Read the book, a working page, a chapter, or the last selected text.
  Voice availability depends on the browser and device; remote voices are
  excluded. Test the voice before relying on this feature.
- Norbert knows more book-editing commands and can prepare reviewable edits,
  without applying them on his own. Optional local-server Ollama chat answers
  open-ended questions without automatically sending manuscript text. See
  [NORBERT-CHAT.md](NORBERT-CHAT.md).
- Adds a backward-compatible database migration for inline formatting.
  Stop the server, back up the data folder, then extract the update directly
  over the existing pbr-studio source. It contains no user data.

## Previous: Page-by-Page edition (0.1.4)

- Manuscript opens in Page by page mode, with previous/next and a page-number
  jump. Full manuscript switches back to the original editor. A layout-aware
  working-page map preserves every source character; changes to a page update
  the single canonical manuscript and autosave normally. Working page breaks
  remain stable while editing; Refresh page breaks recalculates them.
  These are estimated manuscript working pages, starting with the first
  manuscript page. PDF/Word page numbers may differ, especially with generated
  contents pages and Word reflow.
- Ctrl+F and Ctrl+H open Find & replace; the current editing mode determines
  whether matches affect the current page or the whole manuscript.
  Ctrl+S saves. The main Save my work button and save status are in the sidebar.
- Optional running text at the top and bottom of PDF and Word pages, with left,
  center, and right alignment. Page numbering remains independent; keep text
  short for a readable result.
- Norbert can prepare one blank line after each chapter heading, dialogue
  separation, or exact quoted replacements such as replace "old" with "new".
  Bulk changes require review and explicit confirmation. These are supported
  rules/commands, not a general-purpose AI editor.
- Removed the large sidebar logo; kept the banner, login logo, and both Norbert
  outfits. No database migration required.

## What's new in the Publishing Banner edition (0.1.3)

- Uses the supplied PBR book logo in the sidebar and sign-in screen.
- Uses the supplied manuscript-editing banner on the books dashboard,
  replacing the previous can illustration. Both assets are included unchanged.
- Responsive layout keeps the real heading, upload and practice-book buttons
  readable. All editing, export, login, and Norbert features are unchanged.

## What's new in the Can & Campus edition (0.1.2)

- Original retro beer-can-inspired branding: cobalt, cream and red label,
  ribbon monogram and dimensional can illustration. All interface instructions
  remain professional.
- All sidebar tools are clickable before a manuscript is selected. If there's
  exactly one book, the requested tool opens with it; otherwise choose a book,
  upload a manuscript or try the practice manuscript and continue to that tool.
- Norbert has a new optional collegiate outfit. Switch between the classic
  and fraternity versions in his help panel; your preference stays in the browser.

## What's new in the Blue Ribbon edition

- Original navy, cream and red styling, with professional, plain-language labels.
- Norbert, the original Author Alchemy raven, is an optional built-in publishing
  guide. His sidebar provides conversational help and links to real tools.
  He checks current word/chapter counts locally. This earlier version did not
  support optional server chat; 0.2.0 adds it as described above.
  Toggle the panel using the Norbert button; animation can be disabled.
- Existing users, books, original uploads and history are unchanged. Stop the
  server and extract the update over the existing source folder. Keep a backup
  of your data folder. The archive contains no database or virtual environment.

## First run on Windows (Git Bash)

From the extracted `pbr-studio` directory:

    python -m venv .venv
    source .venv/Scripts/activate
    python -m pip install -r requirements.txt
    python -m unittest discover -s tests -v
    python -m pbr create-user mel@example.com --owner
    python -m pbr create-user author@example.com
    python -m pbr serve

Use real email identifiers instead of the examples, and choose strong, unique
passwords at the interactive prompts. No email is sent; these are private
locally provisioned accounts, not public signups. Open http://127.0.0.1:8000
and log in. The owner can see all projects; each editor can access only their
own. Test both accounts, without sharing passwords. The development server
only listens on your computer. To stop the server, use Ctrl+C.

## What works

- My books: private dashboard, login and logout, practice manuscript, TXT,
  DOCX, and selectable-text PDF import (20 MB file cap).
- Original upload is retained as a separate immutable application record.
- Manuscript editor with working pages and inline rich-text mode, word and chapter counts, find and replace
  one occurrence or all exact matches; browser-native spelling suggestions.
- Page layout: independent margins, inches/cm, trim sizes, type size,
  line spacing, mirrored margins, chapter starts, page numbers and TOC.
- Draft history: autosave after editing (1.8 seconds), three previous saved
  versions, restore as a new revision, optimistic version-conflict checking.
- Dialogue tools: conservative quotation-pair separation with review before
  applying. Dialogue tags and quotes need human review.
- Preview & export: generated PDF preview and PDF/DOCX/TXT exports. PDF chapter
  contents use actual generated page numbers. Word's dynamic contents need
  updating in Word or another compatible editor. Pagination may differ.
- Responsive navy, cream and red interface with no external CDN assets.

## Architecture and privacy

    Browser (HTML/CSS/JavaScript) -> FastAPI -> SQLite
                                            -> python-docx / PyMuPDF / ReportLab

This is a Python-first single-server starter, rather than a separately built
React application, to remove the Node/npm prerequisite while testing. The
JSON API is independent of the frontend and can be used with React later.

SQLite stores accounts, sessions, project records, original attachments and
drafts under `data/pbr.sqlite3` (WAL files may also exist). `PBR_DATA_DIR`
overrides the storage directory. The server never mounts that directory as
static content. Authentication uses PBKDF2 password hashes with random salts,
random revocable server-side session tokens, HttpOnly SameSite cookies,
CSRF checks, a basic login attempt limit and per-project checks for each
operation. The local database is **not separately encrypted at rest**. The
owner account has access to every project. Keep backups private; never commit
`data/` or passwords to Git. Use the SQLite backup API or stop the server before
taking a database copy. Deleting a project removes its active DB rows and
draft history; it is not a forensic secure erasure of WAL, old backups or disk.

## Before public/private internet deployment

0.2.1 includes an explicit Vercel entrypoint and optional persistent PostgreSQL
(Supabase transaction pooler) with private server-side originals, sessions and
drafts. It will show a setup-required screen on Vercel until configured.
See VERCEL-SETUP.md. SQLite remains local-only. Further production hardening
and larger-scale architecture may include:

1. Supabase Auth with invite-only accounts, password recovery, and tested
   server-side identity/authorization (or an equivalent managed identity service).
2. PostgreSQL for durable project metadata, text and revision history with
   tested ownership and explicit collaborator permissions.
3. Private object storage (e.g. private Vercel Blob or Supabase Storage) for
   source files and exports, permission checked downloads, scoped credentials,
   retention and deletion policy. Never use a public blob URL for a manuscript.
4. HTTPS, secure cookies, CSRF, explicit CORS policy if frontend and backend
   are split, managed secrets, abuse limits, authorization and security review,
   file scanning and isolated document-processing jobs with resource/time limits.
5. Test long manuscripts, output typography, backups and recovery, and
   authenticated access from your friend's actual browser. No production
   deployment is included. Consult third-party library license obligations
   (notably PyMuPDF and MuPDF) before distributing/operating publicly.

## Known limitations

- Imports use document text, not complete original layout. Basic DOCX inline
  emphasis is preserved, but tables, arbitrary styles, images, footnotes,
  manual page breaks and scanned PDF OCR are not supported.
  The original is downloadable. Always compare import and exports to it.
- PDF exports use bundled DejaVu Serif, primarily for Latin-script books.
  Complex scripts, unusual glyphs and emoji may not render; proof before print.
- PDF TOC uses chapter headings beginning with Chapter + digits, Roman
  numerals or English one through ten. Long book rendering is synchronous.
- Autosave retains only three previous saved drafts. The practice book is
  fictional, not the user's friend's manuscript. Concurrent edits are detected
  rather than merged; if a conflict occurs copy your changes before reload.
- Rich mode supports only bold, italic and underline, not a full Word layout
  editor. Plain editing and bulk replacements inherit the format at the start
  of the edited text; review emphasis after replacement. Very large books may
  be easier to edit page by page.
- Grammar checking is a small rule-based English checker, not a comprehensive
  grammar engine. Browser spell checking depends on device language settings.
- No real-time collaboration, EPUB, or cover builder yet.
- The optional Ollama chatbot receives only explicitly typed chat messages
  and short chat history; it cannot run editing tools. PBR does not automatically
  send manuscripts to any AI service or analytics. Chat is not persisted by PBR.
- DejaVu font license is included in `pbr/fonts/LICENSE.txt`.

## Validation

The local backend suite covers imports, revisions, authentication, actual PDF
pages, inline formatting and the optional chat API. The Chromium browser smoke
test exercises sign-in, rich mode, chapter navigation, individual grammar and
bulk approvals, export, PDF facing pages, simulated local voice controls,
revisions and mobile-width navigation. The physical audio output and live
Ollama inference are not tested; the chat endpoint is tested with a mock.
The friend's actual browser/device is not tested. To run the optional browser smoke test from the project root:

    python -m pip install playwright
    python -m playwright install chromium
    PYTHONPATH=. python tests/browser_smoke.py

## Structure

- `pbr/app.py` — HTTP endpoints, authorizations, imports and exports.
- `pbr/store.py` — database schema, accounts and sessions.
- `pbr/documents.py` — book layout, document import/export.
- `pbr/richtext.py` — validated inline format ranges.
- `pbr/reading.py` — private on-demand print-proof page images.
- `pbr/chat.py` — optional Ollama advisory chat.
- `pbr/static/` — browser UI; features.js provides the expanded editing tools.
- `pbr/fonts/` — PDF font files and license.
- `tests/test_pbr.py` — runtime, privacy, formatting and revision tests.

## Development roadmap
0.3: hosted invite-only private beta; durable storage; production security.
0.4: deeper proofreading and manuscript import, cover and ebook tools.
