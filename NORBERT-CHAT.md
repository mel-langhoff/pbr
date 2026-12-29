# Building Norbert's brain

PBR includes two separate assistants in one Norbert panel.

1. The built-in command router runs in the browser. It understands a set of
   safe, predictable manuscript tools and opens the correct review screen.
   No model, API key or internet connection is required.
2. Optional advisory AI goes to the Python server, which calls an Ollama
   model on the same machine. The model answers questions, but cannot change
   the book or call a tool.

## Try the built-in assistant first

Open the fictional practice book and type:

- Make one space after each chapter.
- Replace "Jules" with "Julian".
- Check grammar.
- Remove extra spaces.
- Read my book.
- How many chapters?

Norbert prepares a review or navigates to the right tool. Examine the result
and approve only the replacements you want.

## Connect a real model (optional)

Install Ollama separately if you do not already have it. On the computer
running the Python server, in Git Bash:

    ollama list

Choose an installed model; use its exact name in the following environment
variable. To download an example model if you want it and have sufficient
storage and memory:

    ollama pull qwen3:8b

If Ollama isn't already running, start it using `ollama serve` in a separate
terminal. Do not expose Ollama's API port to the internet. Stop PBR and restart
it from the project directory:

    source .venv/Scripts/activate
    export PBR_OLLAMA_MODEL=qwen3:8b
    python -m pbr serve

Use the exact name from `ollama list` if it differs. Refresh the PBR browser
page, open Norbert, and enable the optional AI checkbox. Type:

    AI: What makes a well-formatted novel manuscript?

The AI prefix explicitly asks the model instead of the built-in command
router. Unrecognized questions also use the model when enabled. The server
must have enough RAM and time for inference. The model can be slow; if the
request fails, check Ollama, the model name and available memory. To disable
AI on restart, unset PBR_OLLAMA_MODEL.

## Follow the request in the source

    browser app.js / features.js
      -> POST /api/norbert/chat (authenticated, CSRF checked)
      -> pbr/app.py (validates request and limits chat frequency)
      -> pbr/chat.py (system prompt + up to eight recent messages)
      -> Ollama on http://127.0.0.1:11434/api/chat
      -> answer rendered as plain text

Start with the SYSTEM prompt in chat.py and the route in app.py. The frontend
keeps a short list of messages in memory; resetting the session clears it.
No automatic manuscript, file, credentials, or private database context is
included. If an author types or pastes text in an AI question, that text is
sent to the configured server model. This is not a guarantee about logging
or retention outside PBR.

## Guardrails

The model cannot execute code or tools through this integration. Actions are
handled by separate deterministic application commands; the review desk shows
the source and proposed changes and requires the human to apply them.
Requests are authenticated, size-limited and rate-limited; the destination is
fixed to loopback and model output is rendered as text. The prompt says not
to claim changes or access it cannot perform, but model answers may still be
wrong. Keep it advisory. Do not send secrets or confidential passages unless
you have assessed the hosting and model's data handling.

## What should we build next?

Begin with test conversations and a small set of clear intents. To eventually
let a model suggest actions, use a strict allowlisted JSON schema (for example,
an operation name and a literal replacement, never arbitrary code). Validate
the schema and permission on the server, run the existing deterministic
proposal engine, then display explicit before/after approval. Never accept a
model's claims as evidence that an edit occurred.

For hosting, the AI would run on the server, not on the friend's computer.
A hosted Ollama deployment requires capable compute and private networking.
The app is still a local development release; production hosting, durable
storage, TLS, account management, concurrency and security testing remain
separate. The local API behavior has automated mock tests; actual model
inference has not been verified in this build.
