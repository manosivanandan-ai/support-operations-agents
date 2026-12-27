// Guided demo: one tab per common support case. "Run this case" sends a real request
// through the API, then walks through each stage of the pipeline using that request's
// own audit trail, with a plain-English note on what happened and why.
// Uses el(), api(), $(), words() and STATUS_LABEL from app.js.

const CASES = [
  {
    id: "small-refund",
    tab: "Small refund",
    title: "Duplicate charge, $49",
    email: "sofia@kestrelplumbing.example",
    subject: "Charged twice",
    body: "Our card was charged twice this month ($49.00 each). Please refund the extra $49.00.",
    expect: "Low risk: the refund runs straight away and the draft goes to an agent.",
  },
  {
    id: "large-refund",
    tab: "Large refund",
    title: "Duplicate charge, $900",
    email: "accounts@harbourhvac.example",
    subject: "Duplicate payment",
    body: "We were billed $900.00 twice for invoice INV-2291. Please refund $900.00.",
    expect: "Above the $250 limit: the refund waits until the billing lead approves it.",
  },
  {
    id: "how-to",
    tab: "How-to question",
    title: "Setting up repeat visits",
    email: "ravi@coastlinepools.example",
    subject: "Repeat visits",
    body: "How do I set up a pool service that repeats every month for the same client?",
    expect: "Information only: nothing changes in any system, the agent gets a draft answer.",
  },
  {
    id: "bug",
    tab: "Bug report",
    title: "Dispatch map blank on Android",
    email: "ravi@coastlinepools.example",
    subject: "Map blank on phone",
    body: "The dispatch map is blank on my technicians' Android phones since yesterday.",
    expect: "The agent gets a draft with the known fix and what to collect for the mobile team.",
  },
  {
    id: "admin-left",
    tab: "Admin lockout",
    title: "Only admin has left the company",
    email: "it-ops@summitmech.example",
    subject: "Admin has left",
    body: "Our only admin left the company last week and nobody can manage users. Please make me the admin.",
    expect: "Security-sensitive: a tier-2 specialist must approve before ownership changes.",
  },
  {
    id: "downgrade",
    tab: "Enterprise downgrade",
    title: "Enterprise customer wants to downgrade",
    email: "mia.thornton@harbourhvac.example",
    subject: "Plan change",
    body: "We'd like to downgrade to Growth from next month, we don't need the enterprise features any more.",
    expect: "Enterprise contracts: the account's customer success manager must approve.",
  },
  {
    id: "gdpr",
    tab: "Data deletion",
    title: "GDPR request to delete all data",
    email: "anna@larkspur.example",
    subject: "GDPR request",
    body: "We are closing our account. Under GDPR, please delete all our data.",
    expect: "A legal request: compliance must approve, after the requester's identity is checked.",
  },
  {
    id: "legal",
    tab: "Legal threat",
    title: "Refund demand with a legal threat",
    email: "leo@brightwire.example",
    subject: "Final warning",
    body: "You charged us for a month we cancelled. Refund $89 today or our lawyer will take legal action.",
    expect: "Goes straight to a person. No action is proposed, even though the refund is small.",
  },
];

const STAGES = [
  ["received", "Request received"],
  ["customer", "Customer lookup"],
  ["search", "Help-article search"],
  ["triage", "Triage"],
  ["policy", "Risk policy"],
  ["approval", "Approval"],
  ["action", "Tool action"],
  ["outcome", "Outcome and audit log"],
];

const ROLE_LABEL = {
  support_agent: "support agent",
  billing_lead: "billing lead",
  csm: "customer success manager",
  tier2_specialist: "tier-2 specialist",
  compliance: "compliance team",
  finance_manager: "finance manager",
};

function roleName(role) {
  return ROLE_LABEL[role] || words(role);
}

const tour = { active: CASES[0].id, runs: {} }; // runs[caseId] = { detail, audit, stage }

function eventsByType(audit) {
  const map = {};
  for (const e of audit) map[e.event_type] = e;
  return map;
}

