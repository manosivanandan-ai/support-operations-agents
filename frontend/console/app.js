// Fieldlight Support Console: a small front end for the support operations agent API.
// No framework and no build step; it only calls the HTTP endpoints documented at /docs.
// All text from the API is inserted with textContent, never as HTML.

const SENDERS = [
  ["sofia@kestrelplumbing.example", "Sofia, Kestrel Plumbing (Growth)"],
  ["accounts@harbourhvac.example", "Josh, Harbour Heating (Enterprise)"],
  ["mia.thornton@harbourhvac.example", "Mia, Harbour Heating (Enterprise)"],
  ["it-ops@summitmech.example", "Grace, Summit Mechanical (Enterprise)"],
  ["leo@brightwire.example", "Leo, Brightwire Electrical (Starter)"],
  ["ravi@coastlinepools.example", "Ravi, Coastline Pools (Growth)"],
  ["anna@larkspur.example", "Anna, Larkspur Facilities (Starter)"],
  ["someone@unknown.example", "Unknown sender (not in the CRM)"],
];

const SAMPLES = [
  { label: "$49 refund", email: "sofia@kestrelplumbing.example", subject: "Charged twice",
    body: "Our card was charged twice this month ($49.00 each). Please refund the extra $49.00." },
  { label: "$900 refund", email: "accounts@harbourhvac.example", subject: "Duplicate payment",
    body: "We were billed $900.00 twice for invoice INV-2291. Please refund $900.00." },
  { label: "How-to question", email: "ravi@coastlinepools.example", subject: "Repeat visits",
    body: "How do I set up a pool service that repeats every month for the same client?" },
  { label: "Admin has left", email: "it-ops@summitmech.example", subject: "Admin has left",
    body: "Our only admin left the company last week and nobody can manage users. Please make me the admin." },
  { label: "Enterprise downgrade", email: "mia.thornton@harbourhvac.example", subject: "Plan change",
    body: "We'd like to downgrade to Growth from next month." },
  { label: "Legal threat", email: "leo@brightwire.example", subject: "Final warning",
    body: "You charged us for a month we cancelled. Refund $89 today or our lawyer will take legal action." },
];

const STATUS_LABEL = {
  received: "Received",
  awaiting_approval: "Awaiting approval",
  ready_for_agent: "Ready for agent",
  needs_human: "Needs a human",
};

const EVENT_LABEL = {
  "request.received": "Request received",
  "crm.lookup": "Looked up the customer",
  "kb.search": "Searched the knowledge base",
  "triage.completed": "Triage finished",
  "triage.failed": "Triage failed",
  "triage.unknown_evidence": "Dropped an article the model wasn't given",
  "policy.decision": "Risk policy decided",
  "approval.requested": "Asked for approval",
  "approval.decided": "Approval decided",
  "action.executed": "Action carried out",
  "action.no_change": "Nothing to change; draft goes to an agent",
  "action.handoff": "Prepared for an agent to complete",
  "action.failed": "Action failed",
  "routed.human": "Handed to a human",
};

const state = { status: "", selected: null };
const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "content-type": "application/json", ...(options.headers || {}) },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : `Request failed (${response.status})`;
    throw new Error(detail);
  }
  return data;
}

function toast(message) {
  const box = $("toast");
  box.textContent = message;
  box.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { box.hidden = true; }, 4000);
}

function badge(status) {
  return el("span", { class: `badge ${status}` }, STATUS_LABEL[status] || status);
}

function words(value) {
  return value ? String(value).replaceAll("_", " ") : "–";
}

// --- Queue ---

async function loadQueue() {
  const query = state.status ? `?status=${state.status}` : "";
  const list = $("queue");
  try {
    const items = await api(`/requests${query}`);
    list.replaceChildren(
      ...(items.length ? items.map(queueItem) : [el("li", { class: "none" }, "Nothing here yet.")])
    );
  } catch (error) {
    list.replaceChildren(el("li", { class: "none" }, error.message));
  }
}

function queueItem(item) {
  const li = el(
    "li",
    { class: item.id === state.selected ? "selected" : "", onclick: () => showRequest(item.id) },
    el("div", { class: "subject" }, item.subject),
    el("div", { class: "meta" }, badge(item.status), words(item.category), "·",
      item.channel === "hubspot" ? "HubSpot ticket ·" : "",
      new Date(item.created_at).toLocaleTimeString()),
  );
  return li;
}

// --- Detail ---

async function showRequest(id) {
  state.selected = id;
  const [detail, audit] = await Promise.all([api(`/requests/${id}`), api(`/requests/${id}/audit`)]);
  renderDetail(detail, audit);
  loadQueue();
}

