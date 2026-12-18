import { createInteractionPanel } from "./ddi.js?v=appointment-reset";

const form = document.querySelector("#prescription-form");
const diagnosis = document.querySelector("#diagnosis");
const medications = document.querySelector("#medications");
const addButton = document.querySelector("#add-medication");
const result = document.querySelector("#result");
const appointmentStatus = document.querySelector("#appointment-status");
const check = createInteractionPanel(result);
let nextId = 1;
let pendingCheck;
let importedAppointment = false;

const historyKey = "prescription-checker:search-history";
let history = { diagnosis: [], medication: [] };
try {
  const saved = JSON.parse(sessionStorage.getItem(historyKey));
  for (const kind of Object.keys(history)) {
    if (Array.isArray(saved?.[kind])) {
      history[kind] = saved[kind].filter(value => typeof value === "string").slice(0, 50);
    }
  }
} catch {
  // In-memory history still works when browser storage is disabled.
}

function rememberSearch() {
  const entries = {
    diagnosis: [diagnosis.value.trim()],
    medication: medicationInputs().flatMap(ingredientLines),
  };
  for (const kind of Object.keys(history)) {
    const unique = new Map();
    for (const value of [...entries[kind], ...history[kind]]) {
      const key = value.toLowerCase();
      if (value && !unique.has(key)) unique.set(key, value);
    }
    history[kind] = Array.from(unique.values()).slice(0, 50);
  }
  try {
    sessionStorage.setItem(historyKey, JSON.stringify(history));
  } catch {
    // Continue with in-memory history.
  }
}

function attachSuggestions(input, kind) {
  const list = document.createElement("div");
  list.className = "search-suggestions";
  list.setAttribute("role", "group");
  list.setAttribute("aria-label", `Recent ${kind} suggestions`);
  list.hidden = true;
  input.after(list);

  function hide() {
    list.hidden = true;
    list.replaceChildren();
  }

  function show() {
    hide();
    const value = input.value;
    const start = kind === "diagnosis" ? 0 : value.slice(0, input.selectionStart).lastIndexOf("\n") + 1;
    const newline = kind === "diagnosis" ? -1 : value.indexOf("\n", input.selectionStart);
    const end = newline === -1 ? value.length : newline;
    const prefix = value.slice(start, end).trim().toLowerCase();
    if (!prefix) return;
    const matches = history[kind].filter(entry => {
      const name = entry.toLowerCase();
      return name.startsWith(prefix) && name !== prefix;
    }).slice(0, 6);
    for (const entry of matches) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = entry;
      button.addEventListener("click", () => {
        input.setRangeText(entry, start, end, "end");
        input.focus();
        input.dispatchEvent(new Event("input", { bubbles: true }));
        hide();
      });
      list.append(button);
    }
    list.hidden = !matches.length;
  }

  input.addEventListener("input", show);
  input.addEventListener("click", show);
  input.addEventListener("blur", event => {
    if (!list.contains(event.relatedTarget)) hide();
  });
  list.addEventListener("focusout", event => {
    if (event.relatedTarget !== input && !list.contains(event.relatedTarget)) hide();
  });
  function dismiss(event) {
    if (event.key !== "Escape" || list.hidden) return;
    event.preventDefault();
    input.focus();
    hide();
  }
  input.addEventListener("keydown", dismiss);
  list.addEventListener("keydown", dismiss);
}

function addMedication(value = "", productName = "") {
  const row = document.createElement("div");
  row.className = "medication-row";
  row.dataset.productName = productName;
  const header = document.createElement("div");
  header.className = "row-header";
  const input = document.createElement("textarea");
  input.id = `medication-${nextId++}`;
  input.rows = 2;
  input.value = value;
  const error = document.createElement("p");
  error.id = `${input.id}-error`;
  error.className = "field-error";
  error.hidden = true;
  error.setAttribute("aria-live", "polite");
  input.setAttribute("aria-describedby", `hint ${error.id}`);
  input.addEventListener("click", () => {
    if (!input.value) return;
    input.value = "";
    row.dataset.productName = "";
    updateLabels();
    showDuplicateErrors();
    checkNow();
  });
  const label = document.createElement("label");
  label.htmlFor = input.id;
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "secondary remove";
  remove.textContent = "Remove";
  remove.addEventListener("click", () => {
    row.remove();
    updateLabels();
    addButton.focus();
    checkNow();
  });
  header.append(label, remove);
  row.append(header, input, error);
  attachSuggestions(input, "medication");
  medications.append(row);
  updateLabels();
  return input;
}

function updateLabels() {
  Array.from(medications.children).forEach((row, index) => {
    const name = `Medication ${index + 1}`;
    const productName = row.dataset.productName;
    row.querySelector("label").textContent = productName ? `${name} · ${productName}` : name;
    row.querySelector("button").setAttribute("aria-label", `Remove ${name.toLowerCase()}`);
  });
}

function medicationInputs() {
  return Array.from(medications.querySelectorAll("textarea"));
}

function ingredientLines(input) {
  return input.value.split(/\r?\n/).map(value => value.trim()).filter(Boolean);
}

