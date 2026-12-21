"""P7 — n8n workflow: inbound lead → validate → AI qualification → HubSpot upsert → tiered routing (Slack / task / nurture).
Writes the importable workflow JSON. With --mock BASE it points every external call at a local mock server for testing."""
import json, sys, uuid, hashlib, argparse

ap = argparse.ArgumentParser()
ap.add_argument("out")
ap.add_argument("--mock", default=None, help="base URL of mock server, e.g. http://127.0.0.1:8787")
ap.add_argument("--cred-ids", default="openaiCred01,hubspotCred01")
a = ap.parse_args()
oid, hid = a.cred_ids.split(",")
U = lambda s: str(uuid.UUID(hashlib.md5(s.encode()).hexdigest()))
M = a.mock

CONFIG = {
    "openaiBaseUrl": f"{M}/v1" if M else "https://api.openai.com/v1",
    "openaiModel": "gpt-4o-mini",
    "hubspotBaseUrl": M if M else "https://api.hubapi.com",
    "slackWebhookUrl": f"{M}/slack/hot-leads" if M else "https://hooks.slack.com/services/REPLACE/ME/PLEASE",
    "slackReviewWebhookUrl": f"{M}/slack/lead-review" if M else "https://hooks.slack.com/services/REPLACE/ME/TOO",
    "hubspotNurtureListId": "123",
    "hubspotOwnerId": "45678901",
    "hotThreshold": 75,
    "warmThreshold": 45,
    "companyName": "Northwind Analytics",
}

NORMALIZE_JS = r"""
// Clean the form payload, reject spam/invalid leads, and compute a transparent rule-based score (0–100).
const FREE = ['gmail.com','yahoo.com','hotmail.com','outlook.com','icloud.com','aol.com','proton.me','protonmail.com'];
const DISPOSABLE = ['mailinator.com','10minutemail.com','guerrillamail.com','tempmail.com','yopmail.com'];
const out = [];
for (const item of $('Lead Form Webhook').all()) {   // read the raw form post (Config replaced the item data)
  const b = item.json.body || item.json;
  const s = v => (v === undefined || v === null) ? '' : String(v).trim();
  const email = s(b.email).toLowerCase();
  const [first, ...rest] = s(b.name).split(/\s+/);
  const domain = email.includes('@') ? email.split('@')[1] : '';
  const reasons = [];
  if (!/^[^\s@]+@[^\s@]+\.[a-z]{2,}$/.test(email)) reasons.push('invalid email');
  if (DISPOSABLE.includes(domain)) reasons.push('disposable email domain');
  if (s(b.website_hp)) reasons.push('honeypot field filled (bot)');
  if (s(b.message).length < 10) reasons.push('message too short');
  if (/(seo services|backlinks|crypto|casino|loan offer)/i.test(s(b.message))) reasons.push('spam keywords');

  // ---- rule-based score (explainable) ----
  let score = 0; const why = [];
  const isFree = FREE.includes(domain);
  if (!isFree && domain) { score += 20; why.push('+20 company email'); }
  const title = s(b.job_title).toLowerCase();
  if (/(founder|owner|ceo|cfo|coo|cto|chief|vp|vice president|director|head of|partner)/.test(title)) { score += 25; why.push('+25 decision-maker title'); }
  else if (/(manager|lead|principal)/.test(title)) { score += 12; why.push('+12 manager title'); }
  const size = { '1-10': 5, '11-50': 12, '51-200': 20, '201-1000': 25, '1000+': 25 }[s(b.company_size)] || 0;
  if (size) { score += size; why.push(`+${size} company size ${s(b.company_size)}`); }
  const budget = { 'under-1k': 0, '1k-5k': 10, '5k-20k': 20, '20k+': 30 }[s(b.budget)] || 0;
  if (budget) { score += budget; why.push(`+${budget} budget ${s(b.budget)}`); }
  if (s(b.timeline) === 'asap' || s(b.timeline) === 'this-month') { score += 10; why.push('+10 urgent timeline'); }
  out.push({ json: {
    email, firstName: first || '', lastName: rest.join(' '), company: s(b.company), jobTitle: s(b.job_title),
    companySize: s(b.company_size), budget: s(b.budget), timeline: s(b.timeline), message: s(b.message).slice(0, 2000),
    source: s(b.utm_source) || 'website', emailDomain: domain, isFreeEmail: isFree,
    ruleScore: Math.min(100, score), ruleReasons: why, isValid: reasons.length === 0, rejectReasons: reasons,
    receivedAt: new Date().toISOString(),
  }});
}
return out;
"""

