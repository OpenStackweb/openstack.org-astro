"""Sample public search sources. No index access, stored content or credentials."""

import argparse
import hashlib
import json
import re
import time
import urllib.request
from html.parser import HTMLParser
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree as ET

WWW = 'https://www.openstack.org/'
DOC = 'https://docs.openstack.org/'
STAR = 'https://docs.starlingx.io/'
SUPER = 'https://superuser.openinfra.org/'
ROOT = dict(www=WWW, blog=WWW, latest=DOC, versions=DOC, starlingx=STAR, superuser=SUPER)
CORE = dict(www='www-openstack', blog='blog', latest='docs-openstack', versions='docs-openstack',
            starlingx='starlingx_docs', superuser='superuser-openstack')
BLOCK = re.compile(r'(^|/)(admin|auth|api|profile|login|logout|account|register|signup|private|draft|trunk|preview|review|staff|internal|wp-|cms-|search|user-survey|marketplaceadmin|comparison|tina-island)', re.I)


def allowed(source, url):
    if not isinstance(url, str) or len(url)>1000 or not url.startswith(ROOT[source]):
        return False
    path = url[len(ROOT[source]):]
    if BLOCK.search(path) or (path and not re.fullmatch(r'(?:[a-zA-Z0-9][a-zA-Z0-9_+-]*(?:\.[0-9]+)*/)*(?:[a-zA-Z0-9][a-zA-Z0-9_+-]*(?:\.html)?)?', path)):
        return False
    if source == 'www':
        return path.split('/')[0] in ('', 'software', 'marketplace', 'events', 'community', 'learn', 'use-cases', 'openstack-for-ai', 'summit', 'videos')
    if source in ('blog','superuser'):
        return bool(re.fullmatch(('blog/' if source=='blog' else 'articles/')+r'[a-z0-9-]+/',path))
    if source == 'starlingx':
        return path.endswith('.html')
    return (path.endswith(('/', '.html')) and not path.startswith('ironic/') and
            bool(re.match(r'[a-z0-9-]+/'+('latest' if source=='latest' else r'20\d\d\.[12]')+'/',path)))


FEEDS = dict(www=WWW, blog=WWW+'blog/feed/', superuser=SUPER+'feed/', starlingx=STAR+'searchindex.js',
             latest=DOC+'sitemap.xml', versions=DOC+'sitemap.xml')


def denied(value):
    return bool(re.search(r'\b(noindex|none|nosnippet)\b', value, re.I))


class Blocked(ValueError):
    pass


class HTML(HTMLParser):
    def __init__(self, data):
        super().__init__()
        self.skip = self.region = None
        self.parts, self.links = [], []
        self.feed(data)
        self.close()

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag == 'meta' and (d.get('name') or '').lower() in ('robots','googlebot') and denied(d.get('content') or ''):
            raise Blocked('noindex')
        if self.skip:
            if tag==self.skip:
                self.depth += 1
            return
        if tag in ('area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'):
            return
        if 'hidden' in d or d.get('aria-hidden')=='true' or re.search(r'display:\s*none',d.get('style') or '',re.I):
            self.skip, self.depth = tag, 1
            return
        if tag == 'a' and d.get('href'):
            self.links.append(d['href'])
        if tag in ('script','style','noscript','svg','footer','form','template','aside','nav'):
            self.skip, self.depth = tag, 1
        elif not self.region and (tag in ('main','article') or d.get('role')=='main' or 'entry-content' in (d.get('class') or '').split()):
            self.region = tag

    def handle_endtag(self, tag):
        if self.skip == tag:
            self.depth -= 1
            if not self.depth:
                self.skip = None
        elif not self.skip and self.region == tag:
            self.region = None

    def handle_data(self, data):
        if self.region and not self.skip:
            self.parts.append(data)


def extract(data):
    text = ' '.join(' '.join(HTML(data).parts).split())
    if not text:
        raise ValueError('no article')
    return text


