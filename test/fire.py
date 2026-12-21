import json, urllib.request, time, sys
leads = json.load(open("sample_leads.json")); res = []
for l in leads:
    req = urllib.request.Request("http://127.0.0.1:5678/webhook/inbound-lead", data=json.dumps(l["payload"]).encode(), headers={"Content-Type": "application/json"}, method="POST")
    t = time.time()
    try:
        r = urllib.request.urlopen(req, timeout=90); code, body = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        code, body = e.code, e.read().decode()
    res.append({"case": l["case"], "status": code, "seconds": round(time.time() - t, 2), "response": json.loads(body) if body.startswith("{") else body})
    print(l["case"], code, round(time.time() - t, 2), body[:160])
json.dump(res, open("webhook_responses.json", "w"), indent=1)
