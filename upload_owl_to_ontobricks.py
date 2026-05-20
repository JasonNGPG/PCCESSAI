"""
将本地 ess_mvp_ontology.owl 上传到 OntoBricks QA 环境。
运行：python upload_owl_to_ontobricks.py
"""
import requests
import warnings
import json
from pathlib import Path

warnings.filterwarnings("ignore")

QA = os.environ.get("ONTOBRICKS_QA_URL", "https://your-ontobricks.example.com")
OWL_PATH = Path("ess_mvp_owl_db/ess_mvp_ontology.owl")

s = requests.Session()
s.verify = False

# Step 1: 获取 CSRF token
s.get(QA)
csrf = s.cookies.get("csrf_token", "")
print(f"[1] CSRF token: {csrf[:20]}...")

# Step 2: 读取本地 OWL
owl_content = OWL_PATH.read_text(encoding="utf-8")
print(f"[2] OWL file size: {len(owl_content)} chars")

# Step 3: 解析 OWL → OntoBricks session
r = s.post(
    f"{QA}/ontology/parse-owl",
    headers={"Content-Type": "application/json", "X-CSRF-Token": csrf},
    json={"content": owl_content},
    timeout=30,
)
data = r.json()
if not data.get("success"):
    print("Parse failed:", data)
    exit(1)

ontology = data["ontology"]
classes = ontology.get("classes", [])
properties = ontology.get("properties", [])
stats = data.get("stats", {})

print(f"[3] Parse OK — {stats}")
print(f"\nClasses ({len(classes)}):")
for c in classes:
    print(f"  - {c['name']}")
print(f"\nProperties ({len(properties)}):")
for p in properties:
    dom = p.get("domain", "").split("#")[-1]
    rng = p.get("range", "").split("#")[-1]
    print(f"  - {p['name']}  ({dom} -> {rng})")

# Step 4: 将本体结构保存到 session（命名为 PCC_ESS_MVP）
save_payload = {
    "name": "PCC_ESS_MVP",
    "base_uri": "http://pcc-ess.local/ontology/mvp#",
    "classes": classes,
    "properties": properties,
}
r2 = s.post(
    f"{QA}/ontology/save",
    headers={"Content-Type": "application/json", "X-CSRF-Token": csrf},
    json=save_payload,
    timeout=15,
)
print(f"\n[4] Save-to-session: {r2.status_code} — {r2.json()}")

# Step 5: 验证 session 中已加载
r3 = s.get(f"{QA}/session-status", timeout=10)
print(f"\n[5] Session status: {json.dumps(r3.json(), ensure_ascii=False, indent=2)}")