SCORE_JS = r"""
// Blend the rule score with the AI fit score, pick a tier, and prepare the CRM payload.
// If the AI call failed, fall back to the rule score alone so no lead is ever lost.
const cfg = $('Config').first().json;
const leads = $('Normalize & Validate').all().filter(i => i.json.isValid);
const out = [];
$input.all().forEach((item, idx) => {
  const lead = leads[idx].json;
  let ai = null, aiError = null;
  try {
    const content = item.json.choices?.[0]?.message?.content;
    ai = content ? JSON.parse(content) : null;
    if (!ai || typeof ai.fit_score !== 'number') throw new Error('missing fit_score');
  } catch (e) { aiError = item.json.error?.message || e.message; ai = null; }
  const score = ai ? Math.round(0.5 * lead.ruleScore + 0.5 * Math.max(0, Math.min(100, ai.fit_score))) : lead.ruleScore;
  const flags = ai?.red_flags || [];
  let tier = score >= cfg.hotThreshold ? 'Hot' : score >= cfg.warmThreshold ? 'Warm' : 'Nurture';
  if (flags.some(f => /(student|job seeker|competitor|vendor pitch)/i.test(f))) tier = 'Nurture';
  const lifecycle = { Hot: 'salesqualifiedlead', Warm: 'marketingqualifiedlead', Nurture: 'lead' }[tier];
  out.push({ json: {
    ...lead, finalScore: score, tier, aiUsed: !!ai, aiError,
    aiSummary: ai?.summary || 'AI qualification unavailable — scored by rules only.',
    aiUseCase: ai?.use_case || '', aiIntent: ai?.intent || '', aiReplyDraft: ai?.reply_draft || '', aiRedFlags: flags,
    hubspotProperties: {
      email: lead.email, firstname: lead.firstName, lastname: lead.lastName, company: lead.company,
      jobtitle: lead.jobTitle, lifecyclestage: lifecycle, hs_lead_status: 'NEW', hubspot_owner_id: tier === 'Hot' ? cfg.hubspotOwnerId : '',
      lead_score_ai: score, lead_tier: tier, ai_summary: (ai?.summary || '').slice(0, 500), lead_source_detail: lead.source,
    },
  }});
});
return out;
"""


def node(name, typ, ver, params, pos, **extra):
    n = {"parameters": params, "id": U(name), "name": name, "type": typ, "typeVersion": ver, "position": pos}
    n.update(extra)
    return n

cfg_expr = lambda k: f"$('Config').first().json.{k}"
assign = [{"id": U("cfg" + k), "name": k, "value": v, "type": "number" if isinstance(v, (int, float)) else "string"} for k, v in CONFIG.items()]
cond = lambda left, right, op, typ="string": {"id": U(left + str(right) + op), "leftValue": left, "rightValue": right,
                                              "operator": {"type": typ, "operation": op, **({"singleValue": True} if op in ("true", "false") else {})}}
cond_block = lambda conds: {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "strict", "version": 2},
                            "conditions": conds, "combinator": "and"}

ai_body = ("={{ JSON.stringify({ model: " + cfg_expr("openaiModel") + ", temperature: 0, response_format: { type: 'json_object' }, messages: ["
           "{ role: 'system', content: 'You qualify inbound leads for ' + " + cfg_expr("companyName") + " + ', a data analytics consultancy (BI dashboards, data pipelines, AI automation) for companies with 10–1000 staff. '"
           " + 'Return ONLY JSON with keys: fit_score (0-100 integer: how well the lead matches our ideal customer and how clear the buying intent is), '"
           " + 'intent (high|medium|low), use_case (short phrase), summary (one sentence for a sales rep), '"
           " + 'reply_draft (2-3 friendly sentences replying to the lead, no prices, no promises), red_flags (array of short strings, e.g. student, job seeker, vendor pitch, vague request).' },"
           "{ role: 'user', content: JSON.stringify({ name: $json.firstName + ' ' + $json.lastName, company: $json.company, job_title: $json.jobTitle, "
           "company_size: $json.companySize, budget: $json.budget, timeline: $json.timeline, email_domain: $json.emailDomain, message: $json.message }) }"
           "] }) }}")
