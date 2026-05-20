import os, requests, json, urllib.parse, warnings
warnings.filterwarnings('ignore')

BASE = os.environ.get('CONFLUENCE_BASE_URL', 'https://your-confluence.example.com/rest/api')
HDR  = {'Authorization': f'Bearer {os.environ.get("CONFLUENCE_TOKEN", "")}', 'Content-Type': 'application/json'}

keywords = ['ALICS VM', 'ALICS firewall', 'ALICS site PM', 'ALICS setup', 'ALICS deployment', 'ALICS request', 'ALICS onboard']
for kw in keywords:
    cql = f'space=MODTO AND text~"{kw}"'
    r = requests.get(f'{BASE}/content/search', params={'cql': cql, 'limit': 5}, headers=HDR, verify=False, timeout=15)
    results = r.json().get('results', [])
    if results:
        print(f'\n--- [{kw}] ---')
        for p in results:
            print(f'  [{p["id"]}] {p["title"]}')
    else:
        print(f'[{kw}] — 无结果')

# Also list all ALICS pages
print('\n\n=== All pages with ALICS in title ===')
cql2 = 'space=MODTO AND title~"ALICS"'
r2 = requests.get(f'{BASE}/content/search', params={'cql': cql2, 'limit': 20}, headers=HDR, verify=False, timeout=15)
for p in r2.json().get('results', []):
    print(f'  [{p["id"]}] {p["title"]}')
