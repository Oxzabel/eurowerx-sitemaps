#!/usr/bin/env python3
"""Run from the root of a local copy of the eurowerx-sitemaps repository.
Reads the sitemap index and its local children. No third-party dependencies.
Writes only vehicle-directory/ (rebuilds that generated folder).
"""
import argparse
import csv
from collections import defaultdict
from html import escape
from pathlib import Path
import re
import shutil
import tempfile
from urllib.parse import urlsplit, unquote
import xml.etree.ElementTree as ET

ORIGIN = 'https://www.eurowerx.com.au'
COLLECTIONS = {
    'ebc-oe-brake-pads': 'EBC OE Brake Pads',
    'ebc-performance-brake-pads': 'EBC Performance Brake Pads',
    'ebc-brake-discs': 'EBC Brake Discs',
    'ebc-brake-shoes': 'EBC Brake Shoes',
    'v-maxx-coilovers': 'V-Maxx Coilovers',
    'v-maxx-lowering-springs': 'V-Maxx Lowering Springs',
    'v-maxx-brake-hoses': 'V-Maxx Brake Hoses',
}
NS = '{http://www.sitemaps.org/schemas/sitemap/0.9}'

def key(value):
    return ''.join(chr(b) if chr(b) in 'abcdefghijklmnopqrstuvwxyz0123456789_-' else f'~{b:02x}' for b in value.encode('utf-8'))

def label(value):
    return ' '.join(x[:1].upper() + x[1:] for x in unquote(value).split('-'))

def link(path, text):
    return f'<a href="{escape(path, quote=True)}">{escape(text)}</a>'

def links(items):
    return '<ul class="links">' + ''.join(f'<li>{link(p,t)}</li>' for p,t in items) + '</ul>'

def page(path, title, crumbs, body):
    trail = ' &rsaquo; '.join(link(p,t) for p,t in crumbs)
    return f'''<!doctype html>
<html lang="en-AU"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{escape(title)} | Eurowerx Automotive</title><meta name="description" content="{escape(title, quote=True)} – browse vehicle-specific automotive part collections at Eurowerx."><link rel="canonical" href="{ORIGIN}{escape(path, quote=True)}"><style>
*{{box-sizing:border-box}}body{{margin:0;font:16px/1.6 system-ui,sans-serif;color:#222;background:#f6f6f6}}header{{background:#232730;color:#fff;padding:1.2rem max(1rem,calc((100vw - 1100px)/2))}}header a{{color:#fff}}main{{max-width:1100px;margin:auto;padding:1.5rem}}a{{color:#17456b;text-decoration:underline;text-underline-offset:3px}}a:hover{{color:#a71920}}h1{{line-height:1.2;font-size:clamp(1.8rem,4vw,2.6rem)}}h2{{margin:1.5rem 0 .5rem}}.links{{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,250px),1fr));gap:.65rem}}.links a{{display:block;padding:.7rem;background:white;border:1px solid #ddd;border-radius:5px}}nav{{font-size:.9rem}}footer{{border-top:1px solid #ddd;padding:1.5rem;text-align:center}}section{{margin-bottom:1.5rem}}:focus-visible{{outline:3px solid #a71920;outline-offset:3px}}
</style></head><body><header>{link('/', 'EUROWERX AUTOMOTIVE')} &nbsp; | &nbsp; {link('/vehicles','Shop by Vehicle')}</header><main><nav aria-label="Breadcrumb">{trail}</nav><h1>{escape(title)}</h1>{body}</main><footer>{link('/', 'Return to Eurowerx store')}</footer></body></html>'''

