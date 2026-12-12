
# Revisión nocturna del podcast Guerrero Abogados (v2). Todo el estado vive en el repositorio GitHub
# guerreroabogadosasociados-web/podcast: episodes.json, feed.xml, tools/pending.json, tools/channel_desc.txt.
# Uso en el workbench de Composio:
#   r,e=run_composio_tool("GITHUB_GET_REPOSITORY_CONTENT",{"owner":"guerreroabogadosasociados-web","repo":"podcast","path":"tools/nightly.py"},account="github_unice-mode")
#   import base64; c=r["data"].get("content",r["data"]); c=c.get("content") if isinstance(c,dict) else c
#   exec(base64.b64decode(c.replace("\n","")).decode()); output = nightly()
import json, os, subprocess, io, base64, datetime, html, time, contextlib, requests
from email.utils import format_datetime
OWNER="guerreroabogadosasociados-web"; REPO="podcast"; GH="github_unice-mode"; REL_ID=478267449
BASE=f"https://{OWNER}.github.io/{REPO}"
W="/tmp/podnightly"
def _sh(cmd,**k): return subprocess.run(cmd,capture_output=True,text=True,**k)
def _deps():
    if _sh(["python","-m","yt_dlp","--version"]).returncode!=0:
        _sh("pip install -q yt-dlp imageio-ffmpeg",shell=True,timeout=100)
    try:
        import imageio_ffmpeg
    except ImportError:
        _sh("pip install -q imageio-ffmpeg",shell=True,timeout=60)
    import imageio_ffmpeg; return imageio_ffmpeg.get_ffmpeg_exe()
def _gh_get(path):
    r,e=run_composio_tool("GITHUB_GET_REPOSITORY_CONTENT",{"owner":OWNER,"repo":REPO,"path":path},account=GH)
    if e: raise RuntimeError(f"GitHub leer {path}: {e}")
    d=r["data"]; c=d.get("content",d); c=c.get("content") if isinstance(c,dict) else c
    return base64.b64decode(c.replace("\n","")).decode()
def _gh_put(path,text,msg):
    r,e=run_composio_tool("GITHUB_CREATE_OR_UPDATE_FILE_CONTENTS",{"owner":OWNER,"repo":REPO,"path":path,"message":msg,"content":base64.b64encode(text.encode()).decode(),"branch":"main"},account=GH)
    if e: raise RuntimeError(f"GitHub guardar {path}: {e}")
def _assets():
    out={}
    for p in range(1,11):
        r,e=run_composio_tool("GITHUB_LIST_RELEASE_ASSETS",{"owner":OWNER,"repo":REPO,"release_id":REL_ID,"per_page":100,"page":p},account=GH)
        if e: raise RuntimeError(f"GitHub listar audios: {e}")
        d=r["data"]; lst=d.get("assets") if isinstance(d,dict) else d
        if not lst: break
        for a in lst: out[a["name"]]=a["size"]
        if len(lst)<100: break
    return out
