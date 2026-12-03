import { createInteractionPanel } from "./ddi.js?v=diagnosis-review-tab";

const form = document.querySelector("#prescription-form");
const diagnosis = document.querySelector("#diagnosis");
const medications = document.querySelector("#medications");
const addButton = document.querySelector("#add-medication");
const result = document.querySelector("#result");
const check = createInteractionPanel(result);
let nextId = 1;
let pendingCheck;

function addMedication() {
  const row = document.createElement("div");
  row.className = "medication-row";
  const header = document.createElement("div");
  header.className = "row-header";
  const input = document.createElement("textarea");
  input.id = `medication-${nextId++}`;
  input.rows = 2;
  const error = document.createElement("p");
  error.id = `${input.id}-error`;
  error.className = "field-error";
  error.hidden = true;
  error.setAttribute("aria-live", "polite");
  input.setAttribute("aria-describedby", `hint ${error.id}`);
  input.addEventListener("click", () => {
    if (!input.value) return;
    input.value = "";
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
  medications.append(row);
  updateLabels();
  return input;
}

function updateLabels() {
  Array.from(medications.children).forEach((row, index) => {
    const name = `Medication ${index + 1}`;
    row.querySelector("label").textContent = name;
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
  clearTimeout(pendingCheck);
  const ingredients = medicationInputs().flatMap(ingredientLines);
  const outcome = await check(ingredients, showDiagnosis ? diagnosis.value.trim() : "");
  if (outcome.status !== "superseded") showDuplicateErrors(outcome.duplicates);
}

addButton.addEventListener("click", () => addMedication().focus());
form.addEventListener("submit", event => {
  event.preventDefault();
  checkNow(true);
});
function clearResults() {
  clearTimeout(pendingCheck);
  check.invalidate();
  result.replaceChildren();
}

diagnosis.addEventListener("click", () => {
  clearResults();
  diagnosis.value = "";
  medications.replaceChildren();
  nextId = 1;
  addMedication();
  addMedication();
});
form.addEventListener("input", event => {
  if (event.target === diagnosis) {
    clearResults();
    return;
  }
  clearTimeout(pendingCheck);
  check.invalidate();
  showDuplicateErrors();
  result.textContent = "Prescription changed. Updating results…";
  pendingCheck = setTimeout(checkNow, 300);
});
addButton.disabled = false;
form.querySelector('button[type="submit"]').disabled = false;

addMedication();
addMedication();
checkNow();
