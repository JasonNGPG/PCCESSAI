import os, requests, warnings, re
warnings.filterwarnings('ignore')

BASE = os.environ.get('CONFLUENCE_BASE_URL', 'https://your-confluence.example.com/rest/api')
HDR  = {'Authorization': f'Bearer {os.environ.get("CONFLUENCE_TOKEN", "")}', 'Content-Type': 'application/json'}

def strip_html(html):
    text = re.sub(r'<[^>]+>', ' ', html or '')
    text = text.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"').replace('&#39;', "'")
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    return '\n'.join(lines)

# Get full content of the main guide page
r = requests.get(f'{BASE}/content/357471939', params={'expand': 'body.storage'}, headers=HDR, verify=False, timeout=20)
body = r.json().get('body', {}).get('storage', {}).get('value', '')
text = strip_html(body)
print(f'FULL PAGE: The Guide of ALICS VM Management at GC PD')
print(f'URL: {BASE.rsplit("/rest/api", 1)[0]}/pages/viewpage.action?pageId=357471939')
print('='*60)
print(text)  # print all

# Also check children pages
print('\n\n=== Children of 357471939 ===')
r2 = requests.get(f'{BASE}/content/357471939/child/page', headers=HDR, verify=False, timeout=15)
for p in r2.json().get('results', []):
    print(f'  [{p["id"]}] {p["title"]}')