def _cdata(t): return "<![CDATA["+(t or "").replace("]]>","]]&gt;")+"]]>"
def _trim(t,n=3900): return t if len(t)<=n else t[:n].rsplit("\n",1)[0]+"\n…"
def build_feed(eps,ch_desc):
    items=sorted(eps.values(),key=lambda x:x.get("ts") or 0,reverse=True)
    now=format_datetime(datetime.datetime.now(datetime.timezone.utc))
    out=['<?xml version="1.0" encoding="UTF-8"?>','<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:content="http://purl.org/rss/1.0/modules/content/">','<channel>',
     '<title>GUERRERO ABOGADOS</title>','<link>https://www.youtube.com/@guerreroabogados</link>',f'<atom:link href="{BASE}/feed.xml" rel="self" type="application/rss+xml"/>',
     '<language>es</language>',f'<description>{_cdata(ch_desc)}</description>',f'<itunes:summary>{_cdata(ch_desc)}</itunes:summary>',
     '<itunes:author>Guerrero Abogados</itunes:author>','<itunes:owner><itunes:name>Guerrero Abogados</itunes:name><itunes:email>gerencia@guerreroabogados.com.co</itunes:email></itunes:owner>',
     f'<itunes:image href="{BASE}/cover.jpg"/>',f'<image><url>{BASE}/cover.jpg</url><title>GUERRERO ABOGADOS</title><link>https://www.youtube.com/@guerreroabogados</link></image>',
     '<itunes:category text="Education"/>','<itunes:explicit>false</itunes:explicit>','<itunes:type>episodic</itunes:type>',f'<lastBuildDate>{now}</lastBuildDate>']
    for x in items:
        pd=format_datetime(datetime.datetime.fromtimestamp(x["ts"],datetime.timezone.utc))
        out.append("<item>"+f"<title>{html.escape(x['title'],quote=True)}</title>"+f"<description>{_cdata(_trim(x.get('description') or x['title']))}</description>"+f"<link>https://www.youtube.com/watch?v={x['id']}</link>"
          +f"<guid isPermaLink=\"false\">yt-{x['id']}</guid><pubDate>{pd}</pubDate>"+f"<enclosure url=\"{x['url']}\" length=\"{x['size']}\" type=\"audio/mpeg\"/>"
          +f"<itunes:duration>{int(x.get('duration') or 0)}</itunes:duration><itunes:explicit>false</itunes:explicit><itunes:episodeType>full</itunes:episodeType></item>")
    out+=["</channel>","</rss>"]
    return "\n".join(out)
def _recent_ids(n=15):
    ids=[]
    for tab in ("videos","streams"):
        r=_sh(["python","-m","yt_dlp","--no-warnings","--flat-playlist","--playlist-end",str(n),"--print","%(id)s",f"https://www.youtube.com/@guerreroabogados/{tab}"],timeout=60)
        ids+=[l.strip() for l in r.stdout.splitlines() if l.strip()]
    return list(dict.fromkeys(ids))
def _meta(vid):
    r=_sh(["python","-m","yt_dlp","--no-warnings","--skip-download","--print-json","--extractor-args","youtube:lang=es",f"https://www.youtube.com/watch?v={vid}"],timeout=60)
    if r.returncode!=0: return None, r.stderr.strip()[-160:]
    return json.loads(r.stdout.strip().splitlines()[-1]), None
