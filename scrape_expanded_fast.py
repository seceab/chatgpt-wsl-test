from __future__ import annotations
import concurrent.futures as cf
import hashlib, html as html_lib, io, json, re, urllib.parse
from pathlib import Path
from typing import Any
import imagehash, requests
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageOps
OUT=Path('out'); IMGDIR=OUT/'images'; SHEETDIR=OUT/'contact-sheets'; RAWDIR=OUT/'raw-pages'
UA='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/150 Safari/537.36'
SOURCES=[('boredpanda_funny_worst','https://www.boredpanda.com/funny-worst-tattoo-fails/'),('inked_100_worst','https://inkedmag.com/original-news/100-worst-tattoo-fails'),('knowyourmeme_terrible_26','https://trending.knowyourmeme.com/editorials/collections/26-photos-of-terrible-tattoo-fails'),('boredpanda_bad_pics','https://www.boredpanda.com/bad-tattoos-pics/'),('boredpanda_bodyartmuseum','https://www.boredpanda.com/crazy-bad-cringe-tattoos-bodyartmuseum/'),('knowyourmeme_bad_28','https://trending.knowyourmeme.com/editorials/collections/28-bad-tattoo-designs-that-are-now-permanent-mistakes'),('acidcow_portraits_38','https://acidcow.com/pics/33497-the-worst-examples-of-portrait-tattoos-38-pics.html'),('technocrazed_worst_19','https://www.technocrazed.com/top-25-worst-tattoo-examples-photo-gallery'),('thunderdungeon_regrettable','https://thunderdungeon.com/2025/04/15/regrettable-tattoos/'),('happyfacts_portrait_fails','https://www.happyfacts.co/article/top-37-portrait-tattoos-that-were-total-fails/'),('justsomething_portrait_fails','https://justsomething.co/32-hilarious-portrait-tattoo-fails-ever/'),('curioctopus_bad_tattoos','https://www.curioctopus.se/read/45164/12-personer-som-borde-ha-tankt-efter-innan-de-tatuerade-sig'),('them_readers_bad','https://www.them.us/story/best-bad-queer-tattoos')]
REDDIT=['shittytattoos','badtattoos','tattoofails']; IMGEXT=re.compile(r'\.(?:jpe?g|png|webp)(?:$|[?#])',re.I); URLRE=re.compile(r'https?:\\?/\\?/[^"\'<>\s]+?(?:jpe?g|png|webp)(?:\?[^"\'<>\s]*)?',re.I)
BAD=('avatar','logo','icon','sprite','emoji','tracking','pixel','doubleclick','adsystem','gravatar','favicon','badge','author','profile','placeholder','newsletter','app-store','google-play','comment','social','share-button','loading','spinner','advertisement','1x1','transparent.gif')
def norm(v,base):
    if not v:return None
    v=html_lib.unescape(v.strip()).replace('\\/','/')
    if v.startswith('//'):v='https:'+v
    try:v=urllib.parse.urljoin(base,v)
    except:return None
    if not v.startswith(('http://','https://')) or any(x in v.lower() for x in BAD):return None
    return v
def accept(sid,u,cap=''):
    l=u.lower();c=cap.lower()
    if sid=='acidcow_portraits_38':return 'horrible_portrait_tattoos_' in l
    if sid=='technocrazed_worst_19':return 'worst-tattoo' in l or 'worst_tattoo' in l
    if sid.startswith('boredpanda_'):return ('boredpanda' in l and ('tattoo' in l or 'blog/wp-content/uploads' in l)) or 'tattoo' in c
    if sid.startswith('knowyourmeme_'):return ('kym-cdn' in l or 'knowyourmeme' in l) and ('tattoo' in c or 'photos/images/newsfeed' in l)
    if sid=='inked_100_worst':return ('inked' in l or 'cloudfront' in l) and ('tattoo' in c or 'image' in l)
    if sid=='thunderdungeon_regrettable':return 'thunderdungeon' in l and ('tattoo' in l or 'uploads' in l)
    if sid=='happyfacts_portrait_fails':return ('happyfacts' in l or 'cloudfront' in l) and ('tattoo' in c or 'portrait' in c or 'uploads' in l)
    if sid=='justsomething_portrait_fails':return ('justsomething' in l or 'uploads' in l) and ('tattoo' in c or 'portrait' in c or 'uploads' in l)
    if sid=='curioctopus_bad_tattoos':return 'curioctopus' in l or 'tatu' in c or 'tattoo' in c
    if sid=='them_readers_bad':return ('them.us' in l or 'condenast' in l) and ('tattoo' in c or 'image' in l)
    return True