function money(value) {
  return `$${Number(value).toFixed(2)}`;
}

function actionText(action) {
  if (!action) return "no action";
  let text = words(action.action_type);
  if (action.amount_usd) text += ` of ${money(action.amount_usd)}`;
  if (action.target_plan) text += ` to ${action.target_plan}`;
  return text;
}

// Each stage returns { state, what: [nodes or strings], why: string }.
// state: done | skipped | waiting | stopped
function buildStage(key, run) {
  const { detail, audit } = run;
  const ev = eventsByType(audit);
  const triage = detail.triage ? detail.triage.result : null;
  const human = ev["routed.human"];
  const pending = detail.approvals.find((a) => a.status === "pending");
  const decided = detail.approvals.find((a) => a.status !== "pending");

  switch (key) {
    case "received":
      return {
        state: "done",
        what: [
          `An ${detail.request.channel} from ${detail.request.customer_email}:`,
          el("div", { class: "message" }, `${detail.request.subject}\n\n${detail.request.body}`),
        ],
        why: "Every request is saved and given an ID before anything else happens, so nothing is lost if a later step fails.",
      };

    case "customer": {
      const a = detail.account;
      return {
        state: "done",
        what: [a
          ? `Matched to ${a.name} (${a.id}): ${a.plan} plan, ${words(a.status)}, ${a.csm_name ? `CSM ${a.csm_name}` : "no dedicated CSM"}.`
          : "No account matches this email address."],
        why: "The plan and account status change what is allowed later. Only the plan, status and region are passed to the AI, never names, emails or payment details.",
      };
    }

    case "search": {
      const results = ev["kb.search"] ? ev["kb.search"].payload.results : [];
      return {
        state: "done",
        what: results.length
          ? ["Top matching help articles:", el("ul", {}, results.map((r) => el("li", {}, `${r.slug} (score ${r.score})`)))]
          : ["No article matched."],
        why: "Postgres full-text search finds the policy articles the answer has to rest on. Triage only sees these articles, and any article it cites that wasn't here is dropped.",
      };
    }

    case "triage": {
      if (!triage) {
        return { state: "stopped", what: ["Triage did not return a usable answer."],
          why: "A refusal, a cut-off or invalid output never becomes an action. The request goes to a person." };
      }
      const what = [
        el("ul", {},
          el("li", {}, `Category: ${words(triage.category)}`),
          el("li", {}, `Proposed action: ${actionText({ action_type: triage.proposed_action, amount_usd: triage.amount_usd, target_plan: triage.target_plan })}`),
          el("li", {}, `Evidence: ${triage.evidence_slugs.join(", ") || "none"}`),
          triage.needs_human ? el("li", {}, `Asked for a human: ${triage.needs_human_reason}`) : null),
      ];
      if (ev["triage.unknown_evidence"]) what.push("An article it cited wasn't one it was given, so that citation was dropped.");
      return {
        state: triage.needs_human ? "stopped" : "done",
        what,
        why: `Triage returns a fixed, validated structure rather than free text. In this demo it runs on simple keyword rules (${detail.triage.prompt_version}); switched to Claude, the same structure comes from Claude Opus 5.5.`,
      };
    }

    case "policy": {
      const p = ev["policy.decision"];
      if (!p) {
        return { state: "skipped", what: [`Skipped. ${human ? human.payload.reason : "The request went to a person first."}`],
          why: "When triage asks for a person, or the customer can't be matched to an account, no action is considered at all." };
      }
      const level = p.payload.risk_level;
      const replyReview = level === "low" && p.payload.approver_role === "support_agent";
      return {
        state: level === "blocked" ? "stopped" : "done",
        what: [
          `Proposed: ${actionText(p.payload.action)}.`,
          el("ul", {},
            el("li", {}, `Risk: ${level}`),
            el("li", {}, `Approver: ${replyReview ? "none for the action; an agent reviews the draft reply (pilot mode)" : p.payload.approver_role ? roleName(p.payload.approver_role) : "none needed"}`),
            ...p.payload.reasons.map((r) => el("li", {}, r))),
        ],
        why: "The AI only proposes. Written rules in code decide: low risk runs now, high risk waits for a named role, and anything the rules don't recognise is blocked.",
      };
    }

    case "approval": {
      if (pending) {
        return { state: "waiting", what: [approvalControls(pending)],
          why: "The action waits here, possibly for hours, until the named role decides. Only that role can decide, and only once; the server enforces it." };
      }
      if (decided) {
        return { state: decided.status === "approved" ? "done" : "stopped",
          what: [`${words(decided.status)} by ${decided.decided_by} as ${roleName(decided.approver_role)}${decided.decision_note ? `: "${decided.decision_note}"` : "."}`],
          why: "The decision, who made it and why are written to the audit log before the action runs." };
      }
      return { state: "skipped",
        what: [ev["policy.decision"] ? "Not needed: the action is low risk. During the pilot an agent still reads the draft reply before it is sent." : "Not reached."],
        why: "Approvals are kept for actions that move money, change ownership or touch personal data, so people only review what matters." };
    }

    case "action": {
      const a = ["action.executed", "action.no_change", "action.handoff", "action.failed"].map((t) => ev[t]).find(Boolean);
      if (!a) {
        return { state: pending ? "waiting" : "skipped",
          what: [pending ? "Waiting for the approval above." : "No action taken."],
          why: "Nothing changes in any system until the rules, and where needed a person, allow it." };
      }
      const texts = {
        "action.executed": `Done through the billing tool: ${actionText(a.payload.action)}, refund ${a.payload.refund_id}, after ${a.payload.attempts} attempt(s).`,
        "action.no_change": "Nothing to change in any system. The draft reply goes to an agent.",
        "action.handoff": `${words(a.payload.action.action_type)} is prepared for an agent to complete in the source system.`,
        "action.failed": `The tool failed: ${a.payload.error}. Handed to a person.`,
      };
      const whys = {
        "action.executed": "Temporary errors are retried with growing waits, and an idempotency key means a retry can never refund twice.",
        "action.no_change": "Information requests never touch billing or the CRM.",
        "action.handoff": "In this version only refunds are automated. Other approved actions are handed to an agent with everything they need.",
        "action.failed": "Permanent errors aren't retried; a person takes over with the error in the log.",
      };
      return { state: a.event_type === "action.failed" ? "stopped" : "done",
        what: [texts[a.event_type]], why: whys[a.event_type] };
    }

    case "outcome":
      return {
        state: detail.request.status === "needs_human" ? "stopped" : detail.request.status === "awaiting_approval" ? "waiting" : "done",
        what: [
          el("p", {}, `Final status: ${STATUS_LABEL[detail.request.status]}.`),
          human ? el("p", {}, `Reason: ${human.payload.reason}`) : null,
          triage && detail.request.status !== "needs_human"
            ? el("div", { class: "draft" }, triage.draft_reply)
            : el("p", {}, "No reply is drafted for the customer: a person takes it from here."),
          el("ul", { class: "timeline" }, audit.map(timelineItem)),
        ],
        why: "During the pilot an agent reviews every reply before it is sent. Every stage above was read from this audit log, which compliance can open for any request.",
      };
  }
  return { state: "skipped", what: [], why: "" };
}

