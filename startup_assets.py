"""Validated prebuilt startup assets; no compiler or dependency on production."""
import hashlib,json,re
from pathlib import Path

MANIFEST='startup-assets.json'
HEAD=['performance-client.mjs','release-version.mjs','data-quality.js']

def load_bundle(directory,sources):
    """Missing/stale/malformed build records fall back to original source files."""
    root=Path(directory).resolve()
    try:
        record=json.loads((root/MANIFEST).read_text())
        if record['schema']!=1 or record['page']!='index.html' or record['head']!=HEAD:return None
        if any(not isinstance(record[k],list) or not record[k] or any(not isinstance(s,str) for s in record[k]) for k in ('scripts','styles')):return None
        if not isinstance(record['inputs'],dict) or not record['inputs'] or not isinstance(record['files'],dict):return None
        for name,wanted in record['inputs'].items():
            p=(root/name).resolve()
            if not p.is_relative_to(root) or str(p) not in sources:return None
            if hashlib.sha256(sources[str(p)].encode()).hexdigest()!=wanted:return None
        if 'index.html' not in record['inputs'] or any(p not in record['inputs'] for p in HEAD):return None
        if not {'startup-entry.js','startup-style.css'}.issubset(record['files']):return None
        if any(not re.fullmatch(r'startup-[\w-]+\.(?:js|css)',name) or not isinstance(body,str) or (root/name).exists() for name,body in record['files'].items()):return None
        return record
    except (OSError,ValueError,KeyError,TypeError,AttributeError):return None

def bundle_html(source,bundle,revision,version_asset):
    if not bundle:return source
    scripts=[f'<script type="module" src="/{p}?v={revision}"></script>' for p in HEAD]
    scripts += [version_asset(tag,'.html',revision) for tag in bundle['scripts']]
    styles=[version_asset(tag,'.html',revision) for tag in bundle['styles']]
    # Keep the whole original document if any script/style contract changed.
    if any(source.count(tag)!=1 for tag in scripts+styles):return source
    for i,tag in enumerate(scripts):source=source.replace(tag,f'<script type="module" src="/startup-entry.js?v={revision}"></script>' if i==0 else '')
    for i,tag in enumerate(styles):source=source.replace(tag,f'<link rel="stylesheet" href="/startup-style.css?v={revision}">' if i==0 else '')
    return source
