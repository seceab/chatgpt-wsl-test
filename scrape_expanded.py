from __future__ import annotations

import hashlib
import html as html_lib
import io
import json
import re
import time
import urllib.parse
from pathlib import Path
from typing import Any

import imagehash
import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageOps
from playwright.sync_api import sync_playwright

OUT = Path('out')
IMGDIR = OUT / 'images'
SHEETDIR = OUT / 'contact-sheets'
RAWDIR = OUT / 'raw-pages'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150 Safari/537.36'

SOURCES = [
    {'id':'boredpanda_funny_worst','url':'https://www.boredpanda.com/funny-worst-tattoo-fails/'},
    {'id':'inked_100_worst','url':'https://inkedmag.com/original-news/100-worst-tattoo-fails'},
    {'id':'knowyourmeme_terrible_26','url':'https://trending.knowyourmeme.com/editorials/collections/26-photos-of-terrible-tattoo-fails'},
    {'id':'boredpanda_bad_pics','url':'https://www.boredpanda.com/bad-tattoos-pics/'},
    {'id':'boredpanda_bodyartmuseum','url':'https://www.boredpanda.com/crazy-bad-cringe-tattoos-bodyartmuseum/'},
    {'id':'knowyourmeme_bad_28','url':'https://trending.knowyourmeme.com/editorials/collections/28-bad-tattoo-designs-that-are-now-permanent-mistakes'},
    {'id':'acidcow_portraits_38','url':'https://acidcow.com/pics/33497-the-worst-examples-of-portrait-tattoos-38-pics.html'},
    {'id':'technocrazed_worst_19','url':'https://www.technocrazed.com/top-25-worst-tattoo-examples-photo-gallery'},
    {'id':'thunderdungeon_regrettable','url':'https://thunderdungeon.com/2025/04/15/regrettable-tattoos/'},
    {'id':'happyfacts_portrait_fails','url':'https://www.happyfacts.co/article/top-37-portrait-tattoos-that-were-total-fails/'},
    {'id':'justsomething_portrait_fails','url':'https://justsomething.co/32-hilarious-portrait-tattoo-fails-ever/'},
    {'id':'curioctopus_bad_tattoos','url':'https://www.curioctopus.se/read/45164/12-personer-som-borde-ha-tankt-efter-innan-de-tatuerade-sig'},
    {'id':'them_readers_bad','url':'https://www.them.us/story/best-bad-queer-tattoos'},
]
REDDIT_SUBS = ['shittytattoos', 'badtattoos', 'tattoofails']
IMAGE_EXT_RE = re.compile(r'\.(?:jpe?g|png|webp)(?:$|[?#])', re.I)
URL_RE = re.compile(r'https?:\\?/\\?/[^"\'<>\s]+?(?:jpe?g|png|webp)(?:\?[^"\'<>\s]*)?', re.I)
BAD_URL_BITS = ('avatar','logo','icon','sprite','emoji','tracking','pixel','doubleclick','adsystem','gravatar','favicon','badge','author','profile','placeholder','newsletter','app-store','google-play','comment','social','share-button','loading','spinner','banner-ad','advertisement','1x1','transparent.gif')

def norm_url(value: str, base: str) -> str | None:
    if not value:
        return None
    value = html_lib.unescape(value.strip()).replace('\\/', '/')
    if value.startswith('//'):
        value = 'https:' + value
    try:
        value = urllib.parse.urljoin(base, value)
    except Exception:
        return None
    if not value.startswith(('http://','https://')):
        return None
    if any(bit in value.lower() for bit in BAD_URL_BITS):
        return None
    return value

def source_accept(source_id: str, url: str, caption: str = '') -> bool:
    low = url.lower(); cap = caption.lower()
    if source_id == 'acidcow_portraits_38':
        return 'horrible_portrait_tattoos_' in low or ('acidcow' in low and 'tattoo' in low)
    if source_id == 'technocrazed_worst_19':
        return 'worst-tattoo' in low or 'worst_tattoo' in low
    if source_id.startswith('boredpanda_'):
        return ('boredpanda' in low and any(x in low for x in ('tattoo','bad-','cringe','bodyart','blog/wp-content/uploads'))) or 'tattoo' in cap
    if source_id.startswith('knowyourmeme_'):
        return ('kym-cdn' in low or 'knowyourmeme' in low) and ('tattoo' in cap or 'photos/images/newsfeed' in low)
    if source_id == 'inked_100_worst':
        return ('inked' in low or 'cloudfront' in low) and ('tattoo' in cap or 'image' in low)
    if source_id == 'thunderdungeon_regrettable':
        return 'thunderdungeon' in low and ('tattoo' in low or 'wp-content/uploads' in low)
    if source_id == 'happyfacts_portrait_fails':
        return ('happyfacts' in low or 'cloudfront' in low) and ('tattoo' in cap or 'portrait' in cap or 'uploads' in low)
    if source_id == 'justsomething_portrait_fails':
        return ('justsomething' in low or 'wp-content/uploads' in low) and ('tattoo' in cap or 'portrait' in cap or 'uploads' in low)
    if source_id == 'curioctopus_bad_tattoos':
        return ('curioctopus' in low or 'cdn' in low) and ('tatu' in cap or 'tattoo' in cap or 'image' in low)
    if source_id == 'them_readers_bad':
        return ('them.us' in low or 'media' in low or 'condenast' in low) and ('tattoo' in cap or 'image' in low)
    return True

