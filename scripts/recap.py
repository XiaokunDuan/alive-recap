"""Alive: explicit local inputs -> numeric timeline -> self-contained, offline film."""
import argparse
import base64
import calendar
import csv
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from contextlib import closing

ROOT = Path(__file__).resolve().parent.parent
HOME = Path.home()
SOURCES = {}
for chapter, entries in {
    "做过的事": "git:Git提交 codex:Codex antigravity:Antigravity claude-code:Claude_Code grok-cli:Grok_CLI hermes:Hermes kiro:Kiro pi:Pi dsh:DSH studio:AI_Studio claude:Claude gemini:Gemini grok:Grok repos:GitHub仓库 stars:GitHub收藏 papers:Zotero条目 notes:笔记 safari:Safari chrome:Chrome ego:Ego浏览记录 mac:应用活动 ai:AI会话",
    "屏幕那头的人": "wx:微信消息 private:微信私聊 group:微信群聊 dm:微信互聊人数 fav:微信收藏 likes:朋友圈点赞 posts:朋友圈动态 sms:Apple信息 call:电话 calendar:日历 reminders:提醒事项 email:邮件 meeting:会议时长 recording:会议录制 lark:飞书文件 voice:录音 drive:云端文件 cloud:网盘文件",
    "走过的日子": "photos:照片与视频 steps:步数 sleep:睡眠时长 stress:日间压力 health:健康采样 didi:滴滴行程 amap:高德打车 travel_order:旅行订单 flight:航班 restaurant_booking:餐厅预订 meal_coupon:餐券 taobao:淘宝订单 jd:京东订单 meituan_order:美团订单 wechat:微信支付笔数 alipay:支付宝笔数 red:转账与红包 notice:支付通知",
    "按下播放键": "music:听歌 spotify:Spotify播放 playlist:网易云歌单 playlist_track:歌单收藏 watch_history:视频观看 upload:视频投稿 x:X发帖 instagram:Instagram动态 threads:Threads发帖 threadsLike:Threads点赞 facebook:Facebook发帖",
}.items():
    for pair in entries.split():
        key, label = pair.split(':')
        SOURCES[key] = (chapter, label.replace('_',' '))

UNITS = dict(steps='步', sleep='分钟', stress='分钟', meeting='分钟', dm='人次',
             git='次', music='次', spotify='次', photos='份', wechat='笔', alipay='笔')
DB = {
    'codex': ('.codex/state_5.sqlite', 'SELECT created_at FROM threads'),
    'antigravity': ('.gemini/antigravity/conversation_summaries.db',
                    'SELECT last_modified_time FROM conversation_summaries'),
    'safari': ('Library/Safari/History.db', 'SELECT visit_time+978307200 FROM history_visits'),
    'chrome': ('Library/Application Support/Google/Chrome/Default/History',
               'SELECT visit_time/1000000-11644473600 FROM visits'),
    'sms': ('Library/Messages/chat.db',
            'SELECT (CASE WHEN date>100000000000 THEN date/1000000000 ELSE date END)+978307200 FROM message WHERE date>0'),
    'photos': ('Pictures/Photos Library.photoslibrary/database/Photos.sqlite',
               'SELECT ZDATECREATED+978307200 FROM ZASSET WHERE ZTRASHEDSTATE=0 AND ZHIDDEN=0'),
    'papers': ('Zotero/zotero.sqlite', "SELECT dateAdded||'Z' FROM items WHERE itemID NOT IN (SELECT itemID FROM deletedItems) AND itemID NOT IN (SELECT itemID FROM itemAttachments) AND itemID NOT IN (SELECT itemID FROM itemNotes)"),
    'notes': ('Zotero/zotero.sqlite', "SELECT dateAdded||'Z' FROM items JOIN itemNotes USING(itemID) WHERE itemID NOT IN (SELECT itemID FROM deletedItems)"),
}
if sys.platform!='darwin':
    DB['chrome']=(('AppData/Local/Google/Chrome/User Data/Default/History' if os.name=='nt'
                  else '.config/google-chrome/Default/History'),DB['chrome'][1])