function showDuplicateErrors(duplicates = []) {
  const inputs = medicationInputs();
  const seen = new Set();
  const byInput = new Map();
  for (const value of inputs.flatMap(ingredientLines)) {
    const key = value.toLowerCase();
    if (seen.has(key)) byInput.set(key, value);
    seen.add(key);
  }
  for (const duplicate of duplicates) {
    for (const value of duplicate.inputs ?? []) {
      byInput.set(value.toLowerCase(), duplicate.name);
    }
  }
  for (const input of inputs) {
    const names = new Set(ingredientLines(input)
      .map(value => byInput.get(value.toLowerCase())).filter(Boolean));
    const error = input.parentElement.querySelector(".field-error");
    error.textContent = names.size ? `Duplicate entry · ${Array.from(names).join(", ")}` : "";
    error.hidden = !names.size;
    if (names.size) input.setAttribute("aria-invalid", "true");
    else input.removeAttribute("aria-invalid");
  }
}

async function checkNow(showDiagnosis = false) {
  appointmentStatus.hidden = true;
  clearTimeout(pendingCheck);
  const ingredients = medicationInputs().flatMap(ingredientLines);
  const outcome = await check(ingredients, showDiagnosis ? diagnosis.value.trim() : "");
  if (outcome.status !== "superseded") showDuplicateErrors(outcome.duplicates);
}

addButton.addEventListener("click", () => addMedication().focus());
form.addEventListener("submit", event => {
  event.preventDefault();
  if (!importedAppointment) rememberSearch();
  checkNow(true);
});
function clearResults() {
  appointmentStatus.hidden = true;
  clearTimeout(pendingCheck);
  check.invalidate();
  result.replaceChildren();
}

function resetPrescription() {
  clearResults();
  diagnosis.value = "";
  diagnosis.dispatchEvent(new Event("input", { bubbles: true }));
  importedAppointment = false;
  medications.replaceChildren();
  nextId = 1;
  addMedication();
  addMedication();
}

diagnosis.addEventListener("click", resetPrescription);
form.addEventListener("input", event => {
  if (event.target === diagnosis) {
    clearResults();
    return;
  }
  const row = event.target.closest(".medication-row");
  if (row?.dataset.productName) {
    row.dataset.productName = "";
    updateLabels();
  }
  clearTimeout(pendingCheck);
  check.invalidate();
  showDuplicateErrors();
  result.textContent = "Prescription changed. Updating results…";
  pendingCheck = setTimeout(checkNow, 300);
});
const appointmentInput = document.querySelector("#appointment-id");
appointmentInput.addEventListener("click", () => {
  appointmentInput.value = "";
  document.querySelector("#payload").value = "";
  document.querySelector("#payload-error").hidden = true;
  document.querySelector("#payload-panel").open = false;
  resetPrescription();
});
appointmentInput.addEventListener("input", clearResults);
document.querySelector("#appointment-form").addEventListener("submit", async event => {
  event.preventDefault();
  resetPrescription();
  const appointmentId = appointmentInput.value.trim();
  document.querySelector("#payload-error").hidden = true;
  document.querySelector("#payload-panel").open = false;
  appointmentStatus.className = "";
  appointmentStatus.textContent = "Fetching prescription…";
  appointmentStatus.hidden = false;
  const outcome = await check([], "", { appointment_id: appointmentId });
  if (outcome.status === "superseded") return;
  if (!outcome.clinicPrescription) {
    appointmentStatus.className = "field-error";
    appointmentStatus.textContent = outcome.message || "Could not load the appointment.";
    return;
  }
  const { knownDiagnosis, products } = outcome.clinicPrescription;
  importedAppointment = true;
  diagnosis.value = knownDiagnosis;
  medications.replaceChildren();
  nextId = 1;
  for (const product of products) {
    addMedication(product.ingredients.join("\n"), product.name);
  }
  showDuplicateErrors(outcome.duplicates);
  appointmentStatus.textContent = `Loaded ${products.length} prescribed medicines.`;
});

document.querySelector("#check-payload").addEventListener("click", () => {
  const error = document.querySelector("#payload-error");
  error.hidden = true;
  clearResults();
  let payload;
  try {
    payload = JSON.parse(document.querySelector("#payload").value);
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
      throw new Error("Expected a JSON object.");
    }
  } catch {
    error.textContent = "Enter a valid prescription JSON object.";
    error.hidden = false;
    return;
  }
  // Send only the fields needed for the interaction lookup.
  const medicines = Array.isArray(payload.medicines)
    ? payload.medicines.map(item => item && ({ name: item.name, generic: item.generic }))
    : payload.medicines;
  const conditions = [payload.current_diagnosis, payload.known_diagnosis, payload.provisional_diagnosis]
    .filter(value => typeof value === "string" && value.trim()).join("\n");
  check([], conditions, { medicines });
});
attachSuggestions(diagnosis, "diagnosis");
addButton.disabled = false;
form.querySelector('button[type="submit"]').disabled = false;

addMedication();
addMedication();
checkNow();