def extract_candidates(html: str, base: str, source_id: str) -> list[dict[str,str]]:
    soup = BeautifulSoup(html, 'lxml')
    found: dict[str, dict[str,str]] = {}
    attrs = ('src','data-src','data-lazy-src','data-original','data-image','data-url','data-full','data-large-file')
    for img in soup.find_all('img'):
        caption = ' '.join(filter(None, [img.get('alt',''), img.get('title','')])).strip()
        for attr in attrs:
            u = norm_url(img.get(attr,''), base)
            if u and source_accept(source_id,u,caption):
                found.setdefault(u, {'url':u,'caption':caption,'page_url':base})
        for attr in ('srcset','data-srcset'):
            choices=[]
            for bit in (img.get(attr,'') or '').split(','):
                p=bit.strip().split()
                if not p: continue
                u=norm_url(p[0],base)
                if not u or not source_accept(source_id,u,caption): continue
                width=0
                if len(p)>1 and p[1].endswith('w'):
                    try: width=int(p[1][:-1])
                    except ValueError: pass
                choices.append((width,u))
            if choices:
                u=max(choices)[1]
                found.setdefault(u, {'url':u,'caption':caption,'page_url':base})
    for a in soup.find_all('a', href=True):
        href = norm_url(a.get('href',''), base)
        if href and IMAGE_EXT_RE.search(href):
            caption = a.get_text(' ',strip=True)
            if source_accept(source_id,href,caption):
                found.setdefault(href, {'url':href,'caption':caption,'page_url':base})
    for meta in soup.find_all('meta'):
        if meta.get('property') in ('og:image','og:image:secure_url') or meta.get('name') in ('twitter:image','twitter:image:src'):
            u=norm_url(meta.get('content',''),base)
            if u and source_accept(source_id,u,''):
                found.setdefault(u, {'url':u,'caption':'','page_url':base})
    for raw in URL_RE.findall(html):
        u=norm_url(raw,base)
        if u and source_accept(source_id,u,''):
            found.setdefault(u, {'url':u,'caption':'','page_url':base})
    return list(found.values())

def fetch_rendered_pages() -> list[dict[str,str]]:
    RAWDIR.mkdir(parents=True, exist_ok=True)
    pages=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True, args=['--disable-blink-features=AutomationControlled'])
        ctx=browser.new_context(user_agent=UA, viewport={'width':1440,'height':1100}, ignore_https_errors=True)
        for src in SOURCES:
            page=ctx.new_page()
            try:
                print('PAGE',src['id'],src['url'],flush=True)
                page.goto(src['url'], wait_until='domcontentloaded', timeout=120000)
                for _ in range(25):
                    for text in ('Load more','Show more','View more','Continue reading'):
                        try:
                            loc=page.get_by_text(text, exact=False)
                            if loc.count() and loc.first.is_visible(timeout=100): loc.first.click(timeout=500)
                        except Exception: pass
                    page.mouse.wheel(0,1800); page.wait_for_timeout(450)
                html=page.content()
                (RAWDIR/f"{src['id']}.html").write_text(html,encoding='utf-8')
                pages.append({'source_id':src['id'],'page_url':src['url'],'html':html})
                print('HTML',src['id'],len(html),flush=True)
            except Exception as e:
                print('PAGE_ERROR',src['id'],repr(e),flush=True)
                try:
                    r=requests.get(src['url'],timeout=60,headers={'User-Agent':UA})
                    if r.ok:
                        html=r.text
                        (RAWDIR/f"{src['id']}.html").write_text(html,encoding='utf-8')
                        pages.append({'source_id':src['id'],'page_url':src['url'],'html':html})
                except Exception as e2: print('FALLBACK_ERROR',src['id'],repr(e2),flush=True)
            finally: page.close()
        browser.close()
    return pages