CATALOG = dict(zip(
    'AIStudio/会话 Claude/网页记录 Gemini/网页记录 GitHub/仓库 GitHub/收藏仓库 Zotero/条目 Zotero/笔记 微信扩展/收藏 微信扩展/我点过赞的朋友圈 朋友圈/动态 Apple/日历 Apple/提醒事项 Gmail/邮件 腾讯会议/录制 飞书/文件 录音豆/本地事件 健康/采样 微信扩展/转账与红包'.split(),
    'studio claude gemini repos stars papers notes fav likes posts calendar reminders email recording lark voice health red'.split()))
LC = dict(zip('chat-wechat/messages wechat-moments/posts wechat-extra/favorites wechat-extra/moments_liked_by_me aicoding-chat/sessions aistudio-chat/sessions claude-web/web_records gemini-web/web_records github/repos github/starred_repos zotero/items zotero/notes browser/history_visits apple/calendar apple/reminders email-gmail/emails tencent-meeting/recordings lark/files muse-memory/local_events health/health_samples photo/media'.split(),
              'wx posts fav likes ai studio claude gemini repos stars papers notes visits calendar reminders email recording lark voice health photos'.split()))
SOURCES['visits']=('做过的事','浏览器访问')
DATE_FIELDS='date day timestamp time created_at createTime create_time CreateTime CreateTimeStr ts endTime played_at start_time occurred 时间 日期 消息时间 发送时间 交易时间 交易创建时间 交易日期 时间戳 播放时间'.split()

def when(value):
    text=str(value).strip()
    try:
        if re.fullmatch(r'\d{8}',text):
            return dt.datetime.strptime(text,'%Y%m%d').date()
        if re.fullmatch(r'\d{9,16}(?:\.\d+)?',text):
            stamp=float(text)
            while stamp>1e11: stamp/=1000
            return dt.datetime.fromtimestamp(stamp).date()
        text=text.replace('/','-').replace('年','-').replace('月','-').replace('日','')
        text=re.sub(r'\s*([+-]\d\d)(\d\d)$',r'\1:\2',text)
        m=re.match(r'^(\d{4})-(\d{1,2})-(\d{1,2})(.*)$',text)
        if not m: return None
        value=dt.datetime.fromisoformat('%04d-%02d-%02d'%tuple(map(int,m.groups()[:3]))+m[4].replace('Z','+00:00'))
        return (value.astimezone() if value.tzinfo else value).date()
    except (ValueError,OverflowError,OSError):
        return None

def checked(path):
    p=Path(path).expanduser()
    if not p.is_file() or p.is_symlink(): raise ValueError('file')
    return p