hub_body = "={{ JSON.stringify({ inputs: [{ idProperty: 'email', id: $json.email, properties: $json.hubspotProperties }] }) }}"
slack_hot = ("={{ JSON.stringify({ text: ':fire: Hot lead: ' + $('Score & Route').item.json.firstName + ' ' + $('Score & Route').item.json.lastName + ' (' + $('Score & Route').item.json.jobTitle + ', ' + $('Score & Route').item.json.company + ')', "
             "blocks: [ { type: 'section', text: { type: 'mrkdwn', text: '*:fire: Hot lead — score ' + $('Score & Route').item.json.finalScore + '/100*\\n*' + $('Score & Route').item.json.firstName + ' ' + $('Score & Route').item.json.lastName + '* · ' + $('Score & Route').item.json.jobTitle + ' at *' + $('Score & Route').item.json.company + '*\\n' + $('Score & Route').item.json.aiSummary } }, "
             "{ type: 'context', elements: [ { type: 'mrkdwn', text: 'Budget: ' + $('Score & Route').item.json.budget + ' · Timeline: ' + $('Score & Route').item.json.timeline + ' · ' + $('Score & Route').item.json.email + ' · Follow-up task created in HubSpot (due in 2 hours)' } ] } ] }) }}")
task_body = ("={{ JSON.stringify({ properties: { hs_task_subject: 'Call hot lead: ' + $('Score & Route').item.json.firstName + ' ' + $('Score & Route').item.json.lastName + ' (' + $('Score & Route').item.json.company + ')', "
             "hs_task_body: $('Score & Route').item.json.aiSummary, hs_task_priority: 'HIGH', hs_task_status: 'NOT_STARTED', hs_task_type: 'CALL', "
             "hs_timestamp: new Date(Date.now() + 2*60*60*1000).toISOString(), hubspot_owner_id: " + cfg_expr("hubspotOwnerId") + " }, "
             "associations: [{ to: { id: $('Upsert HubSpot Contact').item.json.results[0].id }, types: [{ associationCategory: 'HUBSPOT_DEFINED', associationTypeId: 204 }] }] }) }}")
slack_review = ("={{ JSON.stringify({ text: 'Warm lead to review: ' + $('Score & Route').item.json.email, blocks: [ "
                "{ type: 'section', text: { type: 'mrkdwn', text: '*Warm lead — score ' + $('Score & Route').item.json.finalScore + '/100*: ' + $('Score & Route').item.json.firstName + ' ' + $('Score & Route').item.json.lastName + ', ' + $('Score & Route').item.json.company + '\\n' + $('Score & Route').item.json.aiSummary } }, "
                "{ type: 'section', text: { type: 'mrkdwn', text: '*Suggested reply (edit before sending):*\\n>' + $('Score & Route').item.json.aiReplyDraft } } ] }) }}")
nurture_body = "={{ JSON.stringify([ $('Upsert HubSpot Contact').item.json.results[0].id ]) }}"
resp_ok = "={{ JSON.stringify({ status: 'received', reference: $json.email, next_step: $json.tier === 'Hot' ? 'Our team will contact you within 2 business hours.' : 'Thanks! We will be in touch shortly.' }) }}"
resp_bad = "={{ JSON.stringify({ status: 'rejected', reasons: $json.rejectReasons }) }}"

H = lambda cred_id, cred_name: {"httpHeaderAuth": {"id": cred_id, "name": cred_name}}
http = lambda url, body, cred=None, extra_opts=None: {
    "method": "POST", "url": url,
    **({"authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth"} if cred else {}),
    "sendBody": True, "specifyBody": "json", "jsonBody": body, "options": {"timeout": 20000, **(extra_opts or {})}}

