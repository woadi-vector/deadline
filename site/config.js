// Waitlist configuration. The ONLY file you need to edit to go live.
//
// Until FORM_ACTION is set, the page runs in PREVIEW MODE: it validates the form and shows the
// thank-you screen, but sends nothing anywhere (a banner says so).
//
// To store sign-ups in your own Google Sheet (free), see site/README.md:
//   1. Create a Google Form with the questions listed there.
//   2. Paste its "formResponse" URL into FORM_ACTION.
//   3. Paste each question's "entry.NNNN" ID into FIELDS.
window.WAITLIST_CONFIG = {
  // Shown in the page title and heading. Left neutral on purpose (no product name yet).
  PRODUCT_LABEL: "A late-night voice line",

  // e.g. "https://docs.google.com/forms/d/e/XXXXXXXX/formResponse"
  FORM_ACTION: "",

  // Google Form entry IDs, e.g. email: "entry.123456789"
  FIELDS: {
    email: "",
    city: "",
    region: "",
    country: "",
    interests: "", // checkbox question: each chosen interest is sent as its own value
    interests_other: "",
    source: "", // filled automatically from ?src= (fb, linkedin, x, instagram, friend...)
    adult: "", // "18 or older" confirmation
    consent: "", // agreed to be contacted about the test
  },
};
