# Waitlist page

A static sign-up page for the invite-only test: plain HTML, CSS, and JS, with no build step,
cookies, analytics, or tracking scripts. Cost: $0 (GitHub Pages plus a Google Form you own).
The page names no product and no person; set `PRODUCT_LABEL` in `config.js` if that changes.

It collects only: email, city or metro area, state or province, country, up to five interests (plus
an optional "anything else"), where the visitor came from, and two confirmations (18 or older;
OK to email). Edit `privacy.html` before going live; it's a plain-language draft, not legal advice.

## 1. Connect a Google Form (stores sign-ups in your own Sheet)

1. In Google Forms, create a form with these questions (titles can be anything):

   | Question | Type |
   |---|---|
   | Email | Short answer |
   | City | Short answer |
   | Region | Short answer |
   | Country | Short answer |
   | Interests | Checkboxes, with exactly these options: Music, Live shows, Books, Film and TV, Food and cooking, Outdoors, Fitness, Sports, Travel, Art and design, Games, Tech, Faith and spirituality, Volunteering, Pets, Nightlife |
   | Interests other | Short answer |
   | Source | Short answer |
   | Adult | Short answer |
   | Consent | Short answer |

   Leave every question optional in Google Forms; the page does the validation. In
   **Responses**, link the form to a new Google Sheet.
2. Get the IDs: in the form's **⋮ menu → Get pre-filled link**, type any text in each field,
   then **Get link**. The link contains `entry.123456789=...` for each question, in order.
3. In `config.js`:
   - set `FORM_ACTION` to the form's URL with `viewform` replaced by `formResponse`
     (`https://docs.google.com/forms/d/e/<id>/formResponse`);
   - paste each `entry.NNNN` into `FIELDS`.
4. Open the page, submit a test entry, and check that it appears in the Sheet. Delete the test row.

Until `FORM_ACTION` is set, the page shows a yellow "Preview mode" banner and sends nothing.

## 2. Publish on GitHub Pages (free)

Free GitHub accounts can publish Pages only from **public** repositories. The main project repo
is private, so publish this folder from a separate public repo:

1. Create a new public repository (for example `voice-line-waitlist`).
2. Copy the contents of `site/` (not the folder itself) into it and push.
3. **Settings → Pages → Build and deployment → Deploy from a branch → `main` / root.**
4. The page appears at `https://<your-user>.github.io/<repo>/` within a minute or two.

The page carries `noindex`, so search engines won't list it; people arrive through your links.

## 3. Links for each place you post (the funnel)

Add `?src=` so the Sheet shows where each sign-up came from:

| Where | Link ending |
|---|---|
| Facebook | `?src=fb` |
| LinkedIn | `?src=linkedin` |
| X | `?src=x` |
| Instagram (bio or story link) | `?src=ig` |
| A friend passing it on | `?src=friend` |

Unknown values are recorded as `other`; no `src` is recorded as `direct`.

**Separating people:** in the Sheet, filter or sort by Country, Region, and City to group by area,
and by Interests to find shared interests. Turn on **Data → Create a filter** for quick views.

## Check it locally

`tools/e2e/waitlist-check.mjs` opens the page in headless Chrome. It checks validation, the
five-interest limit, the preview banner, `?src=` capture, and exactly what a live form would
send (against a fake form address that's intercepted, so nothing leaves the machine).