def database(path):
    db=sqlite3.connect(checked(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=3)
    db.execute('PRAGMA query_only=ON')
    db.execute('PRAGMA trusted_schema=OFF')
    return closing(db)

def wechat_cli():
    return shutil.which('wechat-cli') or next((str(p) for p in
        (HOME/'.local/bin/wechat-cli',HOME/'.hermes/bin/wechat-cli') if p.is_file() and os.access(p,os.X_OK)),None)

def probe():
    result={k:(HOME/p).is_file() for k,(p,_) in DB.items()}
    result['claude-code']=(HOME/'.claude/projects').is_dir()
    result['wechat-cli']=bool(wechat_cli())
    result['git']=bool(shutil.which('git'))
    print(json.dumps(result,ensure_ascii=False,indent=2))

class Timeline:
    def __init__(self,year):
        self.year=year
        self.origin='local'
        self.days=defaultdict(Counter)
        self.months=defaultdict(Counter)
        self.hours=defaultdict(Counter)
        self.tracks=defaultdict(set)
        self.seen=set()
        self.warnings=Counter()
        self.selected=set()

    def add(self,key,stamp,n=1,identifier=None,track=None):
        if key not in SOURCES: return
        d=when(stamp)
        if d is None:
            self.warnings['无有效日期的记录已跳过']+=1
            return
        if d.year!=self.year: return
        try:
            if isinstance(n,bool) or not 0<=float(n)<=1e10: raise ValueError()
            n=float(n)
        except (ValueError,TypeError,OverflowError):
            self.warnings['无效数值已跳过']+=1
            return
        if identifier:
            marker=(key,hashlib.sha256(str(identifier).encode()).digest())
            if marker in self.seen:return
            self.seen.add(marker)
        self.days[key][d.isoformat()]+=n
        if key in ('music','spotify') and track:
            digest=hashlib.sha256(str(track).strip().casefold().encode()).digest()
            self.tracks[key,digest].add(d)

    def local(self,key):
        if key=='claude-code':
            root=HOME/'.claude/projects'
            if not root.is_dir():raise ValueError()
            for path in root.glob('*/*.jsonl'):
                if path.is_symlink() or path.parent.is_symlink():continue
                with path.open(encoding='utf8') as f:
                    for line in f:
                        try: row=json.loads(line)
                        except ValueError:continue
                        if isinstance(row,dict) and row.get('timestamp'):
                            self.add(key,row['timestamp'],identifier=path.stem)
                            break
            return
        file,query=DB[key]
        with database(HOME/file) as db:
            for (stamp,) in db.execute(query):
                self.add(key,stamp)

    def git(self,path):
        cmd=['git','--no-pager','-C',str(Path(path).expanduser().resolve()),'-c','log.showSignature=false',
             'log','--no-show-signature','--format=%H %aI','HEAD','--']
        for line in subprocess.check_output(cmd,stderr=subprocess.DEVNULL,timeout=90,text=True).splitlines():
            ref,stamp=line.split()
            self.add('git',stamp,identifier=ref)

    def wechat(self,chat):
        cli=wechat_cli()
        if not cli or not chat.strip():raise ValueError()
        # stats never asks for message bodies. Discard the CLI's sender list.
        identity=None
        series=Counter()
        hours=Counter()
        for month in range(1,13):
            m=f'{self.year}-{month:02}'
            if m>dt.date.today().isoformat()[:7]:break
            last=calendar.monthrange(self.year,month)[1]
            cmd=[cli,'stats','--format','json','--start-time',m+'-01',
                 '--end-time',f'{m}-{last:02} 23:59:59','--',chat]
            data=json.loads(subprocess.check_output(cmd,stderr=subprocess.DEVNULL,timeout=90))
            if chat not in (data.get('username'),data.get('chat')) or data.get('failures'):
                raise ValueError()
            new_id=data.get('username') or data.get('chat')
            if identity and identity!=new_id:raise ValueError()
            identity=new_id
            total=data['total']
            if type(total)!=int or total<0 or type(data.get('is_group'))!=bool:raise ValueError()
            key='group' if data['is_group'] else 'private'
            if total:
                series[m]=total
                h=data.get('hourly') or {}
                for slot in range(24):
                    v=h.get(str(slot),0)
                    if type(v)==int and 0<v<=total:hours[slot]+=v
        if identity in self.selected:return
        self.selected.add(identity)
        if series:
            self.months[key].update(series)
            self.hours[key].update(hours)

    def catalog(self,path):
        with database(path) as db:
            for pair,key in LC.items():
                for (stamp,) in db.execute('SELECT stamp FROM records WHERE source=? AND kind=?',pair.split('/')):
                    self.add(key,stamp)

    def alive(self,folder):
        folder=Path(folder).expanduser()
        found=False
        for file,var in [('extra.local.js','extra'),('chats.local.js','chats'),('catalog.local.js','catalog'),
                         ('annual-data.js','totals'),('signals.local.js','SIGNALS')]:
            f=folder/file
            if not f.exists():continue
            found=True
            raw=checked(f).read_text(encoding='utf8')
            match=re.fullmatch(r'\s*export\s+const\s+'+var+r'\s*=\s*(.*?);?\s*',raw,re.S)
            if not match:raise ValueError()
            obj=json.loads(match[1])
            if var=='catalog':
                for item in obj:
                    title=item['title']
                    key=CATALOG.get(title.replace(' ','/'))
                    if title.startswith('Google Drive') and title.endswith(' 文件'):key='drive'
                    if title.startswith('百度网盘') and title.endswith(' 文件'):key='cloud'
                    if key:
                        for date,n in item['days'].items():self.add(key,date,n)
            elif var in ('totals','SIGNALS'):
                rows=obj if var=='totals' else obj['days']
                for date,row in rows.items():
                    for key in (('photos','meeting') if var=='totals' else ('sleep','steps','stress')):
                        if row.get(key)!=None:self.add(key,date,row[key]/60 if key=='meeting' else row[key])
            else:
                for key,values in obj.items():
                    if key not in SOURCES:continue
                    for date,n in values.items():self.add(key,date,n)
        if not found:raise ValueError()

    def exported(self,key,path):
        path=checked(path)
        if key=='health' and path.suffix.lower()=='.xml':
            import xml.etree.ElementTree as ET
            # Count samples, not medical readings. Discard each element immediately.
            try:
                stream=ET.iterparse(path,events=('start','end'))
                _,root=next(stream)
                for event,node in stream:
                    if event=='end':
                        if node.tag=='Record':self.add(key,node.get('startDate','').replace(' +','+').replace(' -','-'))
                        node.clear()
                        root.clear()
            except ImportError:
                # Some Python distributions lack a working Expat extension.
                # Read only the startDate of standard Apple Health Record tags.
                from html.parser import HTMLParser
                add=self.add
                class Samples(HTMLParser):
                    def handle_starttag(self,tag,attrs):
                        if tag=='record':
                            stamp=dict(attrs).get('startdate') or ''
                            add(key,stamp.replace(' +','+').replace(' -','-'))
                parser=Samples()
                with path.open(encoding='utf-8-sig') as f:
                    for chunk in iter(lambda:f.read(65536),''):parser.feed(chunk)
                parser.close()
            except ET.ParseError:raise ValueError() from None
            return
        raw=path.read_bytes()
        digest=hashlib.sha256(raw).digest()
        if (key,digest) in self.seen:return
        self.seen.add((key,digest))
        try: text=raw.decode('utf-8-sig')
        except UnicodeDecodeError:text=raw.decode('gb18030')
        ext=path.suffix.lower()
        if ext=='.ics':
            if key!='calendar': raise ValueError()
            for ev in re.split(r'(?im)^BEGIN:VEVENT\s*$',text)[1:]:
                m=re.search(r'(?im)^DTSTART[^:]*:(\d{8})(T\d{6}Z?)?',ev)
                if m and 'STATUS:CANCELLED' not in ev.upper():
                    stamp=m[1]
                    if m[2] and m[2].endswith('Z'):
                        stamp=dt.datetime.strptime(stamp+m[2],'%Y%m%dT%H%M%SZ').isoformat()+'Z'
                    uid=re.search(r'(?im)^UID:(.+)',ev)
                    self.add(key,stamp,identifier=(uid[1],stamp) if uid else None)
            return
        if ext in ('.csv','.tsv'):
            lines=text.splitlines(keepends=True)
            sep='\t' if ext=='.tsv' else ','
            start=next(i for i,line in enumerate(lines[:100])
                       if any(cell.strip() in DATE_FIELDS for cell in next(csv.reader([line],delimiter=sep),[])))
            rows=csv.DictReader(lines[start:],delimiter=sep)
        elif ext in ('.jsonl','.ndjson'):
            rows=(json.loads(line) for line in text.splitlines() if line.strip())
        elif ext=='.json':
            rows=json.loads(text)
            if isinstance(rows,dict):
                if key=='wx' and type(rows.get('is_group'))==bool:
                    key='group' if rows['is_group'] else 'private'
                rows=next(rows[k] for k in ('messages','records','data','items','list','events') if isinstance(rows.get(k),list))
            if not isinstance(rows,list):raise ValueError()
        else:raise ValueError()
        for row in rows:
            if isinstance(row,str) and key in ('wx','group','private'):
                m=re.match(r'^\[(\d{4}-\d\d-\d\d) ',row)
                self.add(key,m[1] if m else None)
                continue
            if not isinstance(row,dict):
                self.warnings['不支持的行']+=1
                continue
            row={str(k).strip():v for k,v in row.items()}
            stamp=next((row[k] for k in DATE_FIELDS if row.get(k)!=None),None)
            if key=='spotify' and row.get('endTime') and len(str(stamp))==16:stamp+='Z'
            n=row.get('count',row.get('数量',1))
            if key in ('steps','sleep','stress','meeting'):
                field='steps' if key=='steps' else 'minutes'
                n=row.get(field,row.get('value',row.get('步数' if key=='steps' else '分钟')))
            uid=next((row[k] for k in ('message_id','MsgSvrID','serverId','msgSvrId','event_id','交易单号','交易订单号') if row.get(k) not in (None,'',0,'0')),None)
            song=row.get('spotify_track_uri') or row.get('track_id')
            if not song and key in ('music','spotify'):
                title=row.get('trackName') or row.get('master_metadata_track_name') or row.get('歌名')
                if title:song=(title,row.get('artistName') or row.get('master_metadata_album_artist_name') or row.get('歌手'))
            self.add(key,stamp,n,uid,song)

    def picture(self,date,path):
        from PIL import Image, ImageOps
        stamp=dt.date.fromisoformat(date)
        if stamp.year!=self.year:raise ValueError()
        with Image.open(checked(path),formats=['JPEG','PNG','WEBP']) as photo:
            if photo.width*photo.height>50000000:raise ValueError()
            photo.thumbnail((1920,1920))
            pixels=ImageOps.exif_transpose(photo).convert('RGB')
            pixels.info.clear()
            buf=io.BytesIO()
            pixels.save(buf,format='JPEG',quality=86)
        return dict(chapter='走过的日子',source='选入的照片',title=f'{stamp.month} 月 {stamp.day} 日',
                    big=str(stamp.year),line='',proof='日期由你指定。照片单独展示，不计入相册统计。',
                    months=[None]*12,days={stamp.isoformat():1},unit='张',
                    image='data:image/jpeg;base64,'+base64.b64encode(buf.getvalue()).decode())

    def scenes(self):
        scenes=[]
        for k,(chapter,label) in SOURCES.items():
            days=dict(sorted(self.days.get(k,{}).items()))
            months=Counter(self.months.get(k,{}))
            for day,n in days.items():months[day[:7]]+=n
            if not months:continue
            unit=UNITS.get(k,'条')
            peak=max(months,key=months.get)
            n=months[peak]
            monthly=[round(months[m],2) if m in months else None for m in
                     (f'{self.year}-{i:02d}' for i in range(1,13))]
            info=['仅统计所选来源中有日期的记录。未记录的月份留空。']
            if k in self.months:info=['所选微信会话的每月收发记录总数，含系统事件。无逐日数据。']
            if k=='git':info.append('当前分支的提交，按作者日期计算，包含所有贡献者。')
            if k=='antigravity':info.append('每个会话计在最后修改日。')
            if k=='calendar':info.append('按导出的事件条目计数，不展开重复规则。')
            if k=='dm':info.append('每日互聊人数之和，同一个人可以跨日重复。')
            if k=='group' and self.origin=='alive':info.append('已有快照中的群聊发言笔数。')
            if k=='photos':info.append('按媒体记录日期统计，未复制原图。')
            if k in ('spotify','music'):info.append('播放记录包括可能被跳过的曲目。')
            if len(months)>1:
                line=f'{int(peak[-2:])} 月记录最多，共 {n:g} {unit}。'
            else:line=f'目前只有 {int(peak[-2:])} 月的记录。'
            big=f'{sum(months.values()):,.0f} {unit}'
            title=label
            if days:
                best=run=0
                prev=None
                for stamp in days:
                    d=dt.date.fromisoformat(stamp)
                    run=run+1 if prev and (d-prev).days==1 else 1
                    if run>best:best=run;end=d
                    prev=d
                if best>=3:
                    begin=end-dt.timedelta(days=best-1)
                    info.append(f'最长连续 {best} 天有记录，{begin} 至 {end}。')
                    if k not in ('steps','sleep','stress','meeting'):
                        line=f'从 {begin.month} 月 {begin.day} 日起，连续 {best} 天都有记录。'
                if k in ('steps','sleep','stress','meeting'):
                    avg=sum(days.values())/len(days)
                    big=f'{avg:,.0f} {unit}'
                    title=label+'，记录日均值'
                    line=f'{len(days)} 天有记录，按记录日取平均。'
                    info.append('月柱和明细均为合计。主数字为有记录日的平均值。')
                if k=='sleep':
                    line=f'{len(days)} 天有记录，其中 {sum(v<360 for v in days.values())} 天不足 6 小时。'
                if k=='steps':
                    line=f'{len(days)} 天有记录，其中 {sum(v>=10000 for v in days.values())} 天走过一万步。'
                if k=='dm':
                    high=max(days,key=days.get)
                    big=f'{days[high]:g} 人'
                    line=f'{high}，这一天互聊的人最多。'
                info.append(f'有记录的日期从 {min(days)} 到 {max(days)}，共 {len(days)} 天。')
            if self.hours.get(k):
                hour,count=self.hours[k].most_common(1)[0]
                line=f'最热闹的时段从 {hour} 点开始，这一小时累计 {count:,} 条。'
                info.append('按本机时区统计各小时的消息数。')
            gap,a,b=max([((max(ds)-min(ds)).days,min(ds),max(ds))
                         for (key,_),ds in self.tracks.items() if key==k and len(ds)>1] or [(0,None,None)])
            if gap:
                title='又听到同一首歌'
                big=f'{gap} 天'
                line=f'{a.month} 月 {a.day} 日和 {b.month} 月 {b.day} 日，播放记录里出现了同一首歌。'
                info.append(f'同曲首次与末次播放间隔最长的一组，{a} 到 {b}。未保留歌名。')
            scenes.append(dict(chapter=chapter,source=label,title=title,line=line,big=big,
                               proof='\n'.join(info),months=monthly,unit=unit,days=days,
                               hours=[self.hours[k][i] for i in range(24)] if self.hours.get(k) else None))
        # One bridge based on shared dates, never an inferred causal relationship.
        for a,b in [('git','codex'),('calendar','photos'),('music','photos'),('spotify','photos'),('git','claude-code')]:
            both=self.days.get(a,{}).keys() & self.days.get(b,{}).keys()
            if len(both)<2:continue
            keys=sorted(both)
            chapter,label=SOURCES[a]
            idx=next(i for i,s in enumerate(scenes) if s['source']==label)
            scenes.insert(idx+1,dict(chapter=chapter,source=label+' 和 '+SOURCES[b][1],
                title='同一天留下的记录',big=f'{len(both)} 天',line='两个来源的记录日期有交集。',
                proof='只统计日期交集，不能据此认定是同一件事。',days={d:1 for d in keys},
                months=[sum(int(d[5:7])==i for d in keys) or None for i in range(1,13)],unit='天'))
            break
        return scenes

def run(argv=None):
    parser=argparse.ArgumentParser(description='Alive offline year in review')
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('probe')
    sub.add_parser('sources')
    b=sub.add_parser('build')
    b.add_argument('--year',required=True,type=int)
    b.add_argument('--out',required=True,type=Path)
    b.add_argument('--use',choices=[*DB,'claude-code'],action='append',default=[])
    b.add_argument('--git',action='append',default=[])
    b.add_argument('--chat',action='append',default=[])
    b.add_argument('--file',nargs=2,action='append',metavar=('SOURCE','PATH'),default=[])
    b.add_argument('--chat-list',type=Path,help='本地文本，一行一个完整会话名')
    b.add_argument('--picture',nargs=2,action='append',metavar=('YYYY-MM-DD','PATH'),default=[])
    b.add_argument('--alive',type=Path)
    b.add_argument('--catalog',type=Path)
    args=parser.parse_args(argv)
    if args.command=='probe':return probe()
    if args.command=='sources':
        for key,(_,name) in SOURCES.items():print(key,name)
        return
    if not 1900<=args.year<=9999:parser.error('请提供四位年份')
    if args.out.exists() or args.out.is_symlink():parser.error('输出目录已存在，请选一个新目录')
    if args.chat_list:
        try:args.chat.extend(x.strip() for x in checked(args.chat_list).read_text(encoding='utf-8-sig').splitlines() if x.strip())
        except (ValueError,OSError):raise SystemExit('会话清单读取失败') from None
    modes=sum(map(bool,[args.alive,args.catalog,args.use or args.chat or args.file or args.git]))
    if modes>1 or (not modes and not args.picture):
        parser.error('选择一种模式：已有 Alive 快照、Life Context 索引，或指定本机来源和文件。')
    keys={k for k,_ in args.file}
    if keys-SOURCES.keys():parser.error('未知来源，请运行 sources')
    if keys.intersection(args.use) or (args.git and 'git' in keys) or (args.chat and keys & {'wx','private','group'}):
        parser.error('同一来源只选直读或导入其中一种')
    t=Timeline(args.year)
    t.origin='alive' if args.alive else 'catalog' if args.catalog else 'local'
    jobs=[(k,t.local,[k]) for k in dict.fromkeys(args.use)]
    jobs+=[('git',t.git,[p]) for p in args.git]
    jobs+=[('微信统计',t.wechat,[c]) for c in dict.fromkeys(args.chat)]
    if sum(k=='health' and p.lower().endswith('.xml') for k,p in args.file) and sum(k=='health' for k,p in args.file)>1:
        parser.error('Apple 健康 XML 只选一份完整导出')
    jobs+=[(k,t.exported,[k,p]) for k,p in args.file]
    if args.alive:jobs.append(('Alive 快照',t.alive,[args.alive]))
    if args.catalog:jobs.append(('Life Context',t.catalog,[args.catalog]))
    for name,fn,params in jobs:
        try:
            fn(*params)
        except (OSError,sqlite3.Error,ValueError,KeyError,TypeError,StopIteration,ImportError,
                AttributeError,csv.Error,subprocess.SubprocessError,OverflowError):
            # Never print raw stderr, private parameters or the contents of a failed import.
            raise SystemExit(name+' 读取失败。请核对权限、工具配置和格式，或去掉该来源后重试。未生成成片。') from None
    scenes=t.scenes()
    for date,path in sorted(args.picture):
        try:picture=t.picture(date,path)
        except ImportError:raise SystemExit('嵌入照片需要 Pillow，也可去掉 --picture 只看统计。') from None
        except Exception:raise SystemExit('请核对照片的日期、年份和文件。支持 JPEG、PNG、WebP。') from None
        i=next((i for i,s in enumerate(scenes) if s['chapter']=='按下播放键'),len(scenes))
        scenes.insert(i,picture)
    if not scenes:raise SystemExit('所选年份没有可用记录。未生成示例数据或空影片。')
    data=json.dumps({'year':args.year,'scenes':scenes},ensure_ascii=False,allow_nan=False,separators=(',',':')).replace('<','\\u003c')
    template=(ROOT/'assets/film.html').read_text(encoding='utf8')
    video=(ROOT/'assets/video.js').read_text(encoding='utf8')
    if template.count('/*ALIVE_DATA*/')!=1 or template.count('/*ALIVE_VIDEO*/')!=1:raise SystemExit('播放器模板缺失')
    args.out.mkdir(mode=0o700,parents=True,exist_ok=False)
    with (args.out/'index.html').open('x',encoding='utf8') as output:
        output.write(template.replace('/*ALIVE_VIDEO*/',video).replace('/*ALIVE_DATA*/',data))
    print(json.dumps({'year':args.year,'sources':len(t.days.keys()|t.months.keys())+bool(args.picture),'scenes':len(scenes),
                      'warnings':dict(t.warnings)},ensure_ascii=False))

if __name__=='__main__':
    try:run()
    except OSError:sys.exit('请检查输出目录和播放器模板权限')