def extract(text,base,sid,page_url=None,archive=None):
    soup=BeautifulSoup(text,'lxml');found={}
    def add(v,cap=''):
        u=norm(v,base)
        if u and accept(sid,u,cap):found.setdefault(u,{'source_id':sid,'page_url':page_url or base,'archive_page_url':archive,'url':u,'caption':cap})
    for im in soup.find_all('img'):
        cap=' '.join(filter(None,[im.get('alt',''),im.get('title','')])).strip()
        for a in ('src','data-src','data-lazy-src','data-original','data-image','data-url','data-full','data-large-file'):add(im.get(a,''),cap)
        for a in ('srcset','data-srcset'):
            opts=[]
            for b in (im.get(a,'') or '').split(','):
                p=b.strip().split()
                if p:
                    w=0
                    if len(p)>1 and p[1].endswith('w'):
                        try:w=int(p[1][:-1])
                        except:pass
                    opts.append((w,p[0]))
            if opts:add(max(opts)[1],cap)
    for a in soup.find_all('a',href=True):
        if IMGEXT.search(a['href']):add(a['href'],a.get_text(' ',strip=True))
    for m in soup.find_all('meta'):
        if m.get('property') in ('og:image','og:image:secure_url') or m.get('name') in ('twitter:image','twitter:image:src'):add(m.get('content',''))
    for raw in URLRE.findall(text):add(raw)
    return list(found.values())
def get_page(pair):
    sid,url=pair
    try:
        r=requests.get(url,timeout=(10,35),headers={'User-Agent':UA});print('PAGE',sid,r.status_code,len(r.content),flush=True)
        if r.status_code==200:return sid,url,r.text
    except Exception as e:print('PAGE_ERR',sid,repr(e),flush=True)
    return sid,url,''
def reddit_items():
    out=[]
    for sub in REDDIT:
        try:
            r=requests.get(f'https://www.reddit.com/r/{sub}/top.json',params={'t':'all','limit':100,'raw_json':1},timeout=(10,35),headers={'User-Agent':'TattooResearchBot/1.0'});print('REDDIT',sub,r.status_code,flush=True)
            if r.status_code!=200:continue
            for ch in r.json()['data'].get('children',[]):
                p=ch.get('data',{});page='https://www.reddit.com'+p.get('permalink','');cap=p.get('title','');urls=[]
                for k in ('url_overridden_by_dest','url'):
                    if p.get(k):urls.append(p[k])
                for im in p.get('preview',{}).get('images',[]):
                    if im.get('source',{}).get('url'):urls.append(im['source']['url'])
                md=p.get('media_metadata',{})
                for it in p.get('gallery_data',{}).get('items',[]):
                    u=md.get(it.get('media_id'),{}).get('s',{}).get('u')
                    if u:urls.append(u)
                for u in urls:
                    u=norm(u,page)
                    if u and IMGEXT.search(u):out.append({'source_id':'reddit_'+sub,'page_url':page,'archive_page_url':None,'url':u,'caption':cap})
        except Exception as e:print('REDDIT_ERR',sub,repr(e),flush=True)
    return out
def wayback_items():
    inv=[];out=[];params=[('url','horribletattoos.blogspot.com/*'),('output','json'),('filter','statuscode:200'),('filter','mimetype:text/html'),('collapse','urlkey'),('fl','timestamp,original,digest'),('from','2006'),('to','2012'),('limit','500')]
    try:
        r=requests.get('https://web.archive.org/cdx/search/cdx',params=params,timeout=(10,60),headers={'User-Agent':UA});print('CDX',r.status_code,len(r.content),flush=True);rows=r.json()[1:] if r.status_code==200 else []
    except Exception as e:print('CDX_ERR',repr(e),flush=True);rows=[]
    rows=rows[:250]
    def fetch(row):
        ts,orig=row[0],row[1];snap=f'https://web.archive.org/web/{ts}id_/{orig}'
        try:
            rr=requests.get(snap,timeout=(10,25),headers={'User-Agent':UA});return ts,orig,snap,rr.status_code,rr.text if rr.status_code==200 else ''
        except:return ts,orig,snap,'error',''
    with cf.ThreadPoolExecutor(max_workers=16) as ex:
        for ts,orig,snap,status,text in ex.map(fetch,rows):
            inv.append({'timestamp':ts,'original':orig,'snapshot_url':snap,'status':status})
            if text:out.extend(extract(text,snap,'wayback_horrible_tattoos',orig,snap))
    print('WAYBACK',len(inv),len(out),flush=True);return out,inv