def discover(source, data):
    if source == 'www':
        pairs = [(WWW,'')] + [(WWW+x[1:] if x.startswith('/') else x,'') for x in HTML(data).links]
    elif source == 'starlingx':
        raw = re.fullmatch(r'Search\.setIndex\((.*)\);?',data.strip(),re.S)
        if not raw:
            raise ValueError('not a Sphinx index')
        pairs = [(STAR+x+'.html','') for x in json.loads(raw[1])['docnames']]
    else:
        if '<!'+'DOCTYPE' in data.upper() or '<!ENTITY' in data.upper():
            raise ValueError('DTD')
        root = ET.fromstring(data)
        if source in ('latest','versions'):
            pairs = [(x.findtext('{*}loc'),x.findtext('{*}lastmod','')) for x in root.findall('{*}url')]
        else:
            pairs = [(x.findtext('link'),x.findtext('pubDate','')) for x in root.findall('channel/item')]
    result = {u:v for u,v in pairs if allowed(source,u)}
    if source=='www':
        result = {u:v for u,v in result.items() if u+'/' not in result}
    if not result:
        raise ValueError('empty public feed')
    return result


class Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


def safe_headers(headers, html=True):
    if not html:  # discovery metadata only, never index the feed/robots file
        return True
    robots = ','.join(headers.get_all('X-Robots-Tag',[])) if hasattr(headers,'get_all') else headers.get('X-Robots-Tag','')
    cache = headers.get('Cache-Control','').lower()
    return (not denied(robots) and 'no-store' not in cache and
            ('private' not in cache or robots.lower().strip()=='index, follow') and
            headers.get('Content-Type','').split(';')[0].lower()=='text/html')


class Client:
    def __init__(self, source):
        self.source = source
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}),Direct())
        self.bot = RobotFileParser()
        self.delay = 2 if source=='starlingx' else 1
        self.last = 0

    def _read(self,url,limit,html=False):
        time.sleep(max(0,self.last+self.delay-time.monotonic()))
        self.last = time.monotonic()
        req = urllib.request.Request(url,headers={'User-Agent':'OIFSearchFreshness/1.0'})
        with self.http.open(req,timeout=20) as res:
            if html and not safe_headers(res.headers,html):
                raise Blocked('policy')
            if res.status!=200:
                raise OSError('non-public or invalid response')
            raw = res.read(limit+1)
            if len(raw)>limit:
                raise OSError('size limit')
            return raw.decode('utf-8-sig')

    def manifest(self):
        rules = self._read(ROOT[self.source]+'robots.txt',256*1024)
        self.bot.parse(rules.splitlines())
        self.delay = max(self.delay,self.bot.crawl_delay('*') or 0)
        url = FEEDS[self.source]
        if not self.bot.can_fetch('OIFSearchFreshness',url):
            raise ValueError('feed blocked')
        return discover(self.source,self._read(url,20*1024**2))

    def page(self,url):
        if not allowed(self.source,url) or not self.bot.can_fetch('OIFSearchFreshness',url):
            raise Blocked('blocked')
        return self._read(url,4*1024**2,True)


def monitor(source):
    client = Client(source)
    feed = client.manifest()
    if source == 'www' and len(feed) < 2:
        raise ValueError('no public links')
    # RSS is newest first; keep other samples stable across runs.
    urls = list(feed) if source in ('blog', 'superuser') else sorted(feed)
    blocked = 0
    fingerprints = []
    for url in urls[:2]:
        try:
            text = extract(client.page(url))
        except Blocked:
            blocked += 1
            continue
        body = (CORE[source] + '\n' + text).encode()
        fingerprints.append(hashlib.sha256(body).hexdigest())
    print(json.dumps(dict(source=source, discovered=len(feed), blocked=blocked,
                          sample_sha256=fingerprints)), flush=True)
    # Blog posts explicitly opt out; monitor feed discovery even then.
    return not blocked or source == 'blog'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scope', choices=['www', 'all'])
    sources = ROOT if parser.parse_args().scope == 'all' else ['www']
    failed = False
    for source in sources:
        try:
            if monitor(source):
                continue
            reason = 'sample denied by policy'
        except Exception as error:
            # Never print arbitrary response data or URLs as runner commands.
            reason = type(error).__name__
        print(f'::error::{source} public freshness check failed: {reason}')
        failed = True
    raise SystemExit(int(failed))
