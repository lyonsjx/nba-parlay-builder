"""Serve a coherent versioned module graph with immutable source caching."""
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import hashlib
import io
import re
import json
import threading
from http_payload import compressed,accepts_gzip
from urllib.parse import urlsplit,parse_qs
from access_policy import allowed_request
from release_state import RUNTIME,read_release
from startup_assets import MANIFEST,load_bundle,bundle_html


APP_SUFFIXES = {'.html', '.css', '.js', '.mjs'}
HTML_ASSET = re.compile(r'(?P<prefix>\b(?:src|href)=[\"\'])(?P<url>/[^\"\'?]+\.(?:css|js|mjs))(?P<end>[\"\'])')
MODULE_IMPORT = re.compile(r'(?P<prefix>\b(?:from\s*|import\s*(?:\(\s*)?)[\"\'])(?P<url>\.{1,2}/[^\"\'?]+\.m?js)(?P<end>[\"\'])')


def asset_revision(directory):
    digest = hashlib.sha256()
    for path in sorted(Path(directory).rglob('*')):
        if path.is_file() and (path.suffix in APP_SUFFIXES or path.name==MANIFEST):
            digest.update(str(path.relative_to(directory)).encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


_REVISION_LOCK=threading.RLock()
_REVISION_CACHE={}
def cached_asset_revision(directory):
    # Re-stat source paths so edits are visible immediately. Hash file contents
    # once per signature, rather than re-reading the entire module graph for
    # every CSS/module request. The release's hash algorithm is unchanged.
    directory=Path(directory).resolve()
    with _REVISION_LOCK:
        paths=sorted(p for p in directory.rglob('*') if (p.suffix in APP_SUFFIXES or p.name==MANIFEST) and p.is_file())
        signature=tuple((str(p.relative_to(directory)),p.stat().st_mtime_ns,p.stat().st_size,p.stat().st_ino) for p in paths)
        old=_REVISION_CACHE.get(str(directory))
        if old and old[0]==signature:return old[1]
        revision=asset_revision(directory)
        if len(_REVISION_CACHE)>=8:_REVISION_CACHE.pop(next(iter(_REVISION_CACHE)))
        _REVISION_CACHE[str(directory)]=(signature,revision)
        return revision


def version_asset(source, suffix, revision):
    pattern = HTML_ASSET if suffix == '.html' else MODULE_IMPORT if suffix in ('.js', '.mjs') else None
    if pattern is None:
        return source
    return pattern.sub(lambda match: f'{match["prefix"]}{match["url"]}?v={revision}{match["end"]}', source)


_GRAPH_CACHE={}

class CourtsideHTTPServer(ThreadingHTTPServer):
    # Pages load about 100 resources through the private proxy. The previous
    # 64-slot queue filled during live loads, forcing TCP retries. Leave bounded
    # headroom for overlapping page bursts; this does not add background workers.
    request_queue_size=256


def module_preloads(graph,directory,html):
    """Discover eager local imports only; inactive tools remain lazy."""
    root=Path(directory).resolve();seen=set()
    def visit(path):
        path=path.resolve();key=str(path)
        if not path.is_relative_to(root) or key in seen or key not in graph['sources']:return
        seen.add(key)
        for match in MODULE_IMPORT.finditer(graph['sources'][key]):
            if '(' not in match['prefix']:visit(path.parent/match['url'])
    for tag in re.findall(r'<script\b[^>]*>',html):
        if not re.search(r'\btype=[\"\']module[\"\']',tag):continue
        match=re.search(r'\bsrc=[\"\'](/[^\"\']+)[\"\']',tag)
        if match:visit(root/urlsplit(match[1]).path.lstrip('/'))
    return ''.join(f'<link rel="modulepreload" href="/{Path(p).relative_to(root)}?v={graph["revision"]}">' for p in sorted(seen))

def file_signature(path):
    s=path.stat();return (s.st_mtime_ns,s.st_size,s.st_ino)

def asset_graph(directory,path=None,refresh=False):
    """One immutable byte snapshot per graph; no directory walk per module.

    HTML/version checks inspect the complete graph. Module requests inspect just
    their own file. Never serve changed bytes under an older immutable URL.
    """
    directory=Path(directory).resolve();path=Path(path).resolve() if path is not None else None;key=str(directory)
    with _REVISION_LOCK:
        graph=_GRAPH_CACHE.get(key)
        changed=graph is None or path is not None and graph['signatures'].get(str(path))!=file_signature(path)
        if refresh or changed:
            revision=cached_asset_revision(directory)
            if graph is None or graph['revision']!=revision:
                sources={str(p):p.read_text() for p in sorted(directory.rglob('*')) if p.suffix in APP_SUFFIXES and p.is_file()}
                signatures={p:file_signature(Path(p)) for p in sources}
                bundle=load_bundle(directory,sources)
                bundled={str(directory/name):body for name,body in bundle['files'].items()} if bundle else {}
                graph={'revision':revision,'sources':{**sources,**bundled},'signatures':signatures,'bundle':bundle,'bundled':bundled,'bodies':{},'preloads':{}}
                if len(_GRAPH_CACHE)>=8:_GRAPH_CACHE.pop(next(iter(_GRAPH_CACHE)))
                _GRAPH_CACHE[key]=graph
        return graph


class AppAssetHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != '/api/version':
            return super().do_GET()
        if not allowed_request(self.headers.get('Host', '')):
            self.send_error(403, 'Open the private app')
            return
        query = parse_qs(url.query)
        value = RUNTIME.report(asset_graph(self.directory,refresh=True)['revision'], query.get('assets', [None])[0], query.get('release', [None])[0], query.get('backend', [None])[0])
        raw = json.dumps(value, allow_nan=False).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(raw)

    def send_head(self):
        path = Path(self.translate_path(self.path))
        if path.is_dir():
            path = path / 'index.html'
        if path.name==MANIFEST:
            self.send_error(404,'File not found');return None
        graph=None
        if not path.is_file() and path.suffix in APP_SUFFIXES:
            graph=asset_graph(self.directory)
            if str(path.resolve()) not in graph['bundled']:return super().send_head()
        if path.suffix not in APP_SUFFIXES:
            return super().send_head()
        if read_release(RUNTIME.root).get('status') in ('activating', 'rolling-back'):
            self.send_response(503)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Retry-After', '2')
            self.end_headers()
            return None
        try:
            path=path.resolve()
            graph=graph or asset_graph(self.directory,path,refresh=path.suffix=='.html')
            revision=graph['revision']
            requested=parse_qs(urlsplit(self.path).query).get('v',[None])[0]
            if requested and requested!=revision:
                self.send_response(409);self.send_header('Cache-Control','no-store');self.send_header('Content-Length','0');self.end_headers();return None
            source = version_asset(graph['sources'][str(path)], path.suffix, revision)
            if path.suffix == '.html' and (Path(self.directory)/'release-version.mjs').is_file():
                release = read_release(RUNTIME.root).get('releaseId', 'unversioned')
                backend = RUNTIME.loaded.get('backendHash', 'unversioned')
                performance=f'<script type="module" src="/performance-client.mjs?v={revision}"></script>' if (Path(self.directory)/'performance-client.mjs').is_file() else ''
                metadata = f'<meta name="courtside-release" content="{release}"><meta name="courtside-assets" content="{revision}"><meta name="courtside-backend" content="{backend}">{performance}<script type="module" src="/release-version.mjs?v={revision}"></script>'
                source = source.replace('</head>', metadata+'</head>')
            if path.suffix == '.html' and (Path(self.directory)/'data-quality.js').is_file():
                source = source.replace('</head>', f'<script type="module" src="/data-quality.js?v={revision}"></script></head>')
            if path.suffix == '.html':
                if path==Path(self.directory).resolve()/'index.html':source=bundle_html(source,graph['bundle'],revision,version_asset)
                preloads=graph['preloads'].get(str(path))
                if preloads is None:
                    preloads=module_preloads(graph,self.directory,source);graph['preloads'][str(path)]=preloads
                source=source.replace('</head>',preloads+'</head>')
            raw=source.encode();cacheable=bool(requested) and path.suffix in ('.css','.js','.mjs')
            accept=self.headers.get('Accept-Encoding','')
            # Cache only application source, never HTML or personalized API data.
            bodykey=(str(path),'gzip' if accepts_gzip(accept) else 'identity')
            packed=graph['bodies'].get(bodykey) if cacheable else None
            if packed is None:
                packed=compressed(raw,accept)
                if cacheable:graph['bodies'][bodykey]=packed
            data,encoding=packed
        except OSError:
            self.send_error(404, 'File not found')
            return None
        self.send_response(200)
        self.send_header('Content-Type', self.guess_type(str(path)) + '; charset=utf-8')
        self.send_header('Cache-Control', 'private, max-age=31536000, immutable' if cacheable else 'no-store')
        self.send_header('Vary','Accept-Encoding')
        if encoding:self.send_header('Content-Encoding',encoding)
        self.send_header('X-Courtside-Release', read_release(RUNTIME.root).get('releaseId', 'unversioned'))
        self.send_header('X-Courtside-Assets', revision)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        return io.BytesIO(data)