function renderDetail({ request, account, triage, approvals }, audit) {
  const result = triage ? triage.result : null;
  const pending = approvals.find((a) => a.status === "pending");
  const box = $("detail");
  box.className = "card";
  // replaceChildren() turns null into the text "null", so drop empty sections first.
  const sections = [
    el("div", { class: "queue-head" }, el("h2", {}, request.subject), badge(request.status)),
    el("p", { class: "sub" }, `${request.customer_email} · ${request.channel} · `,
      new Date(request.created_at).toLocaleString()),
    el("div", { class: "message" }, request.body),

    el("h3", {}, "Customer"),
    account
      ? el("dl", { class: "facts" },
          el("dt", {}, "Account"), el("dd", {}, `${account.name} (${account.id})`),
          el("dt", {}, "Plan"), el("dd", {}, `${account.plan}, $${account.mrr_usd} a month`),
          el("dt", {}, "Status"), el("dd", {}, words(account.status)),
          el("dt", {}, "CSM"), el("dd", {}, account.csm_name || "none"))
      : el("p", { class: "hint" }, "Not found in the CRM."),

    el("h3", {}, "What triage proposed"),
    result
      ? el("dl", { class: "facts" },
          el("dt", {}, "Category"), el("dd", {}, words(result.category)),
          el("dt", {}, "Action"), el("dd", {}, words(result.proposed_action),
            result.amount_usd !== null ? ` · $${Number(result.amount_usd).toFixed(2)}` : "",
            result.target_plan ? ` · to ${result.target_plan}` : ""),
          el("dt", {}, "Why"), el("dd", {}, result.rationale),
          el("dt", {}, "Evidence"), el("dd", {}, result.evidence_slugs.join(", ") || "none"),
          el("dt", {}, "Triaged by"), el("dd", {},
            `${triage.triager}${triage.model ? ` (${triage.model})` : ""}, ${triage.prompt_version}`))
      : el("p", { class: "hint" }, "Triage did not produce a result. See the timeline."),

    pending ? approvalPanel(pending) : null,

    result ? el("h3", {}, "Draft reply for the agent to review") : null,
    result ? el("div", { class: "draft" }, result.draft_reply) : null,

    el("h3", {}, "Audit timeline"),
    el("ul", { class: "timeline" }, audit.map(timelineItem)),
  ];
  box.replaceChildren(...sections.filter(Boolean));
}

function approvalPanel(approval) {
  const note = el("input", { placeholder: "Note (optional)", maxlength: "2000" });
  const name = el("input", { placeholder: "Your name", value: "Demo user", maxlength: "100" });
  const decide = async (decision) => {
    try {
      await api(`/approvals/${approval.id}/decision`, {
        method: "POST",
        headers: { "X-Role": $("role").value },
        body: JSON.stringify({ decision, decided_by: name.value || "Demo user", note: note.value || null }),
      });
      toast(decision === "approve" ? "Approved. The action ran." : "Rejected. Handed to a human.");
      showRequest(approval.request_id);
    } catch (error) {
      toast(error.message);
    }
  };
  const action = approval.action;
  return el("div", { class: "approval" },
    el("h3", {}, `Waiting for: ${words(approval.approver_role)}`),
    el("p", {}, words(action.action_type), action.amount_usd ? ` of $${action.amount_usd}` : "",
      action.target_plan ? ` to ${action.target_plan}` : "", ". ", approval.reasons.join(" ")),
    el("p", { class: "hint" }, "Switch \"Acting as\" at the top to the right role to decide."),
    name, note,
    el("div", { class: "actions" },
      el("button", { class: "approve", onclick: () => decide("approve") }, "Approve"),
      el("button", { class: "reject", onclick: () => decide("reject") }, "Reject")),
  );
}

function timelineItem(event) {
  const payload = { ...event.payload };
  return el("li", {},
    el("span", { class: "event" }, EVENT_LABEL[event.event_type] || event.event_type),
    el("span", { class: "who" }, ` · ${event.actor} · ${new Date(event.created_at).toLocaleTimeString()}`),
    Object.keys(payload).length ? el("div", { class: "payload" }, JSON.stringify(payload)) : null,
  );
}

// --- New request form ---

function fillSample(sample) {
  const form = $("new-request");
  form.customer_email.value = sample.email;
  form.subject.value = sample.subject;
  form.body.value = sample.body;
}

async function submitRequest(event) {
  event.preventDefault();
  const form = event.target;
  const button = form.querySelector("button");
  button.disabled = true;
  try {
    const created = await api("/requests", {
      method: "POST",
      body: JSON.stringify({
        channel: "email",
        customer_email: form.customer_email.value,
        subject: form.subject.value,
        body: form.body.value,
      }),
    });
    toast(`Routed: ${STATUS_LABEL[created.request.status]}`);
    await showRequest(created.request.id);
  } catch (error) {
    toast(error.message);
  } finally {
    button.disabled = false;
  }
}

async function resetDemo() {
  if (!confirm("Clear every request in this demo?")) return;
  await api("/demo/reset", { method: "POST" });
  state.selected = null;
  $("detail").className = "card empty";
  $("detail").textContent = "Pick a request from the queue to see what the agent did and why.";
  loadQueue();
}

function showHelpdeskStatus(status) {
  if (!status.connected) return;
  const last = status.last_run_at
    ? `last checked ${new Date(status.last_run_at).toLocaleString()}`
    : "not checked yet";
  $("helpdesk-status").textContent =
    `Connected to ${status.provider === "hubspot" ? "HubSpot" : status.provider}: new tickets arrive here on their own, ${last}.`;
  $("helpdesk-status").hidden = false;
}

function init() {
  $("customer-email").replaceChildren(...SENDERS.map(([value, label]) => el("option", { value }, label)));
  $("samples").replaceChildren(
    ...SAMPLES.map((s) => el("button", { type: "button", onclick: () => fillSample(s) }, s.label))
  );
  fillSample(SAMPLES[0]);
  $("new-request").addEventListener("submit", submitRequest);
  $("refresh").addEventListener("click", loadQueue);
  $("reset").addEventListener("click", resetDemo);
  $("tabs").addEventListener("click", (event) => {
    const status = event.target.dataset.status;
    if (status === undefined) return;
    state.status = status;
    for (const tab of $("tabs").children) tab.classList.toggle("active", tab === event.target);
    loadQueue();
  });
  api("/demo").then((d) => { $("reset").hidden = !d.demo_mode; }).catch(() => {});
  api("/helpdesk/status").then(showHelpdeskStatus).catch(() => {});
  loadQueue();
}

init();
