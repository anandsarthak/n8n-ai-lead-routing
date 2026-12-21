"""Local stand-ins for OpenAI, HubSpot and Slack so the workflow can be tested end to end without real accounts.
Every request is appended to requests.jsonl for assertions."""
import json, re, sys
from http.server import BaseHTTPRequestHandler, HTTPServer

LOG = sys.argv[2] if len(sys.argv) > 2 else "requests.jsonl"

def ai_reply(lead):
    msg = (lead.get("message") or "").lower(); title = (lead.get("job_title") or "").lower()
    fit, flags, intent = 50, [], "medium"
    if re.search(r"dashboard|power bi|tableau|pipeline|warehouse|automation|reporting", msg): fit += 25; intent = "high"
    if re.search(r"student|assignment|thesis|internship", msg + title): fit = 10; flags.append("student"); intent = "low"
    if re.search(r"we offer|our agency|partnership opportunity", msg): fit = 5; flags.append("vendor pitch"); intent = "low"
    if lead.get("budget") == "20k+": fit += 15
    fit = max(0, min(100, fit))
    return {"fit_score": fit, "intent": intent, "use_case": "BI dashboards & reporting automation" if fit > 50 else "unclear",
            "summary": f"{lead.get('job_title') or 'Contact'} at {lead.get('company') or 'unknown company'} wants help with: {lead.get('message', '')[:80]}",
            "reply_draft": "Thanks for reaching out! Happy to help — could you share which tools you use today and when you'd like to start?",
            "red_flags": flags}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, obj):
        body = json.dumps(obj).encode() if not isinstance(obj, str) else obj.encode()
        self.send_response(code); self.send_header("Content-Type", "application/json" if not isinstance(obj, str) else "text/plain")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def _handle(self):
        n = int(self.headers.get("Content-Length", 0)); raw = self.rfile.read(n).decode() if n else ""
        try: body = json.loads(raw)
        except Exception: body = raw
        rec = {"method": self.command, "path": self.path, "auth": self.headers.get("Authorization"), "body": body}
        open(LOG, "a").write(json.dumps(rec) + "\n")
        p = self.path
        if p.startswith("/v1/chat/completions"):
            lead = json.loads(body["messages"][1]["content"])
            if "aifail" in (lead.get("email_domain") or "") or "AIFAIL" in (lead.get("message") or ""):
                return self._send(500, {"error": {"message": "mock upstream error"}})
            return self._send(200, {"id": "chatcmpl-mock", "object": "chat.completion",
                                    "choices": [{"index": 0, "message": {"role": "assistant", "content": json.dumps(ai_reply(lead))}, "finish_reason": "stop"}]})
        if p.startswith("/crm/v3/objects/contacts/batch/upsert"):
            email = body["inputs"][0]["id"]
            return self._send(200, {"status": "COMPLETE", "results": [{"id": str(abs(hash(email)) % 10**8), "properties": body["inputs"][0]["properties"], "new": True}]})
        if p.startswith("/crm/v3/objects/tasks"):
            return self._send(201, {"id": "task-1", "properties": body.get("properties", {})})
        if "/memberships/add" in p:
            return self._send(200, {"recordIdsAdded": body, "recordIdsMissing": []})
        if p.startswith("/slack/"):
            return self._send(200, "ok")
        return self._send(404, {"error": "unknown path " + p})
    do_POST = do_PUT = _handle

HTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 8787), H).serve_forever()
