"""Build a self-contained HTML entry plus the linked product plan."""
import argparse
import base64
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'web'

def data_uri(name, mime):
    encoded = base64.b64encode((WEB / name).read_bytes()).decode('ascii')
    return f'data:{mime};base64,{encoded}'

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    html = (WEB / 'index.html').read_text(encoding='utf-8')
    html = re.sub(r'<link rel="stylesheet" href="\./([\w.-]+)">',
                  lambda m: '<style>' + (WEB / m[1]).read_text(encoding='utf-8') + '</style>', html)
    html = html.replace('./robin.svg', data_uri('robin.svg', 'image/svg+xml'))
    html = html.replace('./icon.svg', data_uri('icon.svg', 'image/svg+xml'))
    html = html.replace('./icon.png', data_uri('icon.png', 'image/png'))
    code = '\n'.join((WEB / name).read_text(encoding='utf-8') for name in ('core.mjs', 'lab.mjs', 'app.mjs'))
    code = re.sub(r'^import [^\n]+ from [^\n]+;\s*$', '', code, flags=re.MULTILINE)
    code = re.sub(r'^export (?=(?:async )?function |const )', '', code, flags=re.MULTILINE)
    for name in ('fixtures.json', 'validated-run.json'):
        code = code.replace("'./" + name + "'", "'" + data_uri(name, 'application/json') + "'")
    entry = '<script type="module" src="./app.mjs"></script>'
    assert html.count(entry) == 1
    html = html.replace(entry, '<script type="module">' + code.replace('</script', '<\\/script') + '</script>')
    with ZipFile(args.output, 'w', compression=ZIP_DEFLATED) as archive:
        archive.writestr('index.html', html)
        archive.write(WEB / 'product-plan.pdf', 'product-plan.pdf')

if __name__ == '__main__':
    main()
