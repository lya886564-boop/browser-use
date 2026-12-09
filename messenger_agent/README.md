# Messenger bridge for browser-use + Gemini

Send a task to a Facebook Page in Messenger; the bridge runs it as a
browser-use agent task (Gemini) in a real browser and sends the result back.

## How it works

```
Messenger user → Facebook Page → webhook POST /webhook/messenger
    → Agent(task, llm=ChatGoogle(...), browser=Browser('chromium'))
    → result.final_result() → Graph API Send → Messenger user
```

One task runs at a time; a second message while one is running gets a
"busy" reply. Only text messages are answered (max 1900 chars per reply).
After the task finishes, a screenshot of the final page is sent as an image.
A live page at GET /live shows the latest screenshot and task status,
refreshing every 5 seconds.

## Environment variables

```env
GEMINI_API_KEY=...            # required (or GOOGLE_API_KEY)
GEMINI_MODEL=gemini-2.5-flash # optional
MESSENGER_VERIFY_TOKEN=...    # required, random string you choose
MESSENGER_PAGE_ACCESS_TOKEN=... # required, from the Meta app
MESSENGER_APP_SECRET=...      # optional, enables signature checks
AGENT_TIMEOUT=600             # optional, max seconds per task
AGENT_MAX_STEPS=60            # optional, max agent steps
```

Never commit real secrets; set them in your hosting environment.

## Run locally

```bash
pip install -e .
pip install -r messenger_agent/requirements.txt
playwright install chromium
uvicorn messenger_agent.app:app --host 0.0.0.0 --port 8080
```

## Run with Docker

```bash
docker build -f messenger_agent/Dockerfile -t browser-use-messenger .
docker run -p 8080:8080 --env-file .env browser-use-messenger
```

The image is large (Chromium + browser-use) and needs real RAM:
give it at least 2 GB, otherwise Chromium will crash. A 256 MB
micro instance is not enough.

## Link it to Messenger (Meta app)

1. Create a Facebook Page (or use one you own). The bot lives on the Page.
2. At developers.facebook.com create an app, add the Messenger product.
3. In Messenger → Settings generate a Page Access Token for the Page and
   put it in `MESSENGER_PAGE_ACCESS_TOKEN`.
4. In the same place add the webhook:
   - Callback URL: `https://YOUR-SERVICE-URL/webhook/messenger`
   - Verify Token: the same value as `MESSENGER_VERIFY_TOKEN`.
   - Verify and save, then enable the `messages` and
     `messaging_postbacks` subscriptions and subscribe the Page.
5. Message the Page from Messenger and give it a task, e.g.
   "Find the cheapest flight from Khartoum to Cairo next Friday".

Notes: until the Meta app passes App Review, it only replies to users
with a role on the app (admin/developer/tester) — test from the Page
admin's own account. The webhook itself is protected by the verify
token and (when set) the app-secret signature.
