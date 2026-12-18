export function createInteractionPanel(container, endpoint = "/api/interactions") {
  container.setAttribute("aria-live", "polite");
  let currentRequest;

  function line(tag, message, style) {
    const element = document.createElement(tag);
    element.textContent = message;
    if (style) element.className = style;
    container.append(element);
  }

  async function checkPrescription(ingredients, diagnosis = "", prescription = null) {
    currentRequest?.abort();
    const request = new AbortController();
    currentRequest = request;
    container.replaceChildren();
    if (!prescription && !ingredients.length) {
      line("p", "Add medications to check the prescription.");
      return { status: "insufficient" };
    }
    if (!prescription && (ingredients.length > 200 || ingredients.some(value => value.trim().length > 200))) {
      line("p", "Enter up to 200 ingredient entries, with up to 200 characters per entry.", "ddi ddi-unknown");
      return { status: "invalid" };
    }
    const appointment = prescription && Object.hasOwn(prescription, "appointment_id");
    line("p", appointment ? "Fetching appointment and checking interactions…" : "Checking prescription…");
    try {
      const response = await fetch(appointment ? "/api/appointment?details=1" : prescription ? "/api/prescription?details=1" : endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(prescription || { ingredients }),
        signal: request.signal,
      });
      const body = await response.json();
      if (request !== currentRequest) return { status: "superseded" };
      if (!response.ok) {
        container.replaceChildren();
        const message = body.message || body.error || "Interaction check failed.";
        line("p", message, "ddi ddi-unknown");
        return { status: "invalid", message };
      }
      const result = prescription ? body.details : body;
      if (request !== currentRequest) return { status: "superseded" };
      container.replaceChildren();
      if (!result.source) {
        line("p", "Demo results use fictional ingredients and interaction ratings.", "ddi ddi-unknown");
      }
      line("h2", "Drug–drug interaction results");
      const bySeverity = { Major: [], Moderate: [], Minor: [], Unknown: [] };
      for (const alert of result.alerts) bySeverity[alert.severity].push(alert);

      if (result.pairsChecked) {
        const counts = Object.entries(bySeverity)
          .map(([severity, alerts]) => `${alerts.length} ${severity.toLowerCase()}`)
          .join(" · ");
        line("p", `${result.pairsChecked} ingredient pairs checked · ${counts}`);
      }

      for (const severity of ["Major", "Moderate", "Minor"]) {
        for (const alert of bySeverity[severity]) {
          const names = alert.drugs.map(drug => drug.name).join(" + ");
          line("p", `${severity} interaction · ${names}`, `ddi ddi-${severity.toLowerCase()}`);
          if (alert.sourceLevels.length > 1) {
            line("p", `The dataset has differing ratings (${alert.sourceLevels.join(", ")}). Review the source.`);
          }
        }
      }

      const unknown = bySeverity.Unknown;
      if (unknown.length) {
        const details = document.createElement("details");
        details.className = "ddi ddi-unknown";
        const summary = document.createElement("summary");
        summary.textContent = `Unknown severity (${unknown.length})`;
        const explanation = document.createElement("p");
        explanation.textContent = "The dataset has records for these pairs with no assigned severity.";
        const list = document.createElement("ul");
        for (const alert of unknown) {
          const item = document.createElement("li");
          item.textContent = alert.drugs.map(drug => drug.name).join(" + ");
          list.append(item);
        }
        details.append(summary, explanation, list);
        container.append(details);
      }
      if (result.unresolved.length) {
        const names = result.unresolved.map(item => `${item.input} (${item.reason})`).join(", ");
        line("p", `Incomplete check. Confirm active ingredients for ${names}.`, "ddi ddi-unknown");
      }
      if (!result.pairsChecked) {
        line("p", "0 ingredient pairs checked. At least two distinct recognized ingredients are required.");
      } else if (!result.alerts.length) {
        line("p", "The dataset returned no records for the checked pairs. Other interactions may exist.");
      }
      const pairs = result.pairResults ?? [];
      if (pairs.length) {
        const unchecked = pairs.length - result.pairsChecked;
        const audit = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = `All ${pairs.length} submitted pairs · ${result.pairsChecked} checked · ${unchecked} unchecked`;
        audit.append(summary);
        audit.addEventListener("toggle", () => {
          if (!audit.open || audit.children.length > 1) return;
          const list = document.createElement("ul");
          for (const pair of pairs) {
            const entry = document.createElement("li");
            const status = pair.status === "record" ? pair.severity
              : pair.status === "no_record" ? "No dataset record"
                : "Unchecked (ingredient unresolved)";
            entry.textContent = `${pair.ingredients.join(" + ")} · ${status}`;
            list.append(entry);
          }
          audit.append(list);
        });
        container.append(audit);
      }
      const source = document.createElement("a");
      source.target = "_blank";
      source.rel = "noopener noreferrer";
      source.href = "https://ddinter2.scbdd.com/";
      source.textContent = "Review in DDInter 2.0";
      if (result.source) {
        const ids = result.resolvedDrugIds;
        if (ids?.length >= 2 && ids.length <= 5) {
          source.href = `https://ddinter2.scbdd.com/checker/result/${ids.map(encodeURIComponent).join("-")}/`;
          source.textContent = "Review interactions and clinical details in DDInter 2.0";
        }
        container.append(source);
      }
      if (diagnosis) {
        line("h2", "Diagnosis review");
        line("p", diagnosis);
        line("p", "Drug–diagnosis interactions were not checked. The imported CSVs cover drug–drug pairs. Review the diagnosis separately.", "ddi ddi-unknown");
        if (result.source) {
          const diseaseSource = document.createElement("a");
          diseaseSource.target = "_blank";
          diseaseSource.rel = "noopener noreferrer";
          diseaseSource.href = "https://ddinter2.scbdd.com/server/other_interaction/";
          diseaseSource.textContent = "Open DDInter’s drug–disease interaction browser";
          container.append(diseaseSource);
        }
      }
      if (prescription) {
        line("h2", "Prescription API response");
        line("pre", JSON.stringify(body.response, null, 2), "api-payload");
      }
      return appointment ? { ...result, clinicPrescription: { products: body.products, knownDiagnosis: body.knownDiagnosis } } : result;
    } catch {
      if (request !== currentRequest) return { status: "superseded" };
      container.replaceChildren();
      const message = appointment ? "Appointment lookup unavailable. Check that the latest server is running."
        : "Interaction check unavailable. Review the prescription manually.";
      line("p", message, "ddi ddi-unknown");
      return { status: "unavailable", message };
    }
  }

  checkPrescription.invalidate = () => {
    currentRequest?.abort();
    currentRequest = undefined;
  };
  return checkPrescription;
}
