# PBR – Publishing Studio
> Prepare your completed manuscript for publication.

**0.1.3: private, local development release** of the new browser-based
publishing workshop inspired by Author Alchemy. PBR is not yet a hosted or
production-hardened service. Do not expose this development server on the
internet or upload a confidential real manuscript to a public test deployment.

## What's new in the Publishing Banner edition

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
  He checks current word/chapter counts locally, but is not a general-purpose
  chatbot or grammar-checking AI. Nothing in his chat is sent to a server.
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
- Plain-text manuscript editor, word and chapter counts, find and replace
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

This build is intentionally NOT wired to Vercel/Supabase. SQLite on a
serverless ephemeral filesystem is not durable production storage.
The next milestone is production architecture:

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

- Imports use document text, not complete original layout. Tables, inline
  styles, images, footnotes, page breaks, and scanned PDF OCR are not supported.
  The original is downloadable. Always compare import and exports to it.
- PDF exports use bundled DejaVu Serif, primarily for Latin-script books.
  Complex scripts, unusual glyphs and emoji may not render; proof before print.
- PDF TOC uses chapter headings beginning with Chapter + digits, Roman
  numerals or English one through ten. Long book rendering is synchronous.
- Autosave retains only three previous saved drafts. The practice book is
  fictional, not the user's friend's manuscript. Concurrent edits are detected
  rather than merged; if a conflict occurs copy your changes before reload.
- No real-time collaborative cursors, full rich-text editing, Norbert/local
  models, advanced grammar check, EPUB or cover builder yet.
- PBR does not send manuscripts to external AI services or analytics.
- DejaVu font license is included in `pbr/fonts/LICENSE.txt`.

## Validation

The local backend suite passed six tests on Linux. A separate Chromium smoke
test exercised sign-in, practice book, editing, layout, PDF generation request,
Word download, dialogue review, version history and mobile-width navigation.
The native PDF viewer and your friend’s actual Windows/browser combination
were not tested. To run the optional browser smoke test from the project root:

    python -m pip install playwright
    python -m playwright install chromium
    PYTHONPATH=. python tests/browser_smoke.py

## Structure

- `pbr/app.py` — HTTP endpoints, authorizations, imports and exports.
- `pbr/store.py` — database schema, accounts and sessions.
- `pbr/documents.py` — book layout, document import/export.
- `pbr/static/` — browser UI.
- `pbr/fonts/` — PDF font files and license.
- `tests/test_pbr.py` — runtime, privacy, formatting and revision tests.

## Development roadmap
0.2: deployed invite-only private beta; cloud data persistence; storage security.
0.3: enhanced editorial tools, proofreading and rich manuscript import.
0.4: cover, ebook and print review; Norbert only as an opt-in companion.