def nightly(budget_s=80, max_videos=3, max_age_days=4, dry_run=False):
    t0=time.time(); FF=_deps(); os.makedirs(W,exist_ok=True)
    eps=json.loads(_gh_get("episodes.json")); pend=json.loads(_gh_get("tools/pending.json")); ch=_gh_get("tools/channel_desc.txt")
    assets=_assets()
    try: ign=json.loads(_gh_get("tools/ignore.json"))
    except Exception: ign=[]
    ign0=len(ign)
    new=[v for v in _recent_ids() if v not in eps and v not in pend and v not in ign]
    queue=new+[v for v in pend if v not in eps]
    added=[]; skipped=[]; errors=[]; blocked=False
    for vid in queue:
        if len(added)>=max_videos or time.time()-t0>budget_s: break
        is_pend = vid in pend
        m,err=_meta(vid)
        if err:
            if "confirm" in err.lower() or "bot" in err.lower() or "inicia sesi" in err.lower(): blocked=True; errors.append((vid,"YouTube pide confirmar que no es un bot")); break
            errors.append((vid,err)); continue
        ts=m.get("release_timestamp") or m.get("timestamp") or 0
        bad = m.get("live_status") in ("is_upcoming","is_live") or (m.get("duration") or 0)<180 or m.get("availability") not in (None,"public")
        if not is_pend and ts < time.time()-max_age_days*86400:
            skipped.append((vid,"antiguo")); ign.append(vid); continue
        if bad:
            skipped.append((vid,m.get("live_status") or "corto/no público"))
            if m.get("live_status")!="is_upcoming": ign.append(vid)
            if is_pend and m.get("live_status")!="is_upcoming" and not dry_run:
                pend=[p for p in pend if p!=vid]; _gh_put("tools/pending.json",json.dumps(pend),"Quitar de pendientes un video no apto")
            continue
        if dry_run: added.append((vid,m.get("title"),"prueba")); continue
        dur=m.get("duration") or 0; min_ok=dur*8000*0.85
        aname=None
        for cand in (f"{vid}.mp3",f"{vid}-2.mp3",f"{vid}-3.mp3"):
            if assets.get(cand,0)>=min_ok: aname=cand; size=assets[cand]; break
        if not aname:
            for f in os.listdir(W): os.remove(f"{W}/{f}")
            r=_sh(["python","-m","yt_dlp","--no-warnings","--no-playlist","-f","bestaudio[ext=m4a]/bestaudio","-o",f"{W}/{vid}.%(ext)s",f"https://www.youtube.com/watch?v={vid}"],timeout=120)
            src=[f for f in os.listdir(W) if f.startswith(vid+".")]
            if r.returncode!=0 or not src:
                e2=r.stderr.strip()[-160:]
                if "bot" in e2.lower() or "inicia sesi" in e2.lower(): blocked=True; errors.append((vid,"YouTube pide confirmar que no es un bot")); break
                errors.append((vid,"descarga: "+e2)); continue
            mp3=f"{W}/{vid}.mp3"
            c=_sh([FF,"-nostdin","-y","-loglevel","error","-i",f"{W}/{src[0]}","-ac","1","-b:a","64k","-ar","44100",mp3],timeout=150)
            if c.returncode!=0: errors.append((vid,"conversión")); continue
            size=os.path.getsize(mp3)
            aname=next(n for n in (f"{vid}.mp3",f"{vid}-2.mp3",f"{vid}-3.mp3",f"{vid}-4.mp3") if n not in assets)
            with contextlib.redirect_stdout(io.StringIO()):
                up,e=upload_local_file(mp3)
            if e: errors.append((vid,"subida temporal")); continue
            key=up.get("s3key") or up.get("data",{}).get("s3key")
            rr,e=run_composio_tool("GITHUB_UPLOAD_RELEASE_ASSET",{"owner":OWNER,"repo":REPO,"release_id":REL_ID,"content_type":"audio/mpeg","asset":{"name":aname,"mimetype":"audio/mpeg","s3key":key}},account=GH)
            if e: errors.append((vid,"GitHub: "+str(e)[:100])); continue
            h=requests.head(f"https://github.com/{OWNER}/{REPO}/releases/download/audios/{aname}",allow_redirects=True,timeout=30)
            if int(h.headers.get("content-length") or 0)!=size: errors.append((vid,"audio subido incompleto")); assets[aname]=0; continue
            assets[aname]=size
        eps[vid]={"id":vid,"title":m.get("title"),"description":m.get("description"),"ts":ts,"upload_date":m.get("upload_date"),"duration":dur,"size":size,"url":f"https://github.com/{OWNER}/{REPO}/releases/download/audios/{aname}"}
        pend=[p for p in pend if p!=vid]
        _gh_put("episodes.json",json.dumps(eps,ensure_ascii=False,indent=0),f"Agregar episodio {vid}")
        _gh_put("feed.xml",build_feed(eps,ch),f"Feed: agregar {vid}")
        if is_pend: _gh_put("tools/pending.json",json.dumps(pend),f"Pendientes: quitar {vid}")
        added.append((vid,m.get("title")))
        for f in os.listdir(W): os.remove(f"{W}/{f}")
    if len(ign)>ign0 and not dry_run: _gh_put("tools/ignore.json",json.dumps(sorted(set(ign))),"Videos que no van al podcast")
    left=[v for v in queue if v not in eps and v not in [s[0] for s in skipped]]
    return {"agregados":added,"omitidos":skipped,"errores":errors,"bloqueo_youtube":blocked,"total_episodios":len(eps),"pendientes_del_año":len([v for v in pend if v not in eps]),"quedan_en_cola":len(left),"segundos":round(time.time()-t0),"dry_run":dry_run}
