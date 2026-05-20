import os, requests, warnings
warnings.filterwarnings('ignore')

BASE = os.environ.get('CONFLUENCE_BASE_URL', 'https://your-confluence.example.com/rest/api')
HDR  = {'Authorization': f'Bearer {os.environ.get("CONFLUENCE_TOKEN", "")}', 'Content-Type': 'application/json'}

import re
def strip_html(html):
    text = re.sub(r'<[^>]+>', '', html or '')
    text = text.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"')
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    return '\n'.join(lines)

pages = [
    ('357471939', 'The Guide of ALICS VM Management at GC PD'),
    ('378101330', '02 - ALICS VM Governance'),
    ('383261581', 'Ongoing Application Management and VM Management'),
    ('368724391', 'How to use ALICS Portal'),
]

for pid, title in pages:
    r = requests.get(f'{BASE}/content/{pid}', params={'expand': 'body.storage'}, headers=HDR, verify=False, timeout=20)
    body = r.json().get('body', {}).get('storage', {}).get('value', '')
    print(f'\n\n{"="*60}')
    print(f'PAGE: {title}  (ID:{pid})')
    print(f'URL: {BASE.rsplit("/rest/api", 1)[0]}/pages/viewpage.action?pageId={pid}')
    print('='*60)
    print(strip_html(body)[:3000])
