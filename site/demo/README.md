# Click-through demo (for judges)

A static simulation of two DeadLine phones: plain HTML, CSS and JS, with no build step, cookies,
analytics, microphone access, or network requests beyond its own files. Cost: $0 on GitHub Pages.

- `index.html`, `demo.js`, `demo.css`: the page. Screen text is copied from the app
  (`client/app/page.tsx`, `client/app/ReturnPanel.tsx`, `client/lib/returnMemory.ts`).
- `app.css`: a copy of `client/app/globals.css`. The visual redesign must update both.
- `audio/`: `cedar.wav`, `maple.wav` (the recordings) plus `*.heard.wav` and `*.heard.json` from
  the renderer. How to make them: `docs/DEMO-SCRIPTS.md` parts 1 and 2.

Until both `*.heard.json` files come from a real Deepgram render, the page shows a red
"PLACEHOLDER AUDIO ... Don't publish this build" banner on every step.

## Publish on GitHub Pages

The main repo's visibility stays as it is. Publish this folder from a separate public repo, so
judges see only the demo:
1. Create a public repository, for example `deadline-demo`.
2. Copy the **contents** of `site/demo/` (including `audio/`) into it and push.
3. **Settings → Pages → Build and deployment → Deploy from a branch → `main` / root.**
4. The page appears at `https://<your-user>.github.io/deadline-demo/` within a minute or two.

Keep it separate from the waitlist repo: the waitlist page deliberately names no product.

## Check it locally
```powershell
worker\.venv\Scripts\python.exe -m http.server 8770 --bind 127.0.0.1 --directory site\demo
# in another window:
$env:DEMO_BASE='http://127.0.0.1:8770/'; node tools\e2e\demo-page-check.mjs
```
The check walks all steps at desktop and phone width, presses play, and fails on page errors, any
request that leaves the page's origin, or horizontal overflow. Set `DEMO_EXPECT_PLACEHOLDER=1`
while the audio is still a placeholder.