def reddit_candidates(session: requests.Session) -> list[dict[str,str]]:
    out=[]
    for sub in REDDIT_SUBS:
        after=None
        for page_no in range(2):
            params={'t':'all','limit':100,'raw_json':1}
            if after: params['after']=after
            try:
                r=session.get(f'https://www.reddit.com/r/{sub}/top.json',params=params,timeout=60,headers={'User-Agent':'TattooResearchBot/1.0'})
                print('REDDIT',sub,page_no,r.status_code,flush=True)
                if r.status_code!=200: break
                data=r.json()['data']
                for child in data.get('children',[]):
                    post=child.get('data',{}); page_url='https://www.reddit.com'+post.get('permalink',''); title=post.get('title',''); urls=[]
                    for key in ('url_overridden_by_dest','url'):
                        if post.get(key): urls.append(post[key])
                    for im in post.get('preview',{}).get('images',[]):
                        if im.get('source',{}).get('url'): urls.append(im['source']['url'])
                    media=post.get('media_metadata',{})
                    for item in post.get('gallery_data',{}).get('items',[]):
                        s=media.get(item.get('media_id'),{}).get('s',{})
                        if s.get('u'): urls.append(s['u'])
                    for u in urls:
                        u=norm_url(u,page_url)
                        if u and IMAGE_EXT_RE.search(u): out.append({'source_id':f'reddit_{sub}','page_url':page_url,'url':u,'caption':title})
                after=data.get('after')
                if not after: break
                time.sleep(1)
            except Exception as e:
                print('REDDIT_ERROR',sub,repr(e),flush=True); break
    return out

def wayback_candidates(session: requests.Session) -> tuple[list[dict[str,str]],list[dict[str,Any]]]:
    candidates=[]; inventory=[]; domain='horribletattoos.blogspot.com'
    params={'url':f'{domain}/*','output':'json','filter':['statuscode:200','mimetype:text/html'],'collapse':'urlkey','fl':'timestamp,original,digest','from':'2006','to':'2012','limit':'1000'}
    try:
        r=session.get('https://web.archive.org/cdx/search/cdx',params=params,timeout=120)
        print('WAYBACK_CDX',r.status_code,len(r.content),flush=True); r.raise_for_status(); rows=r.json()
    except Exception as e:
        print('WAYBACK_CDX_ERROR',repr(e),flush=True); return candidates,inventory
    seen_pages=set()
    for row in rows[1:]:
        if len(row)<2: continue
        ts,original=row[0],row[1]
        if original in seen_pages: continue
        seen_pages.add(original); snap=f'https://web.archive.org/web/{ts}id_/{original}'
        try:
            rr=session.get(snap,timeout=90,headers={'User-Agent':UA})
            inventory.append({'timestamp':ts,'original':original,'snapshot_url':snap,'status':rr.status_code})
            if rr.status_code!=200 or len(rr.content)<500: continue
            for item in extract_candidates(rr.text,snap,'wayback_horrible_tattoos'):
                item['source_id']='wayback_horrible_tattoos'; item['page_url']=original; item['archive_page_url']=snap; candidates.append(item)
        except Exception as e:
            inventory.append({'timestamp':ts,'original':original,'snapshot_url':snap,'status':'error','error':repr(e)})
        if len(seen_pages)>=350: break
    print('WAYBACK_PAGES',len(seen_pages),'CANDIDATES',len(candidates),flush=True)
    return candidates,inventory

def download_image(session: requests.Session, item: dict[str,str]) -> tuple[bytes,Image.Image,str] | None:
    attempts=[item['url']]
    m=re.search(r'https://web\.archive\.org/web/\d+(?:id_)?/(https?://.+)',item['url'])
    if m: attempts.append(m.group(1))
    for attempt in attempts:
        try:
            headers={'User-Agent':UA,'Accept':'image/avif,image/webp,image/apng,image/*,*/*;q=0.8','Referer':item.get('archive_page_url') or item.get('page_url') or ''}
            r=session.get(attempt,timeout=45,headers=headers,allow_redirects=True)
            if r.status_code!=200: continue
            if not ('image' in r.headers.get('content-type','').lower() or IMAGE_EXT_RE.search(attempt)): continue
            if len(r.content)<12000 or len(r.content)>25_000_000: continue
            im=Image.open(io.BytesIO(r.content)); im.load(); im=ImageOps.exif_transpose(im).convert('RGB')
            w,h=im.size
            if min(w,h)<260 or w*h<160_000 or max(w/h,h/w)>4.2: continue
            return r.content,im,attempt
        except Exception: continue
    return None

