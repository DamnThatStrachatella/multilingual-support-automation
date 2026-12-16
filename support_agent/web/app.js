"use strict";
const $ = id => document.getElementById(id);
const scenarios = {
  faq: {message: "Where can I download the receipt?", note: "A knowledge question: retrieve an article and cite it without creating an operation."},
  clarify: {message: "I cannot reschedule my booking", note: "An ambiguous request. Use the follow-up button after clarification to test conversation context."},
  refund: {message: "I was charged twice", note: "A payment issue requires handoff, verified action inputs, and a separate human approval."}
};
let conversation = crypto.randomUUID();
let selected = "faq";
let ticket = null;
let busy = false;
const token = document.querySelector('meta[name="demo-token"]').content;

async function api(route, data) {
  const response = await fetch(route, {
    method: "POST", headers: {"Content-Type": "application/json", "X-Demo-Token": token},
    body: JSON.stringify(data), credentials: "same-origin"
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "request_failed");
  return result;
}
function setBusy(value) {
  busy = value;
  document.querySelectorAll("button, textarea, select").forEach(el => {el.disabled = value;});
  $("send").textContent = value ? "Processing…" : "Send ↗";
}
function error(message) {
  $("error").hidden = !message;
  $("error").textContent = message || "";
}
async function task(fn) {
  if (busy) return;
  setBusy(true); error(null);
  try {await fn();} catch (e) {error("Request failed: " + e.message + ". Check the local server.");}
  finally {setBusy(false);}
}
function message(text, role, notice=false) {
  const empty = $("messages").querySelector(".empty-state");
  if (empty) empty.remove();
  const wrap = document.createElement("div");
  wrap.className = "message " + role + (notice ? " notice" : "");
  const speaker = document.createElement("div");
  speaker.className = "speaker";
  speaker.textContent = role === "user" ? "Customer" : "Support / demo";
  const bubble = document.createElement("div");
  bubble.className = "bubble"; bubble.textContent = text;
  wrap.append(speaker, bubble); $("messages").append(wrap);
  $("messages").scrollTop = $("messages").scrollHeight;
}
function status(data) {
  const s = data.status;
  $("mode").textContent = s.mode === "llm" ? "LLM · " + s.model : "Offline · no LLM";
  $("calls").textContent = s.model_calls;
  $("calls-label").textContent = s.mode === "llm" ? "of " + s.model_call_limit + " model attempts per run" : "model calls";
  $("effects").textContent = s.simulated_effects;
  $("elapsed").textContent = data.elapsed_ms;
}
function chooseScenario(name) {
  selected = name; conversation = crypto.randomUUID(); ticket = null;
  document.querySelectorAll(".scenario").forEach(el => el.classList.toggle("selected", el.dataset.scenario === name));
  $("scenario-note").textContent = scenarios[name].note;
  $("message").value = scenarios[name].message;
  $("language").value = "en";
  $("messages").replaceChildren();
  $("sources").replaceChildren();
  $("trace").replaceChildren();
  $("source-count").textContent = "0";
  $("raw").textContent = "No events yet";
  $("operation-card").hidden = true;
  $("followup").hidden = true;
  $("confirm").hidden = true;
  $("operation-state").textContent = "";
  $("decision-label").className = "status-pill neutral";
  $("decision-label").textContent = "Scenario ready";
  $("decision-copy").textContent = "Send the suggested message or write your own.";
  error(null);
}
function renderDecision(data) {
  const r = data.result;
  const labels = {answer: "Cited answer", clarify: "Clarification needed", escalate: "Human handoff"};
  const copies = {answer: "Relevant evidence found. Answer text cannot trigger an operation.", clarify: "Context saved. The next message will be processed with the original request.", escalate: "Automatic answering stopped. A ticket was created; no financial action has run."};
  $("decision-label").className = "status-pill " + r.action;
  $("decision-label").textContent = labels[r.action] || r.action;
  $("decision-copy").textContent = copies[r.action] + (r.replay ? " Replayed event: returning the stored result." : "") + (data.model_error ? " Model response rejected: " + data.model_error + ". No automatic retry was made." : "");
  $("trace").replaceChildren();
  const steps = data.events.filter(e => ["search", "retrieval", "policy", "decision"].includes(e.event));
  const names = {search: "Knowledge search", retrieval: "Source reranking", policy: "Routing policy", decision: "Decision recorded"};
  steps.forEach((e, i) => {
    const row = document.createElement("div"); row.className = "trace-row";
    const number = document.createElement("span"); number.className = "trace-index"; number.textContent = String(i+1).padStart(2,"0");
    const text = document.createElement("span"); text.textContent = names[e.event] + (e.event === "retrieval" ? " · " + e.kept + " selected" : "");
    row.append(number,text); $("trace").append(row);
  });
  $("sources").replaceChildren(); $("source-count").textContent = data.sources.length;
  data.sources.forEach(source => {
    const card = document.createElement("article"); card.className = "source" + (source.cited ? " cited" : "");
    const top = document.createElement("div"); top.className = "source-top";
    const id = document.createElement("span"); id.textContent = source.id;
    const score = document.createElement("span"); score.textContent = typeof source.score === "number" ? "score " + source.score.toFixed(2) : "stored source";
    const text = document.createElement("p"); text.textContent = source.text;
    top.append(id, score); card.append(top,text);
    if (source.cited) {const tag = document.createElement("div"); tag.className = "source-label"; tag.textContent = "Cited in the decision · score is not a probability"; card.append(tag);}
    $("sources").append(card);
  });
  if (!data.sources.length) {const p = document.createElement("p"); p.className = "muted"; p.textContent = "No suitable source for an answer."; $("sources").append(p);}
  $("raw").textContent = JSON.stringify({events:data.events, usage:data.usage, replay:r.replay}, null, 2);
  ticket = r.ticket_id;
  $("operation-card").hidden = !ticket;
  $("operation").value = "refund";
  $("confirm").hidden = true;
  $("operation-state").textContent = "Ticket created. An operator must review it.";
  $("confirm").textContent = "Approve simulated refund";
  $("followup").hidden = r.action !== "clarify" || selected !== "clarify";
}
$("message-form").addEventListener("submit", event => {
  event.preventDefault();
  const text = $("message").value.trim();
  if (!text || busy) return;
  task(async () => {
    message(text,"user");
    const data = await api("/api/message", {conversation_id: conversation, event_id: crypto.randomUUID(), message:text, language:$("language").value});
    const r = data.result;
    message(r.answer || r.clarifying_question || "I am handing this request to an operator. No payment action has been performed.", "assistant", r.action === "escalate");
    $("message").value = "";
    status(data); renderDecision(data);
  });
});
document.querySelectorAll(".scenario").forEach(el => el.addEventListener("click", () => chooseScenario(el.dataset.scenario)));
$("new-chat").addEventListener("click", () => chooseScenario(selected));
$("followup-button").addEventListener("click", () => {$("message").value = "I cannot find the button"; $("message").focus();});
$("prepare").addEventListener("click", () => task(async () => {
  const data = await api("/api/prepare", {ticket_id:ticket, operation:$("operation").value});
  const descriptions = {await_human:"Checks passed. The refund is waiting for human approval.", simulated:"Operation simulated. No real service was called.", review_with_check:"Review prepared. Restrictions cannot be removed automatically.", missing_check:"No check result. Human review required.", manual_review:"Automatic execution is not permitted."};
  $("operation-state").textContent = descriptions[data.operation_status] || data.operation_status;
  $("confirm").hidden = data.operation_status !== "await_human";
  status(data);
}));
$("confirm").addEventListener("click", () => task(async () => {
  const data = await api("/api/confirm", {ticket_id:ticket});
  $("operation-state").textContent = data.operation_status === "already_processed" ? "Repeated approval did not create a second effect." : "Operator approved. Refund simulated; no money moved.";
  $("confirm").textContent = "Replay approval";
  status(data);
}));
chooseScenario("faq");
task(async () => status(await api("/api/status",{})));
