# Prescription interaction checker test data

All names, IDs and ratings in this bundle are fictional and for software testing only. The CSV filenames and columns match the starter's DDInter importer. The fixtures intentionally repeat rows across files to test deduplication.

1. Extract the ZIP and open the `ddl-starter` folder.
2. From `ddl-starter`, run `python3 server.py --test-data`.
3. Open the printed URL and sign in. Enter **Test Alpha** and **Test Gamma** on separate lines in the first row, and **Test Beta** in the second row. Add a third row with **Test Delta** and click **Ask**. Expect six pairs checked and Major, Moderate and Minor alerts.
4. Remove the row containing **Test Delta**. Expect three pairs checked and the Major alert for **Test Alpha + Test Beta** to remain. Add a medication row with **Unmapped brand** and confirm the Major alert appears alongside an incomplete-check message.
5. For API testing, use HTTP Basic authentication with the username and password chosen at server startup. POST each `request` in `test-cases.json` to `/api/interactions` and compare against `expected`. Expected `drugIds` is the list of IDs from each alert's `drugs` array. The dataset fingerprint and source fields are omitted from expectations. The widget labels the bundled results as fictional.
