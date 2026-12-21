# Test run — n8n 2.50.16, local mock services

All six scenarios were posted to the live webhook. External APIs were replaced by `mock_services.py`; every call it received is in `requests.jsonl`.

| Test case | Webhook reply | Downstream calls made |
|---|---|---|
| hot | 202 {"status": "received", "reference": "dana.whitfield@harborfreightlogistics.com", "next_ste | POST /v1/chat/completions; POST /crm/v3/objects/contacts/batch/upsert; POST /slack/hot-leads; POST /crm/v3/objects/tasks |
| warm | 202 {"status": "received", "reference": "raj@brightlanedental.com", "next_step": "Thanks! We w | POST /v1/chat/completions; POST /crm/v3/objects/contacts/batch/upsert; POST /slack/lead-review |
| nurture | 202 {"status": "received", "reference": "alexkim2003@gmail.com", "next_step": "Thanks! We will | POST /v1/chat/completions; POST /crm/v3/objects/contacts/batch/upsert; PUT /crm/v3/lists/123/memberships/add |
| invalid | 422 {"status": "rejected", "reasons": ["invalid email"]} | none (rejected before any API call) |
| bot | 422 {"status": "rejected", "reasons": ["disposable email domain", "honeypot field filled (bot) | none (rejected before any API call) |
| ai-down | 202 {"status": "received", "reference": "morgan@aifail-co.com", "next_step": "Our team will co | POST /v1/chat/completions ×3; POST /crm/v3/objects/contacts/batch/upsert; POST /slack/hot-leads; POST /crm/v3/objects/tasks |
