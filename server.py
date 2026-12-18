"""Local development server for the DDInter prescription checker."""
import argparse
from base64 import b64decode
from binascii import Error as Base64Error
import csv
from collections import Counter, defaultdict
from datetime import datetime, timezone
from functools import partial
from getpass import getpass
from hashlib import sha256
from hmac import compare_digest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from itertools import combinations
import json
import os
from pathlib import Path
import re
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

SOURCE = "https://ddinter2.scbdd.com/"
CLINIC_URL = "https://api30.slashdr.com//medinteractiontest"
CATEGORIES = "ABDHLPRV"
COLUMNS = {"DDInterID_A", "Drug_A", "DDInterID_B", "Drug_B", "Level"}
PRIORITY = {"Major": 0, "Moderate": 1, "Minor": 2, "Unknown": 3}


class Checker:
    def __init__(self, folder):
        self.drugs = {}
        self.names = {}
        self.pairs = {}
        digest = sha256()
        for code in CATEGORIES:
            path = folder / f"ddinter_downloads_code_{code}.csv"
            digest.update(sha256(path.read_bytes()).digest())
            with path.open(encoding="utf-8-sig", newline="") as file:
                rows = csv.DictReader(file)
                if not COLUMNS.issubset(rows.fieldnames or []):
                    raise ValueError(f"Unexpected columns in {path.name}")
                count = 0
                for row in rows:
                    ids = []
                    for side in ("A", "B"):
                        drug_id = row[f"DDInterID_{side}"].strip()
                        name = row[f"Drug_{side}"].strip()
                        if not re.fullmatch(r"DDInter[0-9]+", drug_id) or not name:
                            raise ValueError(f"Invalid ingredient in {path.name}, line {rows.line_num}")
                        self.drugs.setdefault(drug_id, name)
                        self.names.setdefault(name.casefold(), set()).add(drug_id)
                        ids.append(drug_id)
                    level = row["Level"].strip().capitalize()
                    level = level if level in PRIORITY else "Unknown"
                    self.pairs.setdefault(tuple(sorted(ids)), set()).add(level)
                    count += 1
                if not count:
                    raise ValueError(f"No interaction rows in {path.name}")
        self.version = digest.hexdigest()

    @classmethod
    def demo(cls):
        checker = cls.__new__(cls)
        checker.drugs = {"DDInter1": "Demo ingredient A", "DDInter2": "Demo ingredient B",
                         "DDInter3": "Demo ingredient C"}
        checker.names = {name.casefold(): {drug_id} for drug_id, name in checker.drugs.items()}
        checker.pairs = {("DDInter1", "DDInter2"): {"Major"}}
        checker.version = "synthetic-demo"
        return checker

    def resolve(self, ingredient):
        return {ingredient} if ingredient in self.drugs else self.names.get(ingredient.casefold(), set())

    def check(self, ingredients):
        resolved = defaultdict(list)
        unresolved = {}
        for item in ingredients:
            matches = self.resolve(item)
            if len(matches) == 1:
                resolved[next(iter(matches))].append(item)
            else:
                unresolved.setdefault(item.casefold(), {"input": item, "reason": "ambiguous" if matches else "unrecognized"})
        alerts = []
        pair_results = []
        entries = [(drug_id, self.drugs[drug_id]) for drug_id in sorted(resolved)]
        entries.extend((None, item["input"]) for item in unresolved.values())
        for (first_id, first_name), (second_id, second_name) in combinations(entries, 2):
            pair = (first_id, second_id)
            names = [first_name, second_name]
            if first_id is None or second_id is None:
                pair_results.append({"ingredients": names, "status": "unchecked"})
                continue
            levels = sorted(self.pairs.get(pair, ()), key=PRIORITY.get)
            if levels:
                pair_results.append({"ingredients": names, "status": "record", "severity": levels[0]})
                alerts.append({
                    "severity": levels[0],
                    "sourceLevels": levels,
                    "drugs": [{"id": drug_id, "name": self.drugs[drug_id]} for drug_id in pair],
                })
            else:
                pair_results.append({"ingredients": names, "status": "no_record"})
        pairs_checked = len(resolved) * (len(resolved) - 1) // 2
        alerts.sort(key=lambda alert: PRIORITY[alert["severity"]])
        return {
            "status": "partial" if unresolved else "checked" if pairs_checked else "insufficient",
            "pairsChecked": pairs_checked,
            "pairResults": pair_results,
            "resolvedDrugIds": sorted(resolved),
            "duplicates": [
                {"name": self.drugs[drug_id], "count": len(inputs), "inputs": inputs}
                for drug_id, inputs in resolved.items() if len(inputs) > 1
            ],
            "alerts": alerts,
            "unresolved": list(unresolved.values()),
            "datasetFingerprint": self.version,
            "source": None if self.version == "synthetic-demo" else SOURCE,
        }


