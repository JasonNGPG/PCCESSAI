import os
import requests
import json
import warnings
import re
from html.parser import HTMLParser
from pathlib import Path

warnings.filterwarnings('ignore')

# 从 .env 文件加载环境变量（优先级低于已设置的系统变量）
_env_file = Path(__file__).parent / ".env"
if _env_file.exists():
    for _line in _env_file.read_text(encoding="utf-8").splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

API_TOKEN = os.environ.get("CONFLUENCE_TOKEN", "")
HEADERS = {'Authorization': f'Bearer {API_TOKEN}', 'Content-Type': 'application/json'}
BASE_URL = os.environ.get('CONFLUENCE_BASE_URL', 'https://your-confluence.example.com/rest/api')
HOME_PAGE_ID = os.environ.get('CONFLUENCE_HOME_PAGE_ID', '000000000')


class HTMLStripper(HTMLParser):
    def __init__(self):
        super().__init__()
        self.reset()
        self.fed = []

    def handle_data(self, d):
        self.fed.append(d)

    def get_data(self):
        return ' '.join(self.fed)


def strip_html(html_text):
    s = HTMLStripper()
    s.feed(html_text)
    text = s.get_data()
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def get_page_content(page_id):
    resp = requests.get(
        f'{BASE_URL}/content/{page_id}',
        headers=HEADERS,
        params={'expand': 'body.storage,version,ancestors'},
        verify=False,
        timeout=15
    )
    if resp.status_code != 200:
        return None
    return resp.json()


def get_children(page_id):
    resp = requests.get(
        f'{BASE_URL}/content/{page_id}/child/page',
        headers=HEADERS,
        params={'limit': 50, 'expand': 'version'},
        verify=False,
        timeout=15
    )
    if resp.status_code != 200:
        return []
    data = resp.json()
    return data.get('results', [])


KEYWORD = 'bootcamp'
found_pages = []


def fetch_full_page(title):
    """Fetch and print full content of a page by title."""
    import warnings
    warnings.filterwarnings('ignore')
    resp = requests.get(
        f'{BASE_URL}/content',
        headers=HEADERS,
        params={'spaceKey': 'MODTO', 'title': title,
                'expand': 'body.storage,ancestors,version,children.page'},
        verify=False, timeout=15
    )
    data = resp.json()
    results = data.get('results', [])
    for page in results:
        print('Title:', page['title'])
        print('ID:', page['id'])
        v = page['version']
        print(f"Version: {v['number']} - Last edited by: {v['by']['displayName']} at {v['when']}")
        print('URL: ' + BASE_URL.rsplit('/rest/api', 1)[0] + page['_links']['webui'])
        ancestors = page.get('ancestors', [])
        if ancestors:
            path = ' > '.join(a['title'] for a in ancestors)
            print('Path:', path)
        body_html = page.get('body', {}).get('storage', {}).get('value', '')
        text = strip_html(body_html) if body_html else '(no content)'
        print('\n=== FULL CONTENT ===')
        print(text)
        children = page.get('children', {}).get('page', {}).get('results', [])
        if children:
            print(f'\nSub-pages ({len(children)}):')
            for c in children:
                cid = c['id']
                ctitle = c['title']
                print(f'  - {ctitle} (ID: {cid})')
                # Fetch child content too
                cr = requests.get(
                    f'{BASE_URL}/content/{cid}',
                    headers=HEADERS,
                    params={'expand': 'body.storage'},
                    verify=False, timeout=15
                )
                cdata = cr.json()
                chtml = cdata.get('body', {}).get('storage', {}).get('value', '')
                ctext = strip_html(chtml) if chtml else '(no content)'
                print(f'    Content: {ctext[:1000]}{"..." if len(ctext) > 1000 else ""}')
                print()


def fetch_tree(page_id, depth=0):
    page = get_page_content(page_id)
    if not page:
        return

    title = page.get('title', 'Untitled')
    indent = '  ' * depth
    webui = page['_links']['webui']
    url = BASE_URL.rsplit('/rest/api', 1)[0] + webui

    body_html = page.get('body', {}).get('storage', {}).get('value', '')
    text = strip_html(body_html) if body_html else ''

    # Check keyword match
    title_match = KEYWORD in title.lower()
    content_match = KEYWORD in text.lower()

    marker = ' <<< FOUND' if (title_match or content_match) else ''
    print(f'\n{indent}{"=" * max(10, 50 - depth * 2)}')
    print(f'{indent}[depth={depth}] {title}{marker}')
    print(f'{indent}URL: {url}')

    if title_match or content_match:
        found_pages.append({'title': title, 'url': url, 'depth': depth})
        # Print full content for matched pages
        if text:
            print(f'{indent}内容:\n{indent}  {text[:2000]}{"..." if len(text) > 2000 else ""}')
    else:
        if text:
            preview = text[:300] + ('...' if len(text) > 300 else '')
            print(f'{indent}预览: {preview}')
        else:
            print(f'{indent}(无正文内容)')

    children = get_children(page_id)
    if children:
        print(f'{indent}子页面数: {len(children)}')
        for child in children:
            fetch_tree(child['id'], depth + 1)


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == 'page':
        # Fetch a specific page by title
        fetch_full_page(' '.join(sys.argv[2:]))
    else:
        print(f'正在全深度扫描 GC MO DTO Home，搜索关键词: "{KEYWORD}" ...')
    print('=' * 60)

    children = get_children(HOME_PAGE_ID)
    print(f'\n【目录总览】共 {len(children)} 个一级子页面:')
    for i, c in enumerate(children, 1):
        print(f'  {i}. {c["title"]}  (ID: {c["id"]})')

    print('\n\n【全深度遍历】')
    fetch_tree(HOME_PAGE_ID, depth=0)

    print('\n\n' + '=' * 60)
    if found_pages:
        print(f'【搜索结果】找到 {len(found_pages)} 个包含 "{KEYWORD}" 的页面:')
        for p in found_pages:
            print(f'  [depth={p["depth"]}] {p["title"]}')
            print(f'           {p["url"]}')
    else:
        print(f'【搜索结果】未找到包含 "{KEYWORD}" 的页面。')
