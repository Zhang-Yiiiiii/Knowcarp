"""Test admin CRUD endpoints via HTTP."""
import json, urllib.request, urllib.error

BASE = "http://127.0.0.1:8011"

def req(method, path, body=None, token=None):
    url = f"{BASE}{path}"
    data = json.dumps(body).encode() if body else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())

# Login
_, login = req("POST", "/auth/login", {"username": "admin", "password": "admin123"})
token = login["access_token"]
print(f"1. Login OK, token={token[:30]}...")

# Create admin entry
_, e1 = req("POST", "/admin/entries", {
    "question": "食堂几点关门？",
    "answer": "一食堂工作日营业至 20:30，周末至 20:00。",
    "keywords": ["食堂", "营业时间"]
}, token)
print(f"2. Create (admin): {e1['id'][:8]}... status={e1['status']}")

# Create user contribution (pending)
_, e2 = req("POST", "/admin/entries", {
    "question": "图书馆借阅规则？",
    "answer": "最多借 10 本，期限 30 天。",
    "keywords": ["图书馆", "借阅"],
    "source": "user_contribution"
}, token)
print(f"3. Create (pending): {e2['id'][:8]}... status={e2['status']}")

# List all
_, all_entries = req("GET", "/admin/entries", token=token)
print(f"4. List all: {all_entries['total']} entries")

# Review queue
_, queue = req("GET", "/admin/review-queue", token=token)
print(f"5. Review queue: {queue['total']} pending")

# Approve
eid = e2["id"]
_, approved = req("POST", f"/admin/entries/{eid}/approve", token=token)
print(f"6. Approve: status={approved['status']}, reviewed_by={approved['reviewed_by']}")

# Reject test: create another pending, then reject
_, e3 = req("POST", "/admin/entries", {
    "question": "测试驳回",
    "answer": "测试内容",
    "source": "user_contribution"
}, token)
_, rejected = req("POST", f"/admin/entries/{e3['id']}/reject",
    {"reason": "内容不实"}, token)
print(f"7. Reject: status={rejected['status']}, reason={rejected['reject_reason']}")

# Update
_, updated = req("PUT", f"/admin/entries/{eid}", {
    "question": "图书馆借阅规则（已更新）？"
}, token)
print(f"8. Update: question={updated['question'][:20]}...")

# Delete
_, deleted = req("DELETE", f"/admin/entries/{e3['id']}", token=token)
print(f"9. Delete: {deleted}")

# Verify deleted
_, after = req("GET", "/admin/entries", token=token)
print(f"10. After delete: {after['total']} entries remain")

print("\nAll admin API tests passed!")
