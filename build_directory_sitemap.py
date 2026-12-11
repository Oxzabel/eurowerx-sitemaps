#!/usr/bin/env python3
"""Create sitemap-vehicle-directory.xml from the generated vehicle-directory HTML."""
import argparse
from html.parser import HTMLParser
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ORIGIN = 'https://www.eurowerx.com.au'
NS = 'http://www.sitemaps.org/schemas/sitemap/0.9'
SEGMENT = r'(?:[a-z0-9_-]|~[0-9a-f]{2})+'
PATH = re.compile(r'/vehicles(?:/' + SEGMENT + r'){0,2}')

class CanonicalParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'link' and 'canonical' in (a.get('rel') or '').lower().split():
            self.urls.append(a.get('href'))


def build(root, expected):
    directory = root / 'vehicle-directory'
    if not (directory / 'index.html').is_file():
        raise ValueError('vehicle-directory/index.html is missing. Run from the repository folder containing the generated directory.')
    files = sorted(directory.rglob('index.html'))
    if len(files) != expected:
        raise ValueError(f'Found {len(files):,} HTML pages; expected {expected:,}. No sitemap replaced.')
    urls = set()
    for f in files:
        parts = f.relative_to(directory).parts[:-1]
        path = '/vehicles' + (('/' + '/'.join(parts)) if parts else '')
        if not PATH.fullmatch(path):
            raise ValueError(f'Unsupported directory path: {f}')
        parser = CanonicalParser()
        parser.feed(f.read_text(encoding='utf-8'))
        url = ORIGIN + path
        if parser.urls != [url]:
            raise ValueError(f'Canonical mismatch in {f}: {parser.urls!r}; expected {url}. No sitemap replaced.')
        if url in urls:
            raise ValueError(f'Duplicate canonical: {url}')
        urls.add(url)
    if len(urls) > 50_000:
        raise ValueError('More than 50,000 URLs; split into multiple sitemaps.')
    ET.register_namespace('', NS)
    tree = ET.Element('{' + NS + '}urlset')
    for url in sorted(urls):
        item = ET.SubElement(tree, '{' + NS + '}url')
        ET.SubElement(item, '{' + NS + '}loc').text = url
    ET.indent(tree, space='  ')
    data = ET.tostring(tree, encoding='utf-8', xml_declaration=True)
    if len(data) > 50 * 1024 * 1024:
        raise ValueError('Sitemap exceeds 50 MiB.')
    out = root / 'sitemap-vehicle-directory.xml'
    tmp = out.with_suffix('.xml.tmp')
    tmp.write_bytes(data)
    tmp.replace(out)
    print(f'Validated {len(urls):,} unique HTML canonical URLs.')
    print('Canonical mismatches: 0')
    print(f'Created: {out}')
    print('Existing vehicle and Shopify sitemaps unchanged.')

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', type=Path, default=Path.cwd())
    p.add_argument('--expected', type=int, default=4979, help='Expected number of directory HTML pages; update only after verifying a catalogue change.')
    a = p.parse_args()
    build(a.repo.resolve(), a.expected)
