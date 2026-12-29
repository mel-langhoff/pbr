# PBR 0.2.1 — Vercel and persistent PostgreSQL

## Fix the build first

This release includes root-level app.py, pyproject.toml and vercel.json.
Keep app.py next to requirements.txt in your GitHub repository root (NOT inside
the pbr/ package). In Vercel, use FastAPI, Root Directory ./, and defaults for
build/install/output. Push the update to the connected branch or import it again.

The app can load without a database, but displays a database setup screen.
All API writes are disabled in that state. It will never create a throwaway
SQLite database on Vercel. Locally, python -m pbr serve still uses the existing
SQLite database unless you explicitly configure PBR_DATABASE_URL.

## Connect persistent storage

1. Create a **dedicated** Supabase project for PBR. In its Connect dialog copy
   the **Transaction pooler** PostgreSQL connection URI. Substitute your
   database password in the URI; URL-encode special characters if needed.
   This is a database connection string, not an API key or the project URL.
2. Keep the URI private. In Vercel Settings > Environment Variables, add:
   - Name: PBR_DATABASE_URL
   - Value: your actual PostgreSQL transaction-pooler URI, with TLS enabled.
   - Production and Preview only if the preview uses the intended private test
     database (ideally use separate production and preview databases).
3. Provision the database from your local Git Bash terminal in the PBR repo:

       source .venv/Scripts/activate
       python -m pip install -r requirements.txt
       read -rsp "Paste the PostgreSQL URI: " PBR_DATABASE_URL; echo
       export PBR_DATABASE_URL
       python -m pbr init-db
       python -m pbr create-user admin@admin.com --owner
       python -m pbr create-user author@example.com
       unset PBR_DATABASE_URL

   Replace the example email with your friend's intended login. Enter unique
   12+ character passwords at the prompts. This initializes a private schema,
   not the public schema. There is no open registration or default password.
   The setup commands do not copy local drafts or users into the hosted database.
   Never put your URI or password in Git, chat, browser scripts or public files.
   The URI is read without echoing or storing it in shell history. Use a
   verified TLS mode (verify-full + trusted CA) where your provider supports it;
   this version defaults to TLS encryption (require), not certificate identity
   verification. The driver disables prepared statements for transaction pooling.
4. Redeploy in Vercel after adding the variable. Visit the deployment URL,
   append /api/health, and look for {"status":"ready"}. Then sign in.
5. Test with the fictional practice manuscript before uploading a real book.
   Save, log out, log back in and verify revisions. Test with both accounts:
   an editor cannot see another editor's project; the owner sees all projects.

## What has changed

- An explicit root ASGI entry point and Vercel packaging rules for static assets
  and fonts, independent of the nested package.
- Persistent server-side PostgreSQL storage for users, login attempts, sessions,
  original uploads, formatted manuscript text, settings and three revisions.
  Original uploads use private BYTEA columns, not public object URLs. This is
  intentionally sized for a small invite-only beta (3 MB upload limit; large
  encoded manuscripts may be refused to avoid serverless payload limits).
- Secure cookies for the deployed app, authorization/CSRF checks for private
  data, private schema with no public grants and RLS enabled, transactions and
  cross-instance write serialization for revision conflict checks. Credentials
  stay server side. Database failures return a generic error.
- Local mode still supports 20 MB files and local Ollama chat. Hosted AI is
  disabled because a Vercel worker cannot access Ollama on your PC. Built-in
  Norbert commands, local browser read-aloud and review tools still work.
- The hosted app is not a complete security audit or scalable production design.
  Restrict it to your intended users; assess provider credentials, backup and
  retention settings, privacy requirements, malicious document processing and
  quotas before using real confidential manuscripts.

The tests run against SQLite and, optionally on supported Linux environments,
a temporary real PostgreSQL cluster (pip install pgserver==0.1.4). They verify
private access, saved revisions, imports, exports, two-page proof, secure
cookies, and persistence across application instances. The real Vercel/Supabase
account deployment is not performed by these tests.
