"""
Fetch attachment list and download PPT/PDF files from DTO Bootcamp sub-pages.
Pages: "document" and "slides" under DTO Bootcamp > Resources
"""
import requests
import warnings
import os

warnings.filterwarnings('ignore')

API_TOKEN = os.environ.get('CONFLUENCE_TOKEN', '')
HEADERS = {'Authorization': f'Bearer {API_TOKEN}'}
BASE_URL = os.environ.get('CONFLUENCE_BASE_URL', 'https://your-confluence.example.com/rest/api')
DOWNLOAD_DIR = os.path.join(os.path.dirname(__file__), 'Input', 'DTO_Bootcamp')
os.makedirs(DOWNLOAD_DIR, exist_ok=True)


def get_page_id(title):
    resp = requests.get(
        f'{BASE_URL}/content',
        headers=HEADERS,
        params={'spaceKey': 'MODTO', 'title': title},
        verify=False, timeout=15
    )
    results = resp.json().get('results', [])
    if results:
        return results[0]['id'], results[0]['title']
    return None, None


def list_attachments(page_id):
    resp = requests.get(
        f'{BASE_URL}/content/{page_id}/child/attachment',
        headers=HEADERS,
        params={'limit': 100, 'expand': 'version,metadata'},
        verify=False, timeout=15
    )
    return resp.json().get('results', [])


def download_attachment(attachment, save_dir):
    title = attachment['title']
    download_url = BASE_URL.rsplit('/rest/api', 1)[0] + attachment['_links']['download']
    file_path = os.path.join(save_dir, title)

    resp = requests.get(download_url, headers=HEADERS, verify=False, timeout=60, stream=True)
    if resp.status_code == 200:
        with open(file_path, 'wb') as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)
        size_kb = os.path.getsize(file_path) / 1024
        print(f'  [OK] {title}  ({size_kb:.1f} KB)  -> {file_path}')
        return file_path
    else:
        print(f'  [FAIL] {title}  HTTP {resp.status_code}')
        return None


def process_page(title):
    page_id, actual_title = get_page_id(title)
    if not page_id:
        print(f'Page not found: {title}')
        return []

    print(f'\n{"=" * 60}')
    print(f'Page: {actual_title}  (ID: {page_id})')

    attachments = list_attachments(page_id)
    print(f'Attachments found: {len(attachments)}')

    downloaded = []
    for att in attachments:
        att_title = att['title']
        media_type = att.get('metadata', {}).get('mediaType', 'unknown')
        size = att.get('extensions', {}).get('fileSize', 0)
        print(f'  - {att_title}  [{media_type}]  {size/1024:.1f} KB')

        # Download PPT, PPTX, PDF, DOCX
        ext = att_title.lower().split('.')[-1] if '.' in att_title else ''
        if ext in ('ppt', 'pptx', 'pdf', 'doc', 'docx', 'xlsx', 'xls'):
            path = download_attachment(att, DOWNLOAD_DIR)
            if path:
                downloaded.append(path)
        else:
            print(f'    (skipped - not a document type)')

    return downloaded


if __name__ == '__main__':
    print('Fetching attachments from DTO Bootcamp pages...')
    print(f'Download directory: {DOWNLOAD_DIR}')

    all_downloaded = []
    for page_title in ['document', 'slides']:
        files = process_page(page_title)
        all_downloaded.extend(files)

    print(f'\n{"=" * 60}')
    print(f'Total downloaded: {len(all_downloaded)} files')
    for f in all_downloaded:
        print(f'  {f}')

    # Try to extract text from PDFs if any
    if any(f.endswith('.pdf') for f in all_downloaded):
        try:
            import pdfplumber
            print('\n--- PDF Text Preview ---')
            for f in all_downloaded:
                if f.endswith('.pdf'):
                    with pdfplumber.open(f) as pdf:
                        text = '\n'.join(p.extract_text() or '' for p in pdf.pages[:3])
                        print(f'\n[{os.path.basename(f)}]\n{text[:2000]}')
        except ImportError:
            print('\n(Install pdfplumber to extract PDF text: pip install pdfplumber)')
