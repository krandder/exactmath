"use strict";

// The browser edits expressions and presents strings. All arithmetic and
// all comparisons, including the "Exact" indicator, come from the library.
const byId = id => document.getElementById(id);
const formula = byId("formula");
const answer = byId("answer");
const detail = byId("detail");
const copy = byId("copy");
const guide = byId("guide");
const custom = byId("places");
const presets = document.querySelectorAll("[data-places]");
const reuse = document.querySelector("[data-action=reuse]");
const recent = [];
let places = null;
let serial = 0;
let lastNumber = "";
let finished = false;
let copiedTimer;
let copyNote = "";

function resetResult() {
  serial++;
  clearTimeout(copiedTimer);
  finished = false;
  answer.className = "";
  answer.textContent = "";
  answer.removeAttribute("aria-busy");
  detail.textContent = "";
  copy.hidden = true;
}

function error(message) {
  resetResult();
  answer.className = "error";
  answer.textContent = message;
  detail.textContent = "No answer returned";
}

function historyList() {
  const list = byId("history");
  list.replaceChildren();
  byId("empty").hidden = recent.length > 0;
  byId("clearHistory").hidden = recent.length === 0;
  for (const row of recent) {
    const button = document.createElement("button");
    const input = document.createElement("span");
    const value = document.createElement("b");
    input.textContent = row.input;
    value.textContent = row.result;
    button.title = row.input;
    button.append(input, value);
    button.onclick = () => load(row.input);
    list.append(button);
  }
}

function remember(input, result) {
  const index = recent.findIndex(row => row.input === input);
  if (index >= 0) recent.splice(index, 1);
  recent.unshift({input, result});
  recent.length = Math.min(recent.length, 10);
  historyList();
}

async function calculate(addHistory = true) {
  const expression = formula.value.trim();
  resetResult();
  if (!expression) {
    error("Type a calculation first.");
    formula.focus();
    return;
  }
  const id = serial;
  answer.setAttribute("aria-busy", "true");
  const timer = setTimeout(() => {
    if (id === serial) detail.textContent = "Calculating…";
  }, 180);
  try {
    const response = await fetch("/calculate", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({expression, places}),
    });
    const data = await response.json();
    if (id !== serial) return;
    if (!response.ok || data.error) {
      error(data.error || "This calculation couldn’t be completed.");
      return;
    }
    const comparison = typeof data.result === "boolean";
    const text = comparison ? (data.result ? "Yes" : "No") : data.result;
    if (comparison) {
      detail.textContent = "The left side is " + data.order + " the right side.";
    } else {
      lastNumber = expression;
      reuse.disabled = false;
      let note = data.exact ? "Exact" : "Rounded";
      if (!data.exact) {
        if (data.fraction) note += " · Exact value " + data.fraction;
        else if (places === null) note += " to 20 significant digits";
        else note += " to " + places + (places === 1 ? " decimal place" : " decimal places");
      }
      detail.textContent = note;
    }
    copyNote = detail.textContent;
    answer.textContent = text;
    answer.className = text.length > 15 ? "long" : "";
    answer.removeAttribute("aria-busy");
    answer.scrollTop = 0;
    copy.hidden = false;
    finished = true;
    if (addHistory) remember(expression, text);
  } catch {
    if (id === serial) error("Can’t reach the local calculator. Check that it’s still running.");
  } finally {
    clearTimeout(timer);
  }
}

function load(text) {
  formula.value = text;
  formula.setSelectionRange(text.length, text.length);
  calculate();
  if (formula.getBoundingClientRect().top < 0) {
    document.querySelector(".machine").scrollIntoView({block: "start"});
  }
}