# Integration status codes: 0 means no rated interaction; 1–3 are rated severities.
STATUS_CODES = {"Minor": 1, "Moderate": 2, "Major": 3}
DOSE_SUFFIX = re.compile(
    r"\s*\d+(?:[.,]\d+)?\s*(?:mcg|µg|μg|mg|g|ml|iu|units?|%)"
    r"(?:\s*/\s*(?:\d+(?:[.,]\d+)?\s*)?(?:ml|g|dose))?\s*$", re.IGNORECASE
)


def check_payload(checker, payload):
    medicines = payload.get("medicines") if isinstance(payload, dict) else None
    if not isinstance(medicines, list) or not 1 <= len(medicines) <= 200:
        raise ValueError("Send a medicines array containing 1–200 products.")
    products = []
    for medicine in medicines:
        if not isinstance(medicine, dict):
            raise ValueError("Each medicine must be an object.")
        name = medicine.get("name")
        generic = medicine.get("generic")
        if not isinstance(name, str) or not name.strip() or len(name) > 200:
            raise ValueError("Each medicine requires a name (up to 200 characters).")
        if not isinstance(generic, str) or not generic.strip():
            raise ValueError("Each medicine requires its generic active ingredients.")
        ingredients = [DOSE_SUFFIX.sub("", part.strip()).strip()
                       for part in re.split(r"[+\n]", generic)]
        if any(not 1 <= len(item) <= 200 for item in ingredients):
            raise ValueError("Each generic ingredient must contain 1–200 characters.")
        products.append({"name": name.strip(), "ingredients": ingredients})
    ingredients = [item for product in products for item in product["ingredients"]]
    if len(ingredients) > 200:
        raise ValueError("Send at most 200 total active ingredient entries.")
    details = checker.check(ingredients)
    # Use the same canonical names as the pair report when assigning results to product rows.
    rows = []
    for product in products:
        names = set()
        for ingredient in product["ingredients"]:
            matches = checker.resolve(ingredient)
            names.add(checker.drugs[next(iter(matches))] if len(matches) == 1 else ingredient)
        normalized_names = {name.casefold() for name in names}
        relevant = [pair for pair in details["pairResults"]
                    if normalized_names.intersection(name.casefold() for name in pair["ingredients"])]
        messages = []
        codes = []
        for pair in relevant:
            if pair["status"] == "record":
                if pair["severity"] in STATUS_CODES:
                    codes.append(STATUS_CODES[pair["severity"]])
                messages.append(f'{pair["severity"]}: {" + ".join(pair["ingredients"])}')
        unmatched = [item for item in details["unresolved"]
                     if item["input"].casefold() in normalized_names]
        if unmatched:
            messages.append("DDInter reference coverage: " + ", ".join(f'{item["input"]} ({item["reason"]})' for item in unmatched))
        duplicates = [item["name"] for item in details["duplicates"] if item["name"] in names]
        if duplicates:
            messages.append("Duplicate ingredient: " + ", ".join(duplicates))
        if not relevant or details["status"] == "insufficient":
            messages.append("Insufficient distinct recognized ingredients for a complete check.")
        checked = sum(pair["status"] != "unchecked" for pair in relevant)
        no_record = sum(pair["status"] == "no_record" for pair in relevant)
        summary = (
            f'{product["name"]} — Components: {", ".join(product["ingredients"])}; '
            f'{checked} of {len(relevant)} associated pairs checked'
        )
        if no_record:
            summary += f"; {no_record} checked pairs had no matching dataset record"
        if messages:
            summary += "; " + "; ".join(messages)
        rows.append({"message": summary, "status": max(codes, default=0)})
    unchecked = len(details["pairResults"]) - details["pairsChecked"]
    message = f'{details["pairsChecked"]} of {len(details["pairResults"])} distinct ingredient pairs checked'
    if unchecked or details["unresolved"]:
        missing = ", ".join(f'{item["input"]} ({item["reason"]})' for item in details["unresolved"])
        if missing:
            message += f"; DDInter reference coverage: {missing} requires review"
    if any(alert["severity"] == "Unknown" for alert in details["alerts"]):
        message += "; records with unknown severity require review"
    if details["duplicates"]:
        message += "; duplicate ingredients require review"
    if details["status"] == "insufficient":
        message += "; insufficient distinct recognized ingredients"
    message += ". Diagnosis and allergies require separate review."
    if not details["source"]:
        message += " Fictional demo dataset."
    ids = details["resolvedDrugIds"]
    link = ""
    if details["source"]:
        link = SOURCE
        if 2 <= len(ids) <= 5:
            link += "checker/result/" + "-".join(ids) + "/"
    response = {"status": max(row["status"] for row in rows), "message": message,
                "link": link, "data": rows}
    return {"response": response, "details": details, "products": products}


