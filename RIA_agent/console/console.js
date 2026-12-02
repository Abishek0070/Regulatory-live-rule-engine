"use strict";

const byId = (id) => document.getElementById(id);
const status = byId("status");
const results = byId("results");
const raw = byId("raw");
const jobId = byId("job-id");

function append(parent, tag, value, className) {
  const element = document.createElement(tag);
  element.textContent = value;
  if (className) element.className = className;
  parent.append(element);
}

const obligationsButton = byId("open-obligations");
const obligationRows = byId("obligation-rows");
obligationsButton.addEventListener("click", () => byId("obligations-view").showModal());

function renderObligations(obligations) {
  for (const obligation of obligations) {
    const row = obligationRows.insertRow();
    const citation = obligation.citation;
    row.insertCell().textContent = citation?.page != null ? `Page ${citation.page}` : "Unavailable";
    const cell = row.insertCell();
    append(cell, "p", obligation.statement);
    if (citation?.quote) {
      const excerpt = document.createElement("details");
      append(excerpt, "summary", "Source excerpt");
      append(excerpt, "p", citation.quote);
      cell.append(excerpt);
    }
    row.insertCell().textContent = obligation.potential_change?.area ?? "Unavailable";
    row.insertCell().textContent = obligation.potential_change?.system ?? "Unavailable";
  }
}

const handoffPanel = byId("handoff");
const handoffContent = byId("handoff-content");
let selectionVersion = 0;
handoffPanel.addEventListener("toggle", async () => {
  if (!handoffPanel.open || !handoffPanel.dataset.job) return;
  const version = selectionVersion;
  handoffContent.textContent = "Loading handoff...";
  try {
    const response = await fetch(`/v1/jobs/${encodeURIComponent(handoffPanel.dataset.job)}/console-handoff`, {cache: "no-store"});
    if (!response.ok) throw new Error("Could not load the stored handoff.");
    const {handoff} = await response.json();
    if (version !== selectionVersion) return;
    handoffContent.replaceChildren();
    if (!handoff) {
      handoffContent.textContent = "No published handoff for this job.";
      return;
    }
    for (const item of handoff.obligations) {
      const entry = document.createElement("details");
      append(entry, "summary", item.statement);
      for (const [key, value] of Object.entries(item)) {
        if (value == null || key === "statement" || key === "citations") continue;
        append(entry, "p", `${key.replaceAll("_", " ")}: ${Array.isArray(value) ? value.join(", ") : value}`);
      }
      for (const citation of item.citations ?? []) append(entry, "blockquote", `Page ${citation.page}: ${citation.quote}`);
      handoffContent.append(entry);
    }
    const jsonView = document.createElement("details");
    append(jsonView, "summary", "View CMA handoff JSON");
    append(jsonView, "pre", formatConsoleJson(handoff));
    handoffContent.append(jsonView);
  } catch (error) {
    if (version === selectionVersion) handoffContent.textContent = error.message;
  }
});
function clearOutput() {
  obligationsButton.hidden = true;
  obligationRows.replaceChildren();
  results.replaceChildren();
  handoffPanel.hidden = true;
  handoffPanel.open = false;
  delete handoffPanel.dataset.job;
  handoffContent.replaceChildren();
  raw.hidden = true;
  byId("raw-json").textContent = "";
  jobId.value = "";
}
byId("submit-job").addEventListener("input", () => {
  selectionVersion++;
  clearOutput();
  status.textContent = "Ready to submit this document.";
});

function formatConsoleJson(data) {
  return JSON.stringify(data, (key, value) => /sha[-_]?256/i.test(key) ? undefined : value, 2);
}

function render(job) {
  status.textContent = job.already_processed ? "Already processed" : String(job.status).replaceAll("_", " ");
  jobId.value = job.job_id;
  append(results, "p", job.job_id, "metadata");
  if (job.review_reason) append(results, "p", job.review_reason.replaceAll("_", " "));
  const result = job.result;
  if (result?.document) append(results,"p",result.document.source_url,"metadata");
  if (result) {
    append(results, "p", `Model: ${result.model} · Obligations: ${result.obligations.length}`, "metadata");
    if (result.obligations.length) {
      renderObligations(result.obligations);
      obligationsButton.hidden = false;
    }
  }
  byId("raw-json").textContent = formatConsoleJson(result);
  raw.hidden = !result;
  handoffPanel.dataset.job = job.job_id;
  handoffPanel.hidden = false;
}

async function run(label, path, options = {}) {
  const version = ++selectionVersion;
  clearOutput();
  raw.open = false;
  byId("raw-json").textContent = "";
  status.classList.remove("error");
  const buttons = document.querySelectorAll("button[type=submit]");
  buttons.forEach((button) => { button.disabled = true; });
  status.textContent = label;
  try {
    const response = await fetch(path, { ...options, redirect: "error" });
    if (response.status === 401) throw new Error("This console requires local test mode.");
    if (response.status === 404) throw new Error("Job not found for this client.");
    if (!response.ok) {
      const payload = await response.json().catch(() => null);
      const detail = typeof payload?.detail === "string" ? payload.detail : "";
      throw new Error(detail || `Request failed (HTTP ${response.status}).`);
    }
    const job = await response.json();
    if (version === selectionVersion) render(job);
  } catch (error) {
    if (version !== selectionVersion) return;
    status.textContent = error.message;
    status.classList.add("error");
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}

byId("submit-job").addEventListener("submit", (event) => {
  event.preventDefault();
  const fields = new FormData(event.currentTarget);
  const pdf = byId("pdf").files[0];
  if (pdf && pdf.size > 16 * 1024 * 1024) {
    status.textContent = "Choose a PDF at or below 16 MiB.";
    status.classList.add("error");
    return;
  }
  const path = pdf ? `/v1/jobs/upload?${new URLSearchParams(fields)}` : "/v1/jobs/url";
  void run("Running verification, scan, parsing, and extraction…", path, {
    method: "POST",
    headers: { "Content-Type": pdf ? "application/pdf" : "application/json" },
    body: pdf || JSON.stringify(Object.fromEntries(fields)),
  });
});

byId("lookup-job").addEventListener("submit", (event) => {
  event.preventDefault();
  void run("Looking up job…", `/v1/jobs/${encodeURIComponent(jobId.value)}`);
});