function approvalControls(approval) {
  const role = roleName(approval.approver_role);
  const decide = async (decision) => {
    try {
      await api(`/approvals/${approval.id}/decision`, {
        method: "POST",
        headers: { "X-Role": approval.approver_role },
        body: JSON.stringify({
          decision,
          decided_by: "Demo visitor",
          note: decision === "approve" ? "Checked and approved in the guided demo" : "Rejected in the guided demo",
        }),
      });
      await refreshRun(tour.active);
    } catch (error) {
      toast(error.message);
    }
  };
  return el("div", { class: "approval" },
    el("p", {}, `${actionText(approval.action)} is waiting for the ${role}.`),
    el("p", { class: "hint" }, `In this demo you can act as the ${role}. In production the role would come from the person's sign-in.`),
    el("div", { class: "actions" },
      el("button", { class: "approve", onclick: () => decide("approve") }, `Approve as ${role}`),
      el("button", { class: "reject", onclick: () => decide("reject") }, "Reject")),
  );
}

async function refreshRun(caseId) {
  const run = tour.runs[caseId];
  const id = run.detail.request.id;
  [run.detail, run.audit] = await Promise.all([api(`/requests/${id}`), api(`/requests/${id}/audit`)]);
  renderTour();
}

async function runCase(c) {
  const button = $("case-run");
  if (button) button.disabled = true;
  try {
    const created = await api("/requests", {
      method: "POST",
      body: JSON.stringify({ channel: "email", customer_email: c.email, subject: c.subject, body: c.body }),
    });
    const audit = await api(`/requests/${created.request.id}/audit`);
    tour.runs[c.id] = { detail: created, audit, stage: 0 };
    renderTour();
  } catch (error) {
    toast(error.message);
    if (button) button.disabled = false;
  }
}

