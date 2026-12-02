"use strict";

async function showObligations() {
  const id = location.hash.slice(1);
  const message = document.getElementById("message");
  try {
    if (!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(id)) {
      throw new Error("Open this page from a job in the console.");
    }
    const response = await fetch("/v1/jobs/" + id, {cache: "no-store"});
    if (!response.ok) throw new Error(`Could not load this job (HTTP ${response.status}).`);
    const job = await response.json();
    const list = document.getElementById("statements");
    for (const obligation of job.result?.obligations ?? []) {
      const item = document.createElement("li");
      item.textContent = obligation.statement;
      list.append(item);
    }
    message.textContent = list.childElementCount ? "" : "This job has no obligations.";
    message.hidden = Boolean(list.childElementCount);
  } catch (error) {
    message.textContent = error.message;
  }
}
void showObligations();
