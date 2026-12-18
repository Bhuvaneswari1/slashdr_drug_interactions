# Prescription interaction checker

This starter checks every unordered pair of distinct recognized active ingredients. DDInter supplies the severity. Major matches appear as red flags, with the ingredient names and a DDInter source link. The panel reports unrecognized or ambiguous inputs and service failures.

## Choose login credentials

When you start the server, enter a username and password in the terminal. Password entry is hidden. Open the printed URL and use the same credentials in the browser sign-in prompt. The page and interaction API both require authentication. For unattended startup, set `APP_USERNAME` and `APP_PASSWORD` as environment variables.

## Preview

Run `python3 server.py --demo` from this directory. Open the printed URL and enter Demo ingredient A and Demo ingredient B in separate rows to see a fictional Major alert.

## Check a multi-medication prescription

Use **Add medication** to create a row for each prescribed product. Use **Remove** to delete a row. List each active ingredient in a combination product on its own line in the same row. Click **Ask** to compare every unordered pair of distinct recognized ingredients across all rows, including pairs within a single combination product. Up to 200 ingredient entries can be submitted at once. Expand **All submitted pairs** to see each pair and its outcome. Unrecognized or ambiguous ingredients remain in the report with their pairs marked unchecked. The dataset records two-drug interactions. Combined effects involving three or more ingredients require separate review. The diagnosis field is for manual review.

## Reuse recent searches

Click **Ask** to remember the entered diagnosis and individual medication ingredients for the current browser tab. Type the beginning of a saved entry and select a suggestion below the box. In a multiline medication box, the suggestion replaces the current line. History survives a refresh and stays in the browser tab. Use non-identifying example diagnoses in demos.

## Run the bundled test prescriptions

Run `python3 server.py --test-data` from this directory. See the [test dataset guide](test-data/README.md) and [nine API test cases with expected results](test-data/test-cases.json). The CSV fixtures contain fictional ingredients and ratings for software testing only.

## Load DDInter data

```bash
python3 download_ddinter.py ddinter-data
python3 server.py --data ddinter-data
```