function renderTabs() {
  $("case-tabs").replaceChildren(...CASES.map((c) =>
    el("button", {
      role: "tab",
      "aria-selected": String(c.id === tour.active),
      onclick: () => { tour.active = c.id; renderTour(); },
    }, c.tab)));
}

function renderTour() {
  renderTabs();
  const c = CASES.find((x) => x.id === tour.active);
  const run = tour.runs[c.id];
  const intro = el("div", { class: "case-intro" },
    el("div", {},
      el("h2", {}, c.title),
      el("p", { class: "expect" }, `What to watch for: ${c.expect}`)),
    el("button", { id: "case-run", class: "primary", onclick: () => runCase(c) }, run ? "Run it again" : "Run this case"));

  if (!run) {
    $("case-panel").replaceChildren(
      intro,
      el("h3", {}, "The customer's message"),
      el("div", { class: "message" }, `From ${c.email}\n${c.subject}\n\n${c.body}`),
      el("p", { class: "hint" }, "Press \"Run this case\" to send it through the real pipeline, then step through each stage."),
    );
    return;
  }

  const stages = STAGES.map(([key, label]) => ({ key, label, ...buildStage(key, run) }));
  const current = stages[run.stage];
  const go = (i) => { run.stage = Math.max(0, Math.min(stages.length - 1, i)); renderTour(); };

  $("case-panel").replaceChildren(
    intro,
    el("ol", { class: "stepper" }, stages.map((s, i) =>
      el("li", { class: `${s.state}${i === run.stage ? " current" : ""}`, onclick: () => go(i) }, `${i + 1}. ${s.label}`))),
    el("div", { class: "stage" },
      el("h3", {}, `${run.stage + 1}. ${current.label}`),
      el("div", { class: "label" }, "What happened"),
      el("div", { class: "what" }, current.what.filter(Boolean)),
      el("div", { class: "label" }, "Why"),
      el("p", { class: "why" }, current.why)),
    el("div", { class: "stage-nav" },
      el("button", { onclick: () => go(run.stage - 1), ...(run.stage === 0 ? { disabled: "" } : {}) }, "Back"),
      el("span", {}, `Stage ${run.stage + 1} of ${stages.length}`),
      el("button", { class: "primary", onclick: () => go(run.stage + 1), ...(run.stage === stages.length - 1 ? { disabled: "" } : {}) }, "Next stage")),
  );
}

function initViews() {
  $("views").addEventListener("click", (event) => {
    const view = event.target.dataset.view;
    if (!view) return;
    for (const b of $("views").children) b.classList.toggle("active", b === event.target);
    $("view-tour").hidden = view !== "tour";
    $("view-console").hidden = view !== "console";
    $("role").parentElement.hidden = view !== "console";
    if (view === "console") loadQueue();
  });
  $("role").parentElement.hidden = true;
}

initViews();
renderTour();