def make_sheets(records:list[dict[str,Any]]) -> None:
    SHEETDIR.mkdir(parents=True,exist_ok=True); cell_w,cell_h,cols,rows=300,360,5,4; n=cols*rows
    for start in range(0,len(records),n):
        canvas=Image.new('RGB',(cell_w*cols,cell_h*rows),'white'); draw=ImageDraw.Draw(canvas)
        for j,rec in enumerate(records[start:start+n]):
            im=Image.open(IMGDIR/rec['filename']).convert('RGB'); thumb=ImageOps.contain(im,(cell_w-16,cell_h-58)); col=j%cols; row=j//cols
            canvas.paste(thumb,(col*cell_w+(cell_w-thumb.width)//2,row*cell_h+6)); draw.text((col*cell_w+6,row*cell_h+cell_h-45),f"{rec['id']} | {rec['source_id']}",fill='black')
        canvas.save(SHEETDIR/f'sheet-{start//n+1:03d}.jpg',quality=90)

def main() -> None:
    OUT.mkdir(exist_ok=True); IMGDIR.mkdir(parents=True,exist_ok=True)
    baseline_ph=[imagehash.hex_to_hash(x.strip()) for x in Path('baseline_phashes.txt').read_text(encoding='utf-8').splitlines() if x.strip()]
    pages=fetch_rendered_pages(); session=requests.Session(); session.headers.update({'User-Agent':UA}); all_items=[]
    for page in pages:
        found=extract_candidates(page['html'],page['page_url'],page['source_id']); print('FOUND',page['source_id'],len(found),flush=True)
        for item in found: item['source_id']=page['source_id']; all_items.append(item)
    all_items.extend(reddit_candidates(session)); wb,wb_inventory=wayback_candidates(session); all_items.extend(wb)
    attempted=set(); exact_seen=set(); phashes=[]; records=[]; failures=[]
    for item in all_items:
        url=item['url']
        if url in attempted: continue
        attempted.add(url); got=download_image(session,item)
        if not got:
            failures.append({'source_id':item.get('source_id'),'page_url':item.get('page_url'),'image_url':url,'reason':'download_or_image_validation_failed'}); continue
        raw,im,resolved=got; sha=hashlib.sha256(raw).hexdigest()
        if sha in exact_seen: continue
        ph=imagehash.phash(im)
        if any(ph-old<=5 for old in baseline_ph):
            failures.append({'source_id':item.get('source_id'),'page_url':item.get('page_url'),'image_url':url,'reason':'duplicate_of_existing_pack'}); continue
        if any(ph-old<=4 for old in phashes): continue
        exact_seen.add(sha); phashes.append(ph); idx=len(records)+1; filename=f'candidate-{idx:04d}.jpg'; im.save(IMGDIR/filename,'JPEG',quality=94,optimize=True)
        records.append({'id':f'candidate-{idx:04d}','filename':filename,'source_id':item.get('source_id'),'source_page':item.get('page_url'),'archive_page_url':item.get('archive_page_url'),'source_image_url':url,'resolved_download_url':resolved,'source_caption':(item.get('caption') or '')[:700],'width':im.width,'height':im.height,'sha256_source':sha,'phash':str(ph),'review_status':'pending_manual_visual_review','title':'','funny_score':None,'fail_score':None})
        if len(records)>=850: break
    make_sheets(records)
    payload={'schema_version':2,'description':'Expanded candidate collection. Every file still requires manual visual review before final inclusion.','candidate_count':len(records),'score_scale':{'funny_score':'1-10 integer','fail_score':'1-10 integer'},'sources':SOURCES+[{'id':f'reddit_{s}','url':f'https://www.reddit.com/r/{s}/'} for s in REDDIT_SUBS]+[{'id':'wayback_horrible_tattoos','url':'https://web.archive.org/web/*/horribletattoos.blogspot.com/*'}],'images':records}
    (OUT/'metadata.pending.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    (OUT/'download-failures.json').write_text(json.dumps(failures,ensure_ascii=False,indent=2),encoding='utf-8')
    (OUT/'wayback-inventory.json').write_text(json.dumps(wb_inventory,ensure_ascii=False,indent=2),encoding='utf-8')
    (OUT/'run-summary.json').write_text(json.dumps({'candidate_count':len(records),'attempted_urls':len(attempted),'failures':len(failures),'wayback_pages':len(wb_inventory)},indent=2),encoding='utf-8')
    print('DONE',len(records),'attempted',len(attempted),'failures',len(failures),flush=True)

if __name__=='__main__': main()
