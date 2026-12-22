# n8n AI Lead Qualification & HubSpot/Slack Routing

By **Sarthak Anand**

> **Sample project with synthetic data.** The company and all lead data are fictional.

![n8n AI Lead Qualification & HubSpot/Slack Routing](screenshots/n8n_editor.png)

A production-style n8n workflow for a B2B services company. Every website form submission is cleaned,
checked for spam, scored by rules **and** by OpenAI, saved to HubSpot, and routed:

| Tier | Rule | What happens |
|---|---|---|
| Hot | score ≥ 75 | Slack alert to sales + HubSpot call task for the owner, due in 2 hours |
| Warm | 45–74 | AI-drafted reply posted to Slack for a human to approve |
| Nurture | < 45, or AI flags student / job seeker / vendor pitch | Added to the HubSpot nurture list |
| Rejected | invalid email, disposable domain, honeypot, spam words | Form gets HTTP 422; nothing reaches the CRM |

The form always gets an answer in well under a second; CRM and Slack work continues after the reply.
If OpenAI fails 3 times, the lead is scored on rules alone — no lead is lost.

*Portfolio sample: the company and all lead data are fictional.*

## Files
| File | What it is |
|---|---|
| `lead_pipeline.workflow.json` | The workflow — import into n8n (Workflows → Import from file) |
| `error_alerts.workflow.json` | Error-trigger workflow that posts failures to Slack |
| `test/` | Mock OpenAI/HubSpot/Slack server, 6 sample leads, test script, raw request log |
| `TEST_RESULTS.md` | Result of the end-to-end test run |
| `screenshots/` | n8n editor and a real execution of a hot lead |

## Set up
1. Import both workflow files.
2. Create two **Header Auth** credentials: `OpenAI API key` (`Authorization: Bearer sk-…`) and
   `HubSpot private app token` (`Authorization: Bearer pat-…`, scopes: contacts, tasks, lists).
3. Open the **Config** node and set the Slack incoming-webhook URLs, nurture list ID, sales owner ID and thresholds.
4. In HubSpot, create contact properties `lead_score_ai` (number), `lead_tier`, `ai_summary`, `lead_source_detail` (text).
5. In the workflow settings, choose *Lead Pipeline — Error Alerts* as the error workflow, then publish.
6. Point your form (Webflow, WordPress, Typeform, etc.) at the production webhook URL `/webhook/inbound-lead`.

## Test it without real accounts
```bash
python test/mock_services.py 8787 test/requests.jsonl      # fake OpenAI, HubSpot, Slack
python test/build_workflow.py wf.test.json --mock http://127.0.0.1:8787   # copy wired to the mocks
# import wf.test.json + test/credentials.test.json into n8n, publish it, then:
python test/fire.py                                          # posts the 6 sample leads
```
Tested on n8n 2.50.16.

## About `test/credentials.test.json`

This file holds **fake tokens for the local mock server only** (`test/mock_services.py`). It contains no real API keys. Use your own n8n credentials for real accounts.

Full write-up: [Case_Study.pdf](Case_Study.pdf).

## Copyright

© 2026 Sarthak Anand. All rights reserved. Published for viewing only: please do not copy, reuse or present any part of it as your own. See [LICENSE](LICENSE).