function edit(key) {
  const operator = ["+", "−", "÷", "×", "=", "^", "²", "%", "°"].includes(key);
  if (finished && operator && !/[=<>≠≤≥]/.test(formula.value)) {
    // Keep the source expression, including its grouping. Never paste the
    // rounded decimal back into an operation.
    formula.value = "(" + formula.value + ")";
    formula.setSelectionRange(formula.value.length, formula.value.length);
  } else if (finished && key !== "back") {
    formula.setSelectionRange(0, formula.value.length);
  }
  const {selectionStart: start, selectionEnd: end} = formula;
  if (key === "back") {
    formula.setRangeText("", start === end ? Math.max(0, start - 1) : start, end, "end");
  } else {
    const text = ["+", "−", "÷", "×", "="].includes(key) ? " " + key + " " : key;
    if (formula.value.length - (end - start) + text.length > formula.maxLength) {
      error("This expression is too long to insert. Try a shorter one.");
      return;
    }
    formula.setRangeText(text, start, end, "end");
  }
  resetResult();
  if (!matchMedia("(pointer: coarse)").matches) formula.focus({preventScroll: true});
}

function clearFormula() {
  formula.value = "";
  resetResult();
  if (!matchMedia("(pointer: coarse)").matches) formula.focus();
}

function keys(event) {
  const button = event.target.closest("button");
  if (!button || button.disabled) return;
  const {key, action} = button.dataset;
  if (key) edit(key);
  else if (action === "clear") clearFormula();
  else if (action === "back") edit("back");
  else if (action === "calculate") calculate();
  else if (action === "reuse" && lastNumber) edit("(" + lastNumber + ")");
}

function setPlaces(raw) {
  if (raw !== "" && (!/^\d+$/.test(raw) || Number(raw) > 10000)) {
    error("Choose a whole number from 0 to 10,000 or select Auto.");
    return;
  }
  places = raw === "" ? null : Number(raw);
  const match = [...presets].some(button => button.dataset.places === raw);
  for (const button of presets) {
    button.setAttribute("aria-pressed", String(button.dataset.places === raw));
  }
  custom.value = match ? "" : raw;
  if (formula.value.trim()) calculate(false);
  else resetResult();
}

for (const button of presets) button.onclick = () => setPlaces(button.dataset.places);
custom.onchange = () => setPlaces(custom.value);
custom.onkeydown = event => {
  if (event.key === "Enter") {
    event.preventDefault();
    custom.blur();
  }
};
for (const button of document.querySelectorAll("[data-example]")) {
  button.onclick = () => load(button.dataset.example);
}
byId("keys").onclick = keys;
byId("functions").onclick = keys;
byId("help").onclick = () => guide.showModal();
byId("closeGuide").onclick = () => guide.close();
byId("clearHistory").onclick = () => {
  recent.length = 0;
  historyList();
};
formula.oninput = resetResult;
formula.onclick = () => { finished = false; };
formula.onkeydown = event => {
  if (event.key === "Enter" && !event.isComposing) {
    event.preventDefault();
    calculate();
  } else if (event.key === "Escape") {
    event.preventDefault();
    clearFormula();
  } else if (finished && !event.ctrlKey && !event.metaKey && !event.altKey && event.key.length === 1) {
    event.preventDefault();
    edit(({"-": "−", "/": "÷", "*": "×"})[event.key] || event.key);
  } else if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
    finished = false;
  }
};
document.addEventListener("keydown", event => {
  if (guide.open || event.ctrlKey || event.metaKey || event.altKey || event.target !== document.body) return;
  if (event.key === "Enter") {
    event.preventDefault();
    calculate();
  } else if (event.key === "Escape") {
    clearFormula();
  } else if (event.key.length === 1) {
    event.preventDefault();
    formula.focus();
    edit(event.key);
  }
});
copy.onclick = async () => {
  const id = serial;
  try {
    await navigator.clipboard.writeText(answer.textContent);
    if (id !== serial) return;
    detail.textContent = "Copied";
  } catch {
    if (id !== serial) return;
    const range = document.createRange();
    range.selectNodeContents(answer);
    getSelection().removeAllRanges();
    getSelection().addRange(range);
    detail.textContent = "Answer selected. Use your copy shortcut.";
  }
  clearTimeout(copiedTimer);
  copiedTimer = setTimeout(() => {
    if (id === serial) detail.textContent = copyNote;
  }, 1600);
};
calculate(false);