class ClinicUnavailable(Exception):
    pass


class NoClinicRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_appointment(appointment_id):
    if not isinstance(appointment_id, (str, int)) or isinstance(appointment_id, bool):
        raise ValueError("Enter a numeric appointment ID.")
    appointment_id = str(appointment_id).strip()
    if not re.fullmatch(r"[0-9]{1,20}", appointment_id):
        raise ValueError("Enter a numeric appointment ID.")
    token = os.getenv("CLINIC_API_TOKEN")
    authorization = os.getenv("CLINIC_API_AUTHORIZATION")
    if not token or not authorization:
        raise ClinicUnavailable("Set CLINIC_API_TOKEN and CLINIC_API_AUTHORIZATION in the server environment, then restart the service.")
    request = Request(
        CLINIC_URL,
        data=json.dumps({"appointment_id": appointment_id}).encode("utf-8"),
        headers={"token": token, "Authorization": authorization, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with build_opener(NoClinicRedirect()).open(request, timeout=25) as response:
            body = response.read(1024 * 1024 + 1)
        if len(body) > 1024 * 1024:
            raise ClinicUnavailable("Clinic prescription response exceeded the supported size.")
        payload = json.loads(body)
    except HTTPError as exc:
        if exc.code in (401, 403):
            message = f"Clinic API rejected authentication (HTTP {exc.code}). Check both clinic API header values."
        elif 300 <= exc.code < 400:
            message = f"Clinic API returned a redirect (HTTP {exc.code}). Check the configured clinic endpoint."
        else:
            message = f"Clinic API returned HTTP {exc.code}. Check the appointment ID and service availability."
        raise ClinicUnavailable(message) from exc
    except (OSError, URLError) as exc:
        raise ClinicUnavailable("Unable to connect to the clinic API. Check network access and service availability.") from exc
    except ValueError as exc:
        raise ClinicUnavailable("Clinic API returned an invalid JSON response.") from exc

    if isinstance(payload, dict) and "medicines" not in payload:
        payload = payload.get("data")
    if isinstance(payload, list) and len(payload) == 1:
        payload = payload[0]
    if not isinstance(payload, dict) or not isinstance(payload.get("medicines"), list):
        raise ClinicUnavailable("The clinic API did not return a prescription with medicines.")
    returned_id = payload.get("appointment_id")
    if returned_id is not None and str(returned_id) != appointment_id:
        raise ClinicUnavailable("The clinic API returned a different appointment.")
    known = payload.get("known_diagnosis") or ""
    if not isinstance(known, str):
        raise ClinicUnavailable("The clinic API returned an invalid known diagnosis.")
    return {"medicines": payload["medicines"], "known_diagnosis": known}


def log_appointment_check(appointment_id, started, http_status, outcome, result=None):
    # Keep identifiers and aggregate outcomes only; never log prescriptions or credentials.
    valid_id = str(appointment_id) if isinstance(appointment_id, (int, str)) else ""
    valid_id = valid_id.strip()
    entry = {
        "event": "appointment_check",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": "info" if http_status == 200 else "warning",
        "appointment_id": valid_id if re.fullmatch(r"[0-9]{1,20}", valid_id) else None,
        "http_status": http_status,
        "outcome": outcome,
        "duration_ms": round((monotonic() - started) * 1000),
    }
    if result is not None:
        details = result["details"]
        counts = Counter(alert["severity"] for alert in details["alerts"])
        entry.update({
            "status": result["response"]["status"],
            "medicines": len(result["products"]),
            "pairs_checked": details["pairsChecked"],
            "pairs_unchecked": len(details["pairResults"]) - details["pairsChecked"],
            "major": counts["Major"],
            "moderate": counts["Moderate"],
            "minor": counts["Minor"],
            "unknown": counts["Unknown"],
            "unresolved": len(details["unresolved"]),
            "duplicates": len(details["duplicates"]),
            "dataset_fingerprint": details["datasetFingerprint"],
        })
    print(json.dumps(entry, separators=(",", ":")), flush=True)


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript"}
    checker = None
    credentials = None

    def parse_request(self):
        if not super().parse_request():
            return False
        scheme, _, value = self.headers.get("Authorization", "").partition(" ")
        if scheme.lower() == "basic" and self.credentials:
            try:
                supplied = b64decode(value, validate=True)
            except (ValueError, Base64Error):
                supplied = b""
            if compare_digest(supplied, self.credentials):
                return True
        self.close_connection = True
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Prescription checker", charset="UTF-8"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    def do_POST(self):
        if self.path not in ("/api/interactions", "/api/prescription", "/api/prescription?details=1", "/api/appointment", "/api/appointment?details=1"):
            self.respond(404, {"error": "Unknown endpoint."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 256 * 1024:
                raise ValueError()
            payload = json.loads(self.rfile.read(size))
            if self.path.startswith("/api/appointment"):
                started = monotonic()
                appointment_id = payload.get("appointment_id") if isinstance(payload, dict) else None
                try:
                    if not isinstance(payload, dict):
                        raise ValueError("Send an appointment_id.")
                    prescription = fetch_appointment(appointment_id)
                except ValueError as exc:
                    log_appointment_check(appointment_id, started, 400, "invalid_appointment_id")
                    self.respond(400, {"status": 0, "message": str(exc), "link": "", "data": []})
                    return
                except ClinicUnavailable as exc:
                    log_appointment_check(appointment_id, started, 502, "clinic_lookup_failed")
                    self.respond(502, {"status": 0, "message": str(exc), "link": "", "data": []})
                    return
                try:
                    result = check_payload(self.checker, prescription)
                except ValueError:
                    log_appointment_check(appointment_id, started, 502, "invalid_clinic_prescription")
                    self.respond(502, {"status": 0, "message": "The clinic prescription has missing or invalid medicine details.", "link": "", "data": []})
                    return
                result["knownDiagnosis"] = prescription["known_diagnosis"]
                log_appointment_check(appointment_id, started, 200, "completed", result)
                self.respond(200, result if self.path.endswith("?details=1") else result["response"])
                return
            if self.path.startswith("/api/prescription"):
                try:
                    result = check_payload(self.checker, payload)
                except ValueError as exc:
                    self.respond(400, {"status": 0, "message": str(exc), "link": "", "data": []})
                    return
                self.respond(200, result if self.path.endswith("?details=1") else result["response"])
                return
            items = payload.get("ingredients") if isinstance(payload, dict) else None
            if not isinstance(items, list) or not 1 <= len(items) <= 200 or any(
                not isinstance(item, str) or not 1 <= len(item.strip()) <= 200 for item in items
            ):
                raise ValueError()
        except (ValueError, RecursionError):
            self.respond(400, {"error": "Send 1–200 ingredient names or DDInter IDs."})
            return
        self.respond(200, self.checker.check([item.strip() for item in items]))

    def respond(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--data", type=Path)
    mode.add_argument("--demo", action="store_true")
    mode.add_argument("--test-data", action="store_true", help="Load bundled synthetic CSVs.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=os.getenv("PORT", "8000"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    if args.host == "0.0.0.0" and not (os.getenv("APP_USERNAME") and os.getenv("APP_PASSWORD")):
        parser.exit(1, "Set APP_USERNAME and APP_PASSWORD before starting a hosted service.\n")
    try:
        username = os.getenv("APP_USERNAME") or input("Username: ").strip()
        password = os.getenv("APP_PASSWORD") or getpass("Password: ")
    except (EOFError, KeyboardInterrupt):
        parser.exit(1, "\nSet APP_USERNAME and APP_PASSWORD or enter credentials in a terminal.\n")
    if not username or ":" in username or not password:
        parser.exit(1, "Enter a nonempty username without a colon and a nonempty password.\n")
    Handler.credentials = f"{username}:{password}".encode("utf-8")
    data = root / "test-data" / "csv" if args.test_data else args.data
    try:
        Handler.checker = Checker.demo() if args.demo else Checker(data)
        if args.test_data:
            Handler.checker.version = "synthetic-demo"
    except (OSError, ValueError, AttributeError) as exc:
        parser.exit(1, f"DDInter data could not be loaded: {exc}\n")
    handler = partial(Handler, directory=root / "widget")
    print(f"Listening on {args.host}:{args.port}", flush=True)
    if args.host == "127.0.0.1":
        print(f"Open http://127.0.0.1:{args.port}/", flush=True)
    with ThreadingHTTPServer((args.host, args.port), handler) as server:
        server.serve_forever()