def dl(item):
    urls=[item['url']];m=re.search(r'https://web\.archive\.org/web/\d+(?:id_)?/(https?://.+)',item['url'])
    if m:urls.append(m.group(1))
    for u in urls:
        try:
            r=requests.get(u,timeout=(8,20),headers={'User-Agent':UA,'Accept':'image/*,*/*;q=0.8','Referer':item.get('archive_page_url') or item.get('page_url') or ''})
            if r.status_code!=200 or len(r.content)<12000 or len(r.content)>25000000:continue
            im=Image.open(io.BytesIO(r.content));im.load();im=ImageOps.exif_transpose(im).convert('RGB');w,h=im.size
            if min(w,h)<260 or w*h<160000 or max(w/h,h/w)>4.2:continue
            return item,r.content,im,u
        except:pass
    return item,None,None,None
def sheets(records):
    SHEETDIR.mkdir(parents=True,exist_ok=True);cw,ch,cols,rows=300,360,5,4;n=cols*rows
    for start in range(0,len(records),n):
        c=Image.new('RGB',(cw*cols,ch*rows),'white');d=ImageDraw.Draw(c)
        for j,r in enumerate(records[start:start+n]):
            im=Image.open(IMGDIR/r['filename']).convert('RGB');t=ImageOps.contain(im,(cw-16,ch-58));x=(j%cols)*cw+(cw-t.width)//2;y=(j//cols)*ch+6;c.paste(t,(x,y));d.text(((j%cols)*cw+6,(j//cols)*ch+ch-45),f"{r['id']} | {r['source_id']}",fill='black')
        c.save(SHEETDIR/f'sheet-{start//n+1:03d}.jpg',quality=90)
def main():
    OUT.mkdir(exist_ok=True);IMGDIR.mkdir(parents=True,exist_ok=True);RAWDIR.mkdir(parents=True,exist_ok=True);base=[imagehash.hex_to_hash(x) for x in Path('baseline_phashes.txt').read_text().splitlines() if x];items=[]
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        for sid,url,text in ex.map(get_page,SOURCES):
            if text:(RAWDIR/f'{sid}.html').write_text(text);items.extend(extract(text,url,sid))
    items.extend(reddit_items());wb,winv=wayback_items();items.extend(wb);uniq=[];seen=set()
    for x in items:
        if x['url'] not in seen:seen.add(x['url']);uniq.append(x)
    print('URLS',len(uniq),flush=True);results=[]
    with cf.ThreadPoolExecutor(max_workers=20) as ex:
        for got in ex.map(dl,uniq,chunksize=1):results.append(got)
    records=[];fails=[];sha_seen=set();ph_seen=[]
    for item,raw,im,resolved in results:
        if raw is None:fails.append({'source_id':item['source_id'],'page_url':item['page_url'],'image_url':item['url'],'reason':'download_or_validation_failed'});continue
        sha=hashlib.sha256(raw).hexdigest();ph=imagehash.phash(im)
        if sha in sha_seen or any(ph-x<=4 for x in ph_seen):continue
        if any(ph-x<=5 for x in base):fails.append({'source_id':item['source_id'],'page_url':item['page_url'],'image_url':item['url'],'reason':'duplicate_of_existing_pack'});continue
        sha_seen.add(sha);ph_seen.append(ph);i=len(records)+1;fn=f'candidate-{i:04d}.jpg';im.save(IMGDIR/fn,'JPEG',quality=94,optimize=True);records.append({'id':f'candidate-{i:04d}','filename':fn,'source_id':item['source_id'],'source_page':item['page_url'],'archive_page_url':item.get('archive_page_url'),'source_image_url':item['url'],'resolved_download_url':resolved,'source_caption':item.get('caption','')[:700],'width':im.width,'height':im.height,'sha256_source':sha,'phash':str(ph),'review_status':'pending_manual_visual_review','title':'','funny_score':None,'fail_score':None})
    sheets(records);src=[{'id':a,'url':b} for a,b in SOURCES]+[{'id':'reddit_'+s,'url':'https://www.reddit.com/r/'+s+'/'} for s in REDDIT]+[{'id':'wayback_horrible_tattoos','url':'https://web.archive.org/web/*/horribletattoos.blogspot.com/*'}]
    (OUT/'metadata.pending.json').write_text(json.dumps({'schema_version':2,'candidate_count':len(records),'score_scale':{'funny_score':'1-10 integer','fail_score':'1-10 integer'},'sources':src,'images':records},indent=2,ensure_ascii=False));(OUT/'download-failures.json').write_text(json.dumps(fails,indent=2,ensure_ascii=False));(OUT/'wayback-inventory.json').write_text(json.dumps(winv,indent=2,ensure_ascii=False));(OUT/'run-summary.json').write_text(json.dumps({'candidate_count':len(records),'unique_urls':len(uniq),'failures':len(fails),'wayback_pages':len(winv)},indent=2));print('DONE',len(records),len(uniq),len(fails),flush=True)
if __name__=='__main__':main()
