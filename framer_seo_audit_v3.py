#!/usr/bin/env python3
"""Framer SEO audit v3 — read-only, Python 3.9+, no dependencies."""
import argparse, csv, json, re, sys, time
from collections import Counter, deque, defaultdict
from pathlib import Path
from html.parser import HTMLParser
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit, urljoin, quote, unquote
from urllib.robotparser import RobotFileParser
import xml.etree.ElementTree as ET

UA = 'SiteSEOAudit/3.0 (read-only)'
SCOPE = None

class SameHostRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if SCOPE and urlsplit(newurl).netloc.lower() != SCOPE:
            raise HTTPError(req.full_url, code, 'Off-host redirect: '+newurl, headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

OPENER = build_opener(SameHostRedirect())

def get(url, accept='text/html, */*;q=0.1'):
    for attempt in range(3):
        try:
            with OPENER.open(Request(url, headers={'User-Agent': UA, 'Accept': accept}), timeout=20) as r:
                return r.status, r.geturl(), r.headers, r.read().decode(r.headers.get_content_charset() or 'utf-8', errors='replace')
        except HTTPError as e:
            if e.code in (429, 502, 503, 504) and attempt < 2:
                try: delay = min(30, max(2, int(e.headers.get('Retry-After', 2**attempt))))
                except ValueError: delay = 2**attempt
                time.sleep(delay); continue
            return e.code, e.geturl(), e.headers, ''
        except (URLError, TimeoutError, OSError) as e:
            if attempt < 2: time.sleep(2**attempt); continue
            return 0, url, {}, str(e)

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title=[]; self.meta={}; self.canonical=[]; self.scripts=[]; self.h1=[]
        self.in_title=False; self.in_json=False; self.in_h1=False; self.buf=[]; self.hbuf=[]
        self.lang=''; self.links=[]
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag=='a' and a.get('href'): self.links.append(a['href'])
        if tag=='html': self.lang=a.get('lang','')
        if tag=='title': self.in_title=True
        if tag=='h1': self.in_h1=True; self.hbuf=[]
        if tag=='meta':
            key=(a.get('name') or a.get('property') or '').lower()
            if key: self.meta.setdefault(key,[]).append(a.get('content') or '')
        if tag=='link' and 'canonical' in (a.get('rel') or '').lower().split(): self.canonical.append(a.get('href') or '')
        if tag=='script' and (a.get('type') or '').split(';')[0].strip().lower()=='application/ld+json': self.in_json=True; self.buf=[]
    def handle_data(self, data):
        if self.in_title: self.title.append(data)
        if self.in_h1: self.hbuf.append(data)
        if self.in_json: self.buf.append(data)
    def handle_endtag(self, tag):
        if tag=='title': self.in_title=False
        if tag=='h1' and self.in_h1: self.h1.append(' '.join(''.join(self.hbuf).split())); self.in_h1=False
        if tag=='script' and self.in_json: self.scripts.append(''.join(self.buf)); self.in_json=False

def nodes(x):
    if isinstance(x,list):
        for i in x: yield from nodes(i)
    elif isinstance(x,dict):
        if '@type' in x: yield x
        for k,v in x.items():
            if k!='@context' and isinstance(v,(dict,list)): yield from nodes(v)

def typelist(x):
    v=x.get('@type',[]); return [v] if isinstance(v,str) else v if isinstance(v,list) else []

def first(p,k): return (p.meta.get(k) or [''])[0]
def norm(url):
    u=urlsplit(url); return urlunsplit((u.scheme.lower(),u.netloc.lower(),u.path or '/',u.query,''))

def sitemap(url, host, seen=None):
    if seen is None: seen=set()
    if url in seen: return []
    if urlsplit(url).netloc.lower()!=host: raise ValueError('Off-domain sitemap: '+url)
    seen.add(url)
    status,final,h,body=get(url,'application/xml, text/xml, */*;q=0.1')
    if status!=200 or urlsplit(final).netloc.lower()!=host: raise ValueError(f'Sitemap HTTP {status}: {url}')
    root=ET.fromstring(body); kind=root.tag.split('}')[-1]
    locs=[(e.text or '').strip() for e in root.findall('./{*}sitemap/{*}loc' if kind=='sitemapindex' else './{*}url/{*}loc')]
    if kind=='sitemapindex':
        return [p for child in locs for p in sitemap(urljoin(url,child),host,seen)]
    if kind!='urlset': raise ValueError('Unexpected sitemap root: '+kind)
    return [p for p in locs if p and urlsplit(p).netloc.lower()==host and urlsplit(p).scheme in ('http','https')]

def gusto_expected(url):
    p=urlsplit(url).path.strip('/')
    if not p: return {'WebPage'}
    if p=='cases': return {'CollectionPage','BreadcrumbList'}
    if p=='about': return {'AboutPage'}
    if p=='contacts': return {'ContactPage'}
    if re.fullmatch(r'cases/services/[^/]+',p): return {'CollectionPage','Service','BreadcrumbList'}
    if re.fullmatch(r'cases/industry/[^/]+',p): return {'CollectionPage','BreadcrumbList'}
    if re.fullmatch(r'cases/[^/]+',p): return {'WebPage','CreativeWork','BreadcrumbList'}
    return set()

# Page seeds for the confirmed Golden Lily routes (not a full CMS inventory).
GOLD_SEEDS = ['/','/engagement-and-bridal','/heirloom-chamber',
    '/the-house-and-craftsmanship','/bespoke','/private-viewing'] + [
    '/suites/'+s for s in ('lumière-suite','azure-dynasty-suite','verdant-legacy-suite',
    'floral','the-cardinal-suite','elysian-collection','the-vermilion-collection')] + [
    '/cp-by-type/'+s for s in ('rings','earrings','necklaces','bracelets','brooches')] + [
    '/cp-by-gemstone/'+s for s in ('ruby','emeralds','sapphires','multicolored-sapphire',
    'white-diamonds','yellow-diamonds')] + ['/legal/'+s for s in (
    'privacy-policy','cookie-policy','terms-conditions')]
BOTS = ('Googlebot','Bingbot','OAI-SearchBot','GPTBot','PerplexityBot','Claude-SearchBot','ClaudeBot')
PAGE_TYPES = {'WebPage','AboutPage','CollectionPage','ContactPage','ItemPage','FAQPage'}
ASSET = re.compile(r'\.(?:png|jpe?g|gif|webp|avif|svg|pdf|zip|mp[34]|mov|woff2?|css|js|xml|txt|ico|json|webm)$',re.I)
VAR = re.compile(r'\{\{[^{}]+\}\}')

def origin(url):
    u=urlsplit(url if '://' in url else 'https://'+url)
    if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.path not in ('','/') or u.query or u.fragment:
        raise ValueError('Expected HTTP(S) site origin: '+url)
    return f'{u.scheme.lower()}://{u.netloc.lower()}'

def path_key(path):
    # Preserve escaped slashes; normalize ordinary Unicode/percent-encoded paths.
    return quote(unquote(path or '/'), safe="/:@!$&'()*+,;=-._~") if not re.search(r'%2f|%3f|%23',path,re.I) else re.sub(r'%[0-9a-fA-F]{2}',lambda m:m[0].upper(),path)

def uri_key(url):
    u=urlsplit(url)
    return urlunsplit((u.scheme.lower(),u.netloc.lower(),path_key(u.path),u.query,unquote(u.fragment)))

def page_url(raw, current, base, canonical):
    raw=raw.strip().replace(r'\(', '(').replace(r'\)', ')')
    if not raw or raw.startswith('#'): return None
    try:
        u=urlsplit(urljoin(current,raw))
        if u.scheme not in ('http','https') or u.netloc.lower() not in {urlsplit(base).netloc.lower(),urlsplit(canonical).netloc.lower()}: return None
        if ASSET.search(u.path) or u.path.startswith('/cdn-cgi/'): return None
        return base+path_key(u.path)
    except ValueError: return None

def md_links(text):
    # Framer emits standard inline Markdown links; support escaped parentheses,
    # angle-bracket destinations and one level of balanced parentheses.
    pattern=r'(?<!!)\[[^\]\n]*\]\(\s*(?:<([^>\n]+)>|((?:\\.|[^\s()\\]|\([^()\n]*\))+))(?:\s+[^\n]*?)?\s*\)'
    return [a or b for a,b in re.findall(pattern,text)]

def objects(x):
    if isinstance(x,dict):
        yield x
        for k,v in x.items():
            if k!='@context': yield from objects(v)
    elif isinstance(x,list):
        for v in x: yield from objects(v)

def blank(x):
    return x is None or (isinstance(x,str) and not x.strip()) or x==[] or x=={}

def absolute_http(x):
    try: return isinstance(x,str) and urlsplit(x).scheme in ('https','http') and bool(urlsplit(x).hostname)
    except ValueError: return False

def images_ok(x):
    if isinstance(x,list): return bool(x) and all(images_ok(v) for v in x)
    if isinstance(x,dict): return images_ok(x.get('url') or x.get('contentUrl'))
    return absolute_http(x)

def expected_types(url,profile):
    if profile=='gusto': return gusto_expected(url)|{'Organization','WebSite'}
    if profile!='golden-lily': return set()
    p=urlsplit(url).path.strip('/')
    global_types={'Organization','WebSite','JewelryStore','Brand'}
    if not p: return global_types|{'WebPage'}
    if p.startswith('piece-page/'): local={'WebPage','Product'}
    elif p.startswith(('suites/','cp-by-type/','cp-by-gemstone/')) or p in ('engagement-and-bridal','heirloom-chamber'): local={'CollectionPage'}
    elif p=='the-house-and-craftsmanship': local={'AboutPage'}
    elif p=='bespoke': local={'WebPage','Service'}
    elif p=='private-viewing' or p.startswith('legal/'): local={'WebPage'}
    else: return global_types
    return global_types|local|{'BreadcrumbList'}

def strict_load(s):
    def reject(v): raise ValueError('Non-JSON constant: '+v)
    return json.loads(s,parse_constant=reject)

def markdown(url):
    c,f,h,b=get(url,'text/markdown')
    def good(c,h,b): return c==200 and bool(b.strip()) and 'text/markdown' in h.get('Content-Type','').lower() and not re.match(r'\s*(?:<!doctype|<html)',b,re.I)
    if good(c,h,b): return c,f,h,b,True,'accept'
    c,f,h,b=get(url+'?md','text/markdown')
    return c,f,h,b,good(c,h,b),'query'

def schema_checks(p, expected, schema_url, profile, warn, error):
    allobj=[]; allnodes=[]; types=set(); refs=set(); defined=set(); sku=[]
    for i,s in enumerate(p.scripts,1):
        if VAR.search(s): error(f'Unresolved CMS variable in JSON-LD #{i}')
        try:
            data=strict_load(s)
            if not isinstance(data,(dict,list)): raise ValueError('Expected object or array')
            allobj.extend(objects(data)); allnodes.extend(nodes(data))
        except (ValueError,TypeError) as e: error(f'Invalid JSON-LD #{i}: {e}')
    for obj in allobj:
        ident=obj.get('@id')
        if isinstance(ident,str) and ident:
            k=uri_key(urljoin(schema_url,ident))
            if set(obj)=={'@id'}: refs.add(k)
            else: defined.add(k)
    for n in allnodes:
        ts=set(t for t in typelist(n) if isinstance(t,str)); types.update(ts)
        if ts & (PAGE_TYPES|{'CreativeWork','Service','Thing','Product','Organization','WebSite','Brand','JewelryStore'}) and blank(n.get('name')): error('Missing entity name: '+','.join(sorted(ts)))
        if 'Thing' in ts and str(n.get('@id','')).endswith('/#industry'): warn('Empty industry slug')
        if profile=='golden-lily' and ts & (PAGE_TYPES|{'Product','BreadcrumbList','Service'}):
            suffix='#breadcrumb' if 'BreadcrumbList' in ts else '#product' if 'Product' in ts else '#service' if 'Service' in ts else '#webpage'
            if not isinstance(n.get('@id'),str) or uri_key(urljoin(schema_url,n['@id']))!=uri_key(schema_url+suffix): error('Unexpected schema @id: '+str(n.get('@id'))+' (expected '+schema_url+suffix+')')
            if 'BreadcrumbList' not in ts and (not isinstance(n.get('url'),str) or uri_key(urljoin(schema_url,n['url']))!=uri_key(schema_url)): error('Unexpected schema URL: '+str(n.get('url')))
        if 'Product' in ts:
            if blank(n.get('sku')): warn('Product missing SKU')
            else: sku.append(str(n['sku']).strip())
            if blank(n.get('description')): warn('Product missing description')
            if not images_ok(n.get('image')): warn('Product image missing or not absolute HTTP(S) URL')
            if profile=='golden-lily':
                for field in ('material','brand','mainEntityOfPage'):
                    if blank(n.get(field)): warn('Product missing '+field)
                if blank(n.get('additionalProperty')): warn('Product missing additionalProperty')
                if 'offers' in n: warn('Product offers present: verify against public catalog')
        if 'PropertyValue' in ts:
            if blank(n.get('name')) or blank(n.get('value')): warn('Empty PropertyValue: '+str(n.get('name','')))
        if 'BreadcrumbList' in ts:
            items=n.get('itemListElement'); valid=isinstance(items,list) and len(items)>=2 and all(isinstance(i,dict) for i in items)
            if not valid: error('BreadcrumbList needs at least two ListItems'); continue
            positions=[i.get('position') for i in items]
            if positions!=list(range(1,len(items)+1)): error('Breadcrumb positions not sequential')
            for j,i in enumerate(items):
                if blank(i.get('name')): error('Breadcrumb missing name')
                item=i.get('item'); item=item.get('@id') if isinstance(item,dict) else item
                if (j<len(items)-1 or item is not None) and not absolute_http(item): warn('Breadcrumb item missing or not absolute URL')
                if profile=='golden-lily' and j==len(items)-1 and absolute_http(item) and uri_key(item)!=uri_key(schema_url): error('Breadcrumb final URL mismatch')
    if expected-types: error('Missing expected types: '+', '.join(sorted(expected-types)))
    if profile=='golden-lily':
        u=urlsplit(schema_url); root=f'{u.scheme}://{u.netloc}/'
        for typ,frag in (('Organization','organization'),('WebSite','website'),('Brand','brand'),('JewelryStore','store')):
            if typ in expected and not any(typ in typelist(n) and isinstance(n.get('@id'),str) and uri_key(urljoin(schema_url,n['@id']))==root+'#'+frag for n in allnodes):
                error('Missing expected global ID: '+root+'#'+frag)
    # Local fragment references must resolve in this document. Cross-page refs
    # checked separately against definitions on discovered pages, not external IDs.
    for ref in sorted(refs-defined):
        if ref.split('#',1)[0]==uri_key(schema_url): error('Unresolved page-local @id: '+ref)
    return types,sku,refs,defined

def audit(url,robot,args,base,canonical):
    code,final,h,html=get(url); p=Page(); errors=[]; warnings=[]; notes=[]
    error=errors.append; warn=warnings.append
    html_ok=code==200 and 'html' in h.get('Content-Type','').lower()
    if html_ok: p.feed(html); p.close()
    else: error('HTML unavailable or unexpected content type')
    title=' '.join(''.join(p.title).split()); desc=first(p,'description').strip()
    canon=p.canonical[0] if p.canonical else ''; og=first(p,'og:image')
    robots='; '.join(p.meta.get('robots',[])+p.meta.get('googlebot',[])+p.meta.get('bingbot',[])+[h.get('X-Robots-Tag','')]).strip('; ')
    # Broad detection, bot-specific scope is reported separately for review.
    noindex=bool(re.search(r'\b(?:noindex|none)\b',robots,re.I))
    timing=h.get('Server-Timing',''); match=re.search(r'ssg-status;desc="([^"]+)"',timing)
    ssg=match[1] if match else ''
    if code!=200: error(f'HTTP {code}')
    if uri_key(final)!=uri_key(url): warn('URL redirects')
    if ssg=='optimized-stale': warn('Stale Framer HTML')
    if not title: error('Missing title')
    if not desc: error('Missing description')
    if len(p.meta.get('description',[]))>1: warn('Multiple descriptions')
    if VAR.search(title+' '+desc): error('Unresolved CMS variable in metadata')
    if not canon: error('Missing canonical')
    elif uri_key(urljoin(final,canon))!=uri_key(final):
        if canonical!=base and uri_key(urljoin(final,canon))==uri_key(canonical+urlsplit(final).path): notes.append('Canonical uses target domain during migration')
        else: warn('Canonical differs from final URL')
    if len(p.canonical)>1: warn('Multiple canonicals')
    if args.expect_noindex:
        if not noindex: error('Expected noindex but not detected')
        else: notes.append('Expected noindex (review bot scope)')
    elif noindex:
        (error if args.expect_index else warn)('noindex/none directive (review bot scope)')
    if not og: warn('Missing og:image')
    elif not absolute_http(og): warn('OG image not absolute HTTP(S) URL')
    if not p.lang: warn('Missing HTML language')
    elif args.lang and p.lang.lower()!=args.lang.lower(): warn('Unexpected HTML language: '+p.lang)
    if len(p.h1)!=1: warn(f'H1 count: {len(p.h1)} (review)')
    if not p.scripts: error('No JSON-LD')
    schema_url=canonical+path_key(urlsplit(final).path)
    types,sku,refs,defined=schema_checks(p,expected_types(final,args.profile),schema_url,args.profile,warn,error)
    blocked=[bot for bot in BOTS if robot and not robot.can_fetch(bot,url)]
    if blocked: warn('robots.txt potential block: '+', '.join(blocked))
    time.sleep(args.delay)
    mc,mf,mh,md,md_ok,method=markdown(url)
    if not md_ok: warn('Markdown not confirmed')
    if md_ok and uri_key(mf.split('?',1)[0])!=uri_key(final): warn('Markdown final URL differs from HTML')
    links=p.links+(md_links(md) if md_ok else [])
    row=dict(url=url,http=code,final_url=final,title=title,description=desc,canonical=canon,robots=robots,noindex=noindex,og_image=og,lang=p.lang,h1_count=len(p.h1),h1=' | '.join(p.h1),jsonld_blocks=len(p.scripts),schema_types=', '.join(sorted(types)),expected_types=', '.join(sorted(expected_types(final,args.profile))),sku=' | '.join(sku),markdown_http=mc,markdown_content_type=mh.get('Content-Type',''),markdown_ok=md_ok,markdown_chars=len(md) if md_ok else 0,markdown_method=method,ssg_status=ssg,server_timing=timing,last_modified=h.get('Last-Modified',''),blocked_bots=', '.join(blocked),schema_target=schema_url)
    return row,errors,warnings,notes,links,refs,defined,sku

def retry_needed(result):
    row,errors,warnings,*_=result
    return row['ssg_status']=='optimized-stale' or row['http'] in (0,429,500,502,503,504) or (row['http']==200 and (bool(errors) or not row['markdown_ok']))

def main(argv=None):
    global UA,SCOPE
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('site',nargs='?'); ap.add_argument('--url')
    ap.add_argument('--canonical-domain',help='Target schema origin; actual HTML canonical may still use staging origin')
    ap.add_argument('--output','--csv',default='seo-audit.csv'); ap.add_argument('--delay',type=float,default=0.6)
    ap.add_argument('--profile',choices=('generic','gusto','golden-lily'),default='generic'); ap.add_argument('--gusto',action='store_true',help='Legacy alias for --profile gusto')
    ap.add_argument('--discover',choices=('sitemap','markdown','all'),default='all',help='markdown uses home + llms + recursive links; all includes sitemap')
    ap.add_argument('--llms-file',type=Path,help='Local llms.txt seed file (useful before publication)')
    ap.add_argument('--seeds-file',type=Path,help='One published URL or path per line; # comments allowed')
    ap.add_argument('--seed',action='append',default=[],help='Extra URL/path; repeatable')
    ap.add_argument('--max-pages',type=int,default=300); ap.add_argument('--user-agent',default=UA)
    ap.add_argument('--recheck','--retries',type=int,default=3,help='Additional full page attempts for incomplete HTML/Markdown')
    ap.add_argument('--lang',help='Expected HTML lang, e.g. en')
    ap.add_argument('--fail-on-error',action='store_true',help='Exit 1 if technical errors or incomplete discovery')
    g=ap.add_mutually_exclusive_group(); g.add_argument('--expect-noindex',action='store_true'); g.add_argument('--expect-index',action='store_true')
    args=ap.parse_args(argv)
    if bool(args.site)==bool(args.url): ap.error('Supply site or --url, not both')
    if args.recheck<0 or args.delay<0 or args.max_pages<1: ap.error('Invalid retries/delay/max-pages')
    if args.gusto: args.profile='gusto'
    try: base=origin(args.url or args.site); canonical=origin(args.canonical_domain or base)
    except ValueError as e: ap.error(str(e))
    UA=args.user_agent; SCOPE=urlsplit(base).netloc.lower()
    if args.profile=='golden-lily' and not args.lang: args.lang='en'
    print(f'Site: {base}\nSchema target: {canonical}\nProfile: {args.profile}; discovery: {args.discover}; UA: {UA}',flush=True)
    rstatus,_,rh,rbody=get(base+'/robots.txt','text/plain'); robot=None
    print(f'robots.txt: HTTP {rstatus}\n{rbody if rstatus==200 else "Not available"}\n',flush=True)
    if rstatus==200 and 'html' not in rh.get('Content-Type','').lower(): robot=RobotFileParser(); robot.parse(rbody.splitlines())
    lc,_,lh,ll=get(base+'/llms.txt','text/plain'); ll_ok=lc==200 and bool(ll.strip()) and 'html' not in lh.get('Content-Type','').lower() and not re.match(r'\s*(?:<!doctype|<html)',ll,re.I)
    print(f'llms.txt: HTTP {lc}; {lh.get("Content-Type", "?")}; {len(ll)} chars; {"available" if ll_ok else "not confirmed"}',flush=True)
    site_flags=[]; incomplete=False
    if not ll_ok: site_flags.append('Published llms.txt not confirmed')
    if robot is None: site_flags.append('robots.txt not confirmed')
    sm=[]
    try: sm=sitemap(base+'/sitemap.xml',SCOPE); print(f'Sitemap: {len(sm)} URLs',flush=True)
    except (ValueError,ET.ParseError) as e: site_flags.append('Sitemap: '+str(e)); print(site_flags[-1],flush=True)
    if not sm:
        if args.expect_index: site_flags.append('Empty/unavailable sitemap in launch mode')
        elif args.expect_noindex: print('Empty sitemap expected in noindex mode (if all pages excluded).')
    queue=deque(); seen=set(); sources=defaultdict(set); sitemap_keys=set(); rows=[]; details=[]
    def add(raw,current,source):
        url=page_url(raw,current,base,canonical)
        if not url: return
        sources[url].add(source)
        if url not in seen: seen.add(url); queue.append(url)
    for s in sm:
        u=page_url(s,base+'/',base,canonical)
        if u: sitemap_keys.add(u)
        if args.discover in ('all','sitemap'): add(s,base+'/','sitemap')
    if args.discover!='sitemap':
        add('/',base+'/','home')
        if ll_ok:
            for u in md_links(ll): add(u,base+'/llms.txt','llms')
        if args.profile=='golden-lily':
            for s in GOLD_SEEDS: add(s,base+'/','profile')
    try:
        if args.llms_file:
            for u in md_links(args.llms_file.read_text(encoding='utf-8-sig')): add(u,base+'/llms.txt','local-llms')
        if args.seeds_file:
            for s in args.seeds_file.read_text(encoding='utf-8-sig').splitlines():
                if s.strip() and not s.lstrip().startswith('#'): add(s,base+'/','seed-file')
    except OSError as e: ap.error(str(e))
    for s in args.seed: add(s,base+'/','seed')
    if not queue: ap.error('No URLs to audit; use --discover all or provide seeds')
    while queue and len(rows)<args.max_pages:
        url=queue.popleft(); result=audit(url,robot,args,base,canonical); initial=result[0]['server_timing']; attempts=1
        for i in range(args.recheck):
            if not retry_needed(result): break
            time.sleep(max(2,args.delay)); result=audit(url,robot,args,base,canonical); attempts+=1
        row,errors,warnings,notes,links,refs,defined,sku=result
        row['attempts']=attempts; row['initial_server_timing']=initial
        if args.discover!='sitemap' and row['http']==200:
            for link in links: add(link,row['final_url'],'link:'+urlsplit(url).path)
        rows.append(row); details.append((errors,warnings,notes,refs,defined,sku))
        print(f'[{len(rows)}; queued {len(queue)}] {row["http"]} {url} — '+(' | '.join(errors+warnings) or 'OK'),flush=True)
        time.sleep(args.delay)
    if queue: incomplete=True; site_flags.append(f'Page limit reached; {len(queue)} queued URLs not audited')
    all_defs=set().union(*(d[4] for d in details)); audited_docs={uri_key(r['schema_target']) for r in rows if r['http']==200 and r['ssg_status']!='optimized-stale'}
    for i,(row,d) in enumerate(zip(rows,details)):
        errors,warnings,notes,refs,defined,sku=d
        for ref in sorted(refs-all_defs):
            if ref.split('#',1)[0] in audited_docs and ref.split('#',1)[0]!=uri_key(row['schema_target']): warnings.append('Unresolved @id on audited document: '+ref)
        row['discovery_sources']=' | '.join(sorted(sources[row['url']]))
        row['in_sitemap']=row['url'] in sitemap_keys
        if args.expect_index and row['http']==200 and not row['noindex'] and not row['in_sitemap']: warnings.append('Indexable discovered URL absent from sitemap')
        if args.expect_noindex and row['noindex'] and row['in_sitemap']: warnings.append('noindex page present in sitemap')
    # Deduplicate by final URL: aliases are not duplicate content or SKU.
    for field in ('title','description','og_image'):
        groups=defaultdict(set)
        for row in rows:
            if row[field] and row['http']==200 and row['ssg_status']!='optimized-stale': groups[row[field].casefold() if field!='og_image' else row[field]].add(uri_key(row['final_url']))
        for row,d in zip(rows,details):
            key=row[field].casefold() if field!='og_image' else row[field]
            if len(groups[key])>1:
                (d[2] if field=='og_image' else d[1]).append(f'{"Shared OG image" if field=="og_image" else "Duplicate "+field} ({len(groups[key])} pages)')
    skus=defaultdict(set)
    for row,d in zip(rows,details):
        if row['http']==200 and row['ssg_status']!='optimized-stale':
            for sku in d[5]: skus[sku.casefold()].add(uri_key(row['final_url']))
    for row,d in zip(rows,details):
        for sku in set(d[5]):
            if len(skus[sku.casefold()])>1: d[1].append('Duplicate SKU: '+sku)
        row['errors']=' | '.join(dict.fromkeys(d[0])); row['warnings']=' | '.join(dict.fromkeys(d[1])); row['notes']=' | '.join(dict.fromkeys(d[2])); row['issues']=' | '.join(filter(None,[row['errors'],row['warnings']]))
        row['status']='ERROR' if row['errors'] else 'REVIEW' if row['warnings'] else 'OK'
    with open(args.output,'w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print('\nSummary: '+str(dict(Counter(r['status'] for r in rows))))
    print(f'Pages audited: {len(rows)}; Markdown confirmed: {sum(r["markdown_ok"] for r in rows)}; distinct final URLs: {len({uri_key(r["final_url"]) for r in rows if r["http"]==200})}')
    if args.profile=='golden-lily':
        for prefix in ('/piece-page/','/suites/','/cp-by-type/','/cp-by-gemstone/','/legal/'):
            print(prefix, len({uri_key(r['final_url']) for r in rows if r['http']==200 and urlsplit(r['final_url']).path.startswith(prefix)}))
    for flag in site_flags: print('SITE REVIEW:',flag)
    print('CSV: '+args.output+'\nHeuristics only: not full Schema.org validation, crawler access proof or indexing proof. Unlinked CMS entries require explicit seeds. Shared OG images may be intentional. robots.txt checks are approximate.')
    return int(args.fail_on_error and (incomplete or any(r['errors'] for r in rows) or (args.expect_index and bool(site_flags))))

if __name__=='__main__': sys.exit(main())