nodes = [
    node("Lead Form Webhook", "n8n-nodes-base.webhook", 2, {"httpMethod": "POST", "path": "inbound-lead", "responseMode": "responseNode", "options": {}}, [0, 300], webhookId=U("webhook")),
    node("Config", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": assign}, "options": {}}, [220, 300]),
    node("Normalize & Validate", "n8n-nodes-base.code", 2, {"jsCode": NORMALIZE_JS.strip()}, [440, 300]),
    node("Valid lead?", "n8n-nodes-base.if", 2.2, {"conditions": cond_block([cond("={{ $json.isValid }}", "", "true", "boolean")]), "options": {}}, [660, 300]),
    node("Respond: rejected", "n8n-nodes-base.respondToWebhook", 1.1, {"respondWith": "json", "responseBody": resp_bad, "options": {"responseCode": 422}}, [880, 500]),
    node("AI Qualify (OpenAI)", "n8n-nodes-base.httpRequest", 4.2, http("={{ " + cfg_expr("openaiBaseUrl") + " }}/chat/completions", ai_body, True),
         [880, 200], credentials=H(oid, "OpenAI API key"), retryOnFail=True, maxTries=3, waitBetweenTries=2000, onError="continueRegularOutput"),
    node("Score & Route", "n8n-nodes-base.code", 2, {"jsCode": SCORE_JS.strip()}, [1100, 200]),
    node("Respond: accepted", "n8n-nodes-base.respondToWebhook", 1.1, {"respondWith": "json", "responseBody": resp_ok, "options": {"responseCode": 202}}, [1320, 200]),
    node("Upsert HubSpot Contact", "n8n-nodes-base.httpRequest", 4.2, http("={{ " + cfg_expr("hubspotBaseUrl") + " }}/crm/v3/objects/contacts/batch/upsert", hub_body, True),
         [1540, 200], credentials=H(hid, "HubSpot private app token"), retryOnFail=True, maxTries=3, waitBetweenTries=3000),
    node("Route by Tier", "n8n-nodes-base.switch", 3.2, {"rules": {"values": [
        {"conditions": cond_block([cond("={{ $('Score & Route').item.json.tier }}", t, "equals")]), "renameOutput": True, "outputKey": t}
        for t in ("Hot", "Warm", "Nurture")]}, "options": {}}, [1760, 200]),
    node("Slack: hot lead alert", "n8n-nodes-base.httpRequest", 4.2, http("={{ " + cfg_expr("slackWebhookUrl") + " }}", slack_hot), [1980, 0]),
    node("HubSpot: follow-up task", "n8n-nodes-base.httpRequest", 4.2, http("={{ " + cfg_expr("hubspotBaseUrl") + " }}/crm/v3/objects/tasks", task_body, True),
         [2200, 0], credentials=H(hid, "HubSpot private app token"), retryOnFail=True, maxTries=3, waitBetweenTries=3000),
    node("Slack: review AI reply", "n8n-nodes-base.httpRequest", 4.2, http("={{ " + cfg_expr("slackReviewWebhookUrl") + " }}", slack_review), [1980, 200]),
    node("HubSpot: add to nurture list", "n8n-nodes-base.httpRequest", 4.2,
         {**http("={{ " + cfg_expr("hubspotBaseUrl") + " }}/crm/v3/lists/{{ " + cfg_expr("hubspotNurtureListId") + " }}/memberships/add", nurture_body, True), "method": "PUT"},
         [1980, 400], credentials=H(hid, "HubSpot private app token"), retryOnFail=True, maxTries=3, waitBetweenTries=3000),
]
notes = [
    ("## 1 · Capture & clean\nForm posts to the webhook. Email is normalised, bots and spam are rejected (422), and a transparent rule score is calculated.", [-60, 80], 700, 400, 7),
    ("## 2 · AI qualification\nOpenAI returns a fit score, intent, one-line summary and a reply draft as JSON. If the call fails after 3 retries the lead is scored on rules alone — nothing is lost.", [820, -20], 460, 380, 5),
    ("## 3 · CRM & routing\nThe form gets an instant reply, the contact is upserted in HubSpot (deduped by email), then:\n- **Hot** → Slack alert + call task for the owner\n- **Warm** → AI reply draft sent to Slack for a human to approve\n- **Nurture** → added to the nurture list", [1300, -220], 1120, 820, 4),
]
for i, (txt, pos, w, h, color) in enumerate(notes):
    nodes.append(node(f"Sticky Note {i + 1}", "n8n-nodes-base.stickyNote", 1, {"content": txt, "height": h, "width": w, "color": color}, pos))

c = lambda *targets: {"main": [[{"node": t, "type": "main", "index": 0} for t in grp] for grp in targets]}
connections = {
    "Lead Form Webhook": c(["Config"]), "Config": c(["Normalize & Validate"]), "Normalize & Validate": c(["Valid lead?"]),
    "Valid lead?": c(["AI Qualify (OpenAI)"], ["Respond: rejected"]), "AI Qualify (OpenAI)": c(["Score & Route"]),
    "Score & Route": c(["Respond: accepted"]), "Respond: accepted": c(["Upsert HubSpot Contact"]),
    "Upsert HubSpot Contact": c(["Route by Tier"]),
    "Route by Tier": c(["Slack: hot lead alert"], ["Slack: review AI reply"], ["HubSpot: add to nurture list"]),
    "Slack: hot lead alert": c(["HubSpot: follow-up task"]),
}
wf = {"name": "Inbound Lead → AI Qualification → HubSpot + Slack", "nodes": nodes, "connections": connections,
      "settings": {"executionOrder": "v1", "saveDataErrorExecution": "all", "saveDataSuccessExecution": "all", "timezone": "America/New_York"},
      "pinData": {}, "active": False, "meta": {"templateCredsSetupCompleted": False}, "tags": [], "id": "LeadPipeline0001"}
json.dump(wf, open(a.out, "w"), indent=2)
print("wrote", a.out, len(nodes), "nodes")