def read_paths(root):
    index = ET.parse(root/'sitemap-vehicles.xml').getroot()
    if index.tag != NS+'sitemapindex':
        raise ValueError('Expected a sitemap index')
    files = []
    for loc in index.findall(f'{NS}sitemap/{NS}loc'):
        u = urlsplit((loc.text or '').strip())
        if u.scheme != 'https' or u.netloc != 'www.eurowerx.com.au' or not re.fullmatch(r'/sitemap-[a-zA-Z0-9._-]+\.xml', u.path) or u.query or u.fragment:
            raise ValueError(f'Unexpected sitemap location: {loc.text}')
        files.append(root/u.path[1:])
    if not files:
        raise ValueError('No child sitemaps found')
    paths = set()
    issues = []
    for f in files:
        xml = ET.parse(f).getroot()
        if xml.tag != NS+'urlset':
            raise ValueError(f'Expected urlset in {f}')
        for loc in xml.findall(f'{NS}url/{NS}loc'):
            u = urlsplit((loc.text or '').strip())
            parts = u.path.split('/')[1:]
            raw = (loc.text or '').strip()
            def safe_segment(v):
                decoded = unquote(v)
                return bool(decoded) and decoded not in ('.', '..') and not any(c in decoded for c in '/\\') and not any(ord(c) < 32 or ord(c) == 127 for c in decoded)
            if (u.scheme != 'https' or u.netloc != 'www.eurowerx.com.au' or u.query or u.fragment or len(parts) not in (5,6) or parts[0] != 'collections' or parts[1] not in COLLECTIONS or any(not safe_segment(v) for v in parts[2:])):
                issues.append((f.name, 'ERROR: unsupported URL structure', raw, parts[2] if len(parts)>2 else ''))
                continue
            if not re.fullmatch(r'[0-9]{4}', parts[2]):
                issues.append((f.name, 'WARNING: year not supported by current Worker', raw, parts[2]))
            paths.add(u.path)
    report = root / 'vehicle-url-audit.csv'
    with report.open('w', encoding='utf-8-sig', newline='') as out:
        writer = csv.writer(out)
        writer.writerow(['Sitemap', 'Issue', 'URL', 'Year token'])
        writer.writerows(issues)
    errors = sum(issue[1].startswith('ERROR') for issue in issues)
    warnings = len(issues) - errors
    print(f'URL audit: {warnings:,} year warnings; {errors:,} unsupported URL structure errors.')
    print(f'Audit report: {report}')
    if errors:
        raise ValueError('Unsupported URL structures found. See vehicle-url-audit.csv. No directory output replaced.')
    if not paths:
        raise ValueError('No vehicle URLs found')
    return paths, warnings

def build(root, minimum):
    paths, warnings = read_paths(root)
    if len(paths) < minimum:
        raise ValueError(f'Found only {len(paths):,} URLs; expected at least {minimum:,}. Output not replaced.')
    tree = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for path in sorted(paths):
        _,cat,year,make,model,*sub = path.split('/')[1:]
        text = COLLECTIONS[cat] + (' – ' + label(sub[0]) if sub else '')
        tree[make][model][year].append((path, text))
    target = root/'vehicle-directory'
    emitted = set()
    with tempfile.TemporaryDirectory(dir=root) as td:
        staging = Path(td)/'vehicle-directory'
        def write(relative, content):
            f = staging/relative/'index.html'
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(content, encoding='utf-8')
        home = [('/', 'Home'),('/vehicles','Shop by Vehicle')]
        write(Path(),page('/vehicles','Shop by Vehicle',home,'<p>Select your vehicle manufacturer to browse listed part collections by model and year.</p>'+links([('/vehicles/'+key(m),label(m)) for m in sorted(tree,key=label)])))
        for make,models in sorted(tree.items()):
            mk = key(make); mp = '/vehicles/'+mk; mname=label(make)
            write(Path(mk),page(mp,mname+' Parts',home+[(mp,mname)],'<p>Select your vehicle model.</p>'+links([(mp+'/'+key(m),label(m)) for m in sorted(models,key=label)])))
            for model,years in sorted(models.items()):
                md=key(model); path=mp+'/'+md; name=mname+' '+label(model)
                body='<p>Choose the vehicle year and part category. Confirm exact fitment, including submodel, in the store before ordering.</p>'
                body+='<nav aria-label="Vehicle years">'+ ' · '.join(link('#year-'+key(y),y) for y in sorted(years,reverse=True))+'</nav>'
                for year,items in sorted(years.items(),reverse=True):
                    body+=f'<section id="year-{key(year)}"><h2>{escape(year)} {escape(name)}</h2>'+links(sorted(items,key=lambda x:(x[1],x[0])))+'</section>'
                    emitted.update(p for p,_ in items)
                write(Path(mk)/md,page(path,name+' Parts by Year',home+[(mp,mname),(path,label(model))],body))
        if emitted != paths:
            raise RuntimeError('Coverage validation failed. Output not replaced.')
        if target.exists():
            if target.is_symlink() or not target.is_dir():
                raise ValueError('Unsafe output path')
            shutil.rmtree(target)
        shutil.move(str(staging),str(target))
    print(f'Generated {1+len(tree)+sum(len(m) for m in tree.values()):,} HTML pages; linked {len(emitted):,} unique existing vehicle URLs.')
    print(f'Output: {target}')
    if warnings:
        print('IMPORTANT: Nonstandard year URLs were preserved exactly. Do not publish the directory until their Worker/YMM routing has been reviewed.')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo',type=Path,default=Path.cwd())
    parser.add_argument('--minimum',type=int,default=173860,help='Minimum unique URLs expected; lower only after verifying a legitimate sitemap change.')
    args=parser.parse_args()
    build(args.repo.resolve(),args.minimum)
