from pathlib import Path
import re
import shutil
import xml.etree.ElementTree as ET

file = Path('sitemap-vehicles-1.xml')
ns = '{http://www.sitemaps.org/schemas/sitemap/0.9}'
base = 'https://www.eurowerx.com.au/collections/'
categories = ('ebc-performance-brake-pads', 'ebc-brake-discs')
invalid = {base + c + '/20212022/bmw/x6-g06' for c in categories}
required = {base + c + '/' + y + '/bmw/x6-g06' for c in categories for y in ('2021', '2022')}

def locations(data):
    root = ET.fromstring(data)
    if root.tag != ns + 'urlset':
        raise ValueError('Not a sitemap urlset.')
    return [(loc.text or '').strip() for loc in root.findall(f'{ns}url/{ns}loc')]

original = file.read_bytes()
before = locations(original)
if not required.issubset(before):
    raise SystemExit('STOP: one or more of the four correctly formatted URLs are missing. No changes made.')
if not any(u in invalid for u in before):
    print('The malformed URLs are already absent. No changes made.')
    raise SystemExit(0)
if any(before.count(u) != 1 for u in invalid):
    raise SystemExit('STOP: unexpected number of malformed URLs. No changes made.')
updated = original
for url in sorted(invalid):
    pattern = rb'[ \t]*<url>\s*<loc>\s*' + re.escape(url.encode()) + rb'\s*</loc>\s*</url>[ \t]*(?:\r?\n)?'
    updated, count = re.subn(pattern, b'', updated)
    if count != 1:
        raise SystemExit('STOP: unexpected XML format. No changes made.')
if locations(updated) != [u for u in before if u not in invalid]:
    raise SystemExit('STOP: validation failed. No changes made.')
backup = file.resolve().parent.parent / 'sitemap-vehicles-1-before-year-fix.xml.bak'
if backup.exists():
    raise SystemExit(f'STOP: backup already exists: {backup}. No changes made.')
shutil.copy2(file, backup)
tmp = file.with_suffix('.xml.tmp')
tmp.write_bytes(updated)
tmp.replace(file)
print('Removed exactly 2 malformed URLs.')
print('All 4 correctly formatted URLs retained. All other URL entries unchanged.')
print(f'Backup: {backup}')