The downloader retrieves and validates the eight official CSVs. You can also download them manually as described below. The diagnosis field provides context for manual review. The public CSV exports cover drug–drug interactions. To review diagnosis-related risks, use [DDInter’s drug–disease interaction browser](https://ddinter2.scbdd.com/server/other_interaction/). The checker keeps the diagnosis in the browser and sends only ingredient names or IDs to the local server.


1. Download all eight drug–drug interaction CSV exports from the [DDInter download page](https://ddinter2.scbdd.com/download/) into a single directory. Keep the original filenames.
2. Run `python3 server.py --data /path/to/csv-directory` and open the printed URL.
3. Enter one generic active ingredient or DDInter ID per line. Use the prescribing app's medication catalog to map brand names and split combination products into ingredients.

DDInter publishes the data under CC BY-NC-SA 4.0. Obtain suitable rights for commercial use and have clinicians validate medication mapping, coverage, and alert behavior before clinical rollout. DDInter documents limitations in its coverage and accuracy. [DDInter terms](https://ddinter2.scbdd.com/terms/)

If the button is disabled and the page says the checker is unavailable, open the local URL printed by the server. Keep the terminal running while you use the page.

## Embed in the prescribing app

Serve `widget/ddi.js` and `widget/ddi.css` as app assets, include the stylesheet, and initialize one panel per prescription editor. Put the check behind the app's authenticated backend in production. The included Python server is for local development.

```js
import { createInteractionPanel } from "./ddi.js";

const checkPrescription = createInteractionPanel(
  document.querySelector("#interaction-results")
);

// Pass the complete current draft on medication changes and recheck before signing.
const result = await checkPrescription(activeIngredientNamesOrDDInterIds);
```

The default endpoint is `POST /api/interactions`. Send JSON with an `ingredients` array containing 1–200 active ingredient names or DDInter IDs. Name lookup ignores case and surrounding spaces. Use IDs to disambiguate. The result includes the number of pairs checked, alerts, unresolved entries, source URL, and a SHA-256 dataset fingerprint. A conflicting severity is displayed at the highest recorded level and the panel shows the other recorded levels.

At signing, await the result for the latest draft. Surface `partial` and `unavailable` to the prescriber for manual review. If the response has `insufficient` status, fewer than two distinct recognized ingredients were available to compare. A zero-alert response means the imported dataset contains no reported interaction for the checked pairs. The check covers ingredients supplied by the app, so include reconciled active medications when the signing workflow should cover existing therapy as well.


## Clinic prescription JSON API

POST a clinic prescription object to `/api/prescription` using the existing
HTTP Basic authentication and `Content-Type: application/json`. Only the
`medicines` array, with each product's `name` and `generic`, is required for
the lookup. The generic field can contain multiple ingredients separated by
a plus sign or newline, and common trailing dosage units are removed. The
server checks all distinct ingredient pairs, including ingredients in one product.

The response has exactly `status`, `message`, `link`, and `data`.
Each item in `data` corresponds to one input medicine in the original order.
A pair with an alert is associated with every affected medicine. An unchecked
pair is associated with each affected medicine too. Codes are:

- 0 — no rated interaction among checked pairs (review the message for coverage gaps or unknown severity)
- 1 — minor
- 2 — moderate
- 3 — major

The overall status is the highest rated interaction across products. The messages retain coverage gaps, unknown severity and duplicate-ingredient findings for review. On API errors, the HTTP error status and message indicate the failure.
The link points to the source review for 2–5 resolved drugs, or to the
DDInter home page for other counts. The CSVs cover drug–drug interactions.
Diagnosis and allergy require separate review. The API ignores patient
identifiers and does not store the input payload.

In the web app, expand **Check prescription JSON**, paste an example payload,
and click **Check JSON**. The UI displays the detailed pair report and the
response JSON. The browser sends only the product names and generic fields;
it uses the optional diagnoses locally for manual review. API clients can
also call `/api/prescription?details=1` to receive both the response and
the full pair audit in a JSON object.


## Fetch an appointment from Slashdr

Set these server environment variables (in Render, use the Environment page):

- `CLINIC_API_TOKEN` — value of the clinic API's `token` header
- `CLINIC_API_AUTHORIZATION` — exact value of its `Authorization` header

The app sends a POST to the configured Slashdr prescription endpoint
with `{"appointment_id":"1327775"}`. The clinic credentials are server-side.
The source response may be a prescription object or a `data` object/single-item
array containing one prescription. The integration extracts only the medication
products and known diagnosis for the assistant.

In the browser, enter an appointment ID and click **Fetch & check**.
The known diagnosis and product rows are populated automatically, with one
active ingredient per line. Results include all pair outcomes and the JSON
response. Imported prescriptions are excluded from browser search history.

Programmatic callers can POST the appointment ID to `/api/appointment` using
the assistant's existing HTTP Basic authentication. The response is the same
four-field status envelope documented above. Add `?details=1` to retrieve
the normalized products, known diagnosis, and pair-by-pair report too.



## Appointment check logs

For each authenticated appointment lookup whose JSON body is parsed, the
server emits a structured JSON log line to stdout. Search Render's service
Logs for `"event":"appointment_check"` to view checks or
`"appointment_id":"1327775"` to find one appointment. The event includes
the timestamp, duration, outcome, HTTP status, overall severity status,
medication and pair counts, unresolved and duplicate counts, and the DDInter
dataset fingerprint for successful checks. The server logs only aggregate
check metadata and the appointment ID, without recording the diagnosis,
medicine names, patient demographics or API credentials.

Select the relevant time range in the Render log explorer. Repeated checks
produce separate entries. Count distinct appointment IDs in completed
events to measure unique appointment usage within available log retention.
Logs generated before this change contain no appointment ID.

or Drug interaction use:
https://slashdr-drug-interactions.onrender.com/
App_Username: review-slashdr
App_password: review-slashdr-password