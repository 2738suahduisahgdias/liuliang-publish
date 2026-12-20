# SPDX-License-Identifier: MIT
"""Evidence for a specific production. No outbound data until this run is authorized."""
from pathlib import Path
from contextlib import contextmanager
import array, hashlib, json, math, os, shutil, subprocess, tempfile, time, uuid
from concurrent.futures import ThreadPoolExecutor

ROLES=('voice','music','sfx','ambience','original')
SAFE='mov,matroska,webm,wav,mp3,aiff,flac,ogg,aac'

import importlib.util as _ilu28
_spec28=_ilu28.spec_from_file_location('_ll_rules28',Path(__file__).resolve().with_name('ll_rules28.py'))
rules28=_ilu28.module_from_spec(_spec28)
_spec28.loader.exec_module(rules28)
VERSION='ll.review.3-28'
def need(ok,why):
    if not ok:raise ValueError(why)
def number(x):
    return type(x) in (int,float) and math.isfinite(x)
def fingerprint(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False,ensure_ascii=False).encode()).hexdigest()
def ff(*args):
    cmd=['ffmpeg','-nostdin','-v','error','-n','-threads','2','-filter_threads','2']
    try:return subprocess.run(cmd+list(map(str,args)),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=600).stdout
    except (OSError,subprocess.SubprocessError) as e:raise ValueError('无法读取原件或制作独立轨和返修文件，请核对格式、时码与磁盘空间') from e
def inp(path,start=0):
    return ['-protocol_whitelist','file','-format_whitelist',SAFE,'-ss',str(start),'-i',str(path)]
def location(p,root):
    need(isinstance(p,(str,Path)) and str(p).strip(),'缺原件路径')
    p=root/Path(p)
    need(p.is_file() and not p.is_symlink(),'缺原始文件或引用了软链接')
    return str(p.resolve())
def info(path):
    try:
        j=json.loads(subprocess.check_output(['ffprobe','-v','error','-protocol_whitelist','file','-format_whitelist',SAFE,'-show_entries','stream=codec_type,duration:format=duration','-of','json',str(path)],stderr=subprocess.DEVNULL,timeout=45))
        a=[x for x in j['streams'] if x.get('codec_type')=='audio']
        return len(a),float((a[0].get('duration') if a else None) or j['format']['duration'])
    except Exception as e:raise ValueError('缺有效音轨或无法确定实际时长') from e

def prepare(av,path,project,cuts,silent):
    root=Path.cwd()
    if isinstance(project,(str,Path)):
        root=Path(project).resolve().parent
        project=av._load(Path(project))
    need(isinstance(project,dict),'正式验收须提供 --project 工程清单，含目标、原片、分轨及剪口')
    n,sound=av.probe(path)
    need(sound or silent is True,'无音轨，需明确指定无声')
    need(info(path)[0]<=1,'请先指定各音轨并导出唯一播放混音')
    data={'duration':n,'sound':sound}
    if 'safeTailEnd' in project:
        end=project['safeTailEnd']
        need(number(end) and end>0,'请给出可安全结束的时间点')
        data['safeTailEnd']=end
    for key in ('genre','goal','script'):
        value=project.get(key)
        need(isinstance(value,str) and 0<len(value.strip())<=24000 and value.strip() not in ('待填','未提供'),'请填写片型、制作目标、脚本或实际动作清单')
        data[key]=value.strip()
    timing=list(project.get('cuts') or cuts or [])
    need(not cuts or sorted(set(round(x,6) for x in cuts))==sorted(set(round(x,6) for x in timing)),'声明剪口与工程不符')
    for key,values in [('cuts',timing),('events',project.get('events') or timing)]:
        need(isinstance(values,list) and all(number(t) and 0<=t<=n for t in values),'剪口或动作时码越界')
        data[key]=sorted(set(round(t,6) for t in values if 0<t<n))
    regions=project.get('regions',[[0,0,1,1]])
    need(isinstance(regions,list) and regions,'至少声明整幅画面或各个独立区域')
    for box in regions:
        need(len(box)==4 and all(number(x) and 0<=x<=1 for x in box),'区域应是归一化的 x、y、宽、高')
        x,y,w,h=box
        need(w*h>0 and x+w<=1.000001 and y+h<=1.000001,'区域超出画面')
    need(len(set(tuple(i) for i in regions))==len(regions),'区域重复')
    data.update(regions=regions,sources=[],tracks={},generated=project.get('generated') is True)
    for row in project.get('sources',[]):
        p=location(row['path'],root)
        need(p!=str(Path(path).resolve()),'请使用制作前的原件')
        full,a=av.probe(p)
        start=row.get('start',0);length=row.get('seconds',full-start);at=row.get('at',0)
        need(all(number(x) for x in (start,length,at)) and 0<=start<full and 0<length<=full-start+.055 and 0<=at<n,'原片选段超出实际范围')
        entry=dict(path=p,start=start,seconds=min(length,full-start),at=at,intent=str(row.get('intent') or data['goal'])[:800],sha256=av.reader.digest(Path(p)))
        if row.get('sha256') is not None:need(row['sha256']==entry['sha256'],'选镜原件指纹与登记不符')
        if row.get('id'):entry['id']=str(row['id'])[:180]
        if row.get('evidence'):entry['evidence']=str((root/row['evidence']).resolve())
        data['sources'].append(entry)
    need(data['sources'] or data['generated'],'缺少入选原片。纯程序画面需提供生成脚本说明')
    tracks=project.get('tracks')
    if 'requiredTracks' in project:need(isinstance(tracks,dict) and set(project['requiredTracks'])==set(tracks),'工程所用声部与独听清单不符')
    need(isinstance(tracks,dict) and set(tracks)<=set(ROLES) and bool(tracks)==sound,'请提供实际使用的干声、音乐、环境声和音效，不能以成片混音代替')
    if 'original' in tracks:
        need(project.get('singleTake') is True and len(tracks)==len(data['sources'])==1,'现场原声仅用于单一原片直剪')
    for role,t in tracks.items():
        t=t if isinstance(t,dict) else {'path':t}
        p=location(t['path'],root)
        start=t.get('start',0)
        count,length=info(p)
        need(count==1 and number(start) and 0<=start<length,'每个文件只能提供一条独立音轨')
        length=t.get('seconds',length-start)
        need(number(length) and abs(length-n)<=.10 and start+n<=info(p)[1]+.10,'分轨必须与成片对齐并保留完整时长')
        if role=='original':
            origin=data['sources'][0]
            need(p==origin['path'] and start==origin['start'] and abs(n-origin['seconds'])<=.10,'原声与所选原片不匹配')
        sha=av.reader.digest(Path(p))
        if t.get('sha256') is not None:need(t['sha256']==sha,'分轨已换版')
        need(sha!=av.reader.digest(Path(path)) and sha not in [i['sha256'] for i in data['tracks'].values()],'不能把成片或同一轨道当成独立分轨')
        data['tracks'][role]=dict(path=p,start=start,seconds=n,sha256=sha)
    rules28.project(project,data,path)
    return data

@contextmanager
def focus(reader,mode,context):
    state=reader._REQUEST
    prev=(getattr(state,'mode',''),getattr(state,'context',''))
    state.mode,state.context=mode,context
    try:yield
    finally:state.mode,state.context=prev

def proxy(source,dest,n,role=None,box=None):
    cmd=inp(source['path'],source.get('start',0))
    if role:
        # The media tool accepts video files. Use a neutral transport layer;
        # never send pictures from a recording when independently listening.
        cmd+=['-f','lavfi','-i','color=gray:s=96x64:r=30','-t',n,'-map','1:v','-map','0:a:0',
              '-c:a','aac','-b:a','192k','-af','apad']
    else:
        x,y,w,h=box
        cmd+=['-t',n,'-map','0:v:0','-an','-vf',f'crop=iw*{w}:ih*{h}:iw*{x}:ih*{y},scale=960:960:force_original_aspect_ratio=decrease:force_divisible_by=2']
    ff(*cmd,'-map_metadata','-1','-map_chapters','-1','-c:v','libx264','-pix_fmt','yuv420p','-preset','veryfast','-threads','2',dest)

def inspect(av,path,folder,mode,context='',cuts=None,start=0,seconds=None,check=None,stage='source'):
    reader=av.reader
    with focus(reader,mode,context):
        r=reader.inspect_video(path,folder,stage=stage,enabled=True,check=check,cuts=cuts or [],start=start,seconds=seconds)
    return av._detail(folder,r)

def read_unit(av,work,job,check):
    mode,x=job
    if check:check()
    if mode=='source':
        evid=x.get('evidence')
        if evid and (av.verified(x['path'],evid,'source',start=x['start'],seconds=x['seconds'])
                      or (x['start']==0 and abs(av.probe(x['path'])[0]-x['seconds'])<=.001
                          and av.verified(x['path'],evid,'source'))):
            r=av.reader.latest(evid)
            return av._detail(evid,r)
        return inspect(av,x['path'],work,mode,start=x['start'],seconds=x['seconds'],check=check)
    with tempfile.TemporaryDirectory(prefix='ll-isolated-') as tmp:
        media=Path(tmp)/'unit.mp4'
        proxy(x,media,x['seconds'],role=x.get('role'),box=x.get('box'))
        desc=mode=='stem' and x['role'] or ''
        return inspect(av,media,work,mode,desc,check=check)
def evidence(av,d,mode):
    need(d['analysis'] and d['windows']>0 and d['status'] in ('observed','passed','rejected'),'缺真实工具回执')
    need(d['hasAudio'] or mode!='stem','未听见独立分轨')
    if mode=='stem':
        need(all(q['frames']==0 and q['audio'] is True for a in d['analysis'] for q in a['receipts']),'独听必须只请求音频')
    if mode=='region':need(not d['hasAudio'],'分区实看未隔离混音')
    av.cover([(x['start'],x['end']) for x in d['analysis']],d['start'],d['end'])
    if len(d['analysis'])>1 or mode in ('guided','blind'):
        av.cover([(x['start'],min(x['end'],x['start']+x['duration']+1e-6)) for x in d['analysis']],d['start'],d['end'])
    for part in d['analysis']:
        if mode=='guided':rules28.review_window(part,d['hasAudio'])
        if not d['issues']:need(not part['issues'],'窗口仍有未解决的问题')
        need(abs(part['duration']-part['end']+part['start'])<=.10,'片段与原件时长不符')
        for key in ('visual','heard','judgement'):
            value=part[key]
            need(isinstance(value,str) and value.strip() and not any(t in value for t in ('未实听','未实看','无法读取','未能听到','未收到音频','未完成审片')),'缺少模型实看实听的依据')
        if mode!='stem':
            av.cover([(q['start'],min(q['end'],part['duration'])) for q in part['receipts'] if q['frames']>0],0,part['duration'])
        if d['hasAudio']:
            av.cover([(q['start'],min(q['end'],part['duration'])) for q in part['receipts'] if q['audio'] is True],0,part['duration'])
    need(sum(len(x['receipts']) for x in d['analysis'])==d['windows'],'视听记录读取次数不符')
    return d
def note(d):
    return [dict(start=x['start'],end=x['end'],visual=x['visual'],heard=x['heard'],judgement=x['judgement']) for x in d['analysis']]


def record(av,box,key,signature,task,mode):
    keyfile=box/(key+'.json')
    ident=fingerprint([VERSION,key,signature])
    if keyfile.is_file():
        saved=av._load(keyfile)
        if saved.get('id')==ident and saved.get('digest')==fingerprint(saved.get('data')):
            try:return evidence(av,saved['data'],mode)
            except (ValueError,KeyError,TypeError,IndexError):pass  # Incomplete older window. Re-read only in this authorized run.
    data=evidence(av,task(),mode)
    av.reader.write(keyfile,dict(id=ident,digest=fingerprint(data),data=data))
    return data

def parts(av,project,path,box,check=None,workers=2):
    sha=av.reader.digest(Path(path))
    jobs={'source'+str(i):('source',r) for i,r in enumerate(project['sources'])}
    jobs.update({k:('stem',dict(v,role=k)) for k,v in project['tracks'].items()})
    if project['regions']:
        jobs.update({'region'+str(i):('region',dict(path=str(path),seconds=project['duration'],box=b,sha256=sha)) for i,b in enumerate(project['regions'])})
    def one(key):
        mode,x=jobs[key]
        def read():return read_unit(av,box/'calls'/key,(mode,x),check)
        data=record(av,box,key,x,read,mode)
        if mode=='source':
            need(data['sha256']==x['sha256'] and abs(data['start']-x['start'])<=.001 and abs(data['end']-x['start']-x['seconds'])<=.001,'原片与确认时段不符')
        else:need(abs(data['end']-data['start']-x['seconds'])<.12,'分轨或区域长度不匹配')
        return key,data
    if workers==1:return dict(one(k) for k in jobs)
    with ThreadPoolExecutor(max_workers=workers) as pool:return dict(pool.map(one,jobs))


def audio_samples(spec,n):
    # Analysis at 4 kHz only estimates relative gain/onsets. It never substitutes for listening.
    b=ff(*inp(spec['path'],spec.get('start',0)),'-t',n,'-map','0:a:0','-vn','-ac','1','-ar','4000','-f','f32le','pipe:1')
    a=array.array('f',b)
    need(len(a)>=max(1,int((n-.10)*4000)),'音频提前结束')
    if len(a)<int(n*4000):a.extend([0.]*(int(n*4000)-len(a)))
    return a[:int(n*4000)]
def db(x):return round(10*math.log10(max(1e-11,x)),2)
def dots(x,y):
    if hasattr(math,'sumprod'):return math.sumprod(x,y)
    return sum(i*j for i,j in zip(x,y))
def correlation(a,b):
    return dots(a,b)/math.sqrt(max(1e-16,dots(a,a)*dots(b,b)))
def peaks(values,hz,gap):
    if not values:return []
    chosen=[]
    limit=max(.00001,sum(values)/len(values)*1.1)
    for i in sorted(range(len(values)),key=lambda j:-values[j]):
        if values[i]<limit or len(chosen)>=max(5,len(values)*3/hz):break
        if not any(abs(i-j)<gap*hz for j in chosen):chosen.append(i)
    return [round(i/hz,4) for i in sorted(chosen)]
def nearest(values,t):
    return min(values,key=lambda v:abs(v-t)) if values else None
def audio_stats(path,cfg):
    n=cfg['duration']
    mix=audio_samples({'path':str(path)},n)
    signals={};stats={}
    for role,s in cfg['tracks'].items():
        a=audio_samples(s,n)
        need(dots(a,a)>1e-8,'独立轨静音，无法核实其内容')
        for old in signals.values():need(abs(correlation(old,a))<.9999,'两个分轨是同一声音，不能当作分轨独听')
        signals[role]=a
        energy=[math.sqrt(dots(a[i:i+80],a[i:i+80])/80) for i in range(0,len(a),80)]
        stats[role]=dict(meanDB=db(dots(a,a)/len(a)),onsets=peaks([max(0,v-(energy[i-1] if i else 0)) for i,v in enumerate(energy)],50,.12),mixCorrelation=round(correlation(mix,a),4))
    ref=array.array('f',map(sum,zip(*signals.values())))
    delta=db(dots(mix,mix)/max(1e-12,dots(ref,ref)))
    corr=round(correlation(mix,ref),4)
    return dict(tracks=stats,referenceDB=db(dots(ref,ref)/len(ref)),gainChangeDB=delta,alignment=corr,
                peakDB=db(max(ref,key=abs)**2))
def motion(path,cfg,mix):
    regions=[]
    for x,y,w,h in cfg['regions']:
        raw=ff(*inp(path),'-map','0:v:0','-an','-vf',f'crop=iw*{w}:ih*{h}:iw*{x}:ih*{y},fps=12,scale=32:18,format=gray','-f','rawvideo','pipe:1')
        need(len(raw)>=576,'区域无法解码')
        diff=[0.]+[sum(abs(v-b) for v,b in zip(raw[i:i+576],raw[i-576:i]))/576 for i in range(576,len(raw),576)]
        regions.append(dict(box=[x,y,w,h],samples=len(diff),changes=peaks(diff,12,.21),average=round(sum(diff)/len(diff),3),maxChange=round(max(diff),3)))
    changes=sorted(set(t for r in regions for t in r['changes']))
    audio=mix.get('tracks',{})
    onsets=audio.get('music',{}).get('onsets',[])
    fx=audio.get('sfx',{}).get('onsets',[])
    alignment=[]
    for t in sorted(set(cfg['cuts']+cfg['events']+changes)):
        m=nearest(onsets,t);f=nearest(fx,t)
        alignment.append(dict(seconds=t,motion=nearest(changes,t),music=m,fx=f,
                              musicOffsetMs=round((m-t)*1000) if m is not None else None,
                              fxOffsetMs=round((f-t)*1000) if f is not None else None))
    return dict(regions=regions,accents=alignment)
def issue(why,n,kind='sound',a=0,b=None):
    return dict(kind=kind,start=a,end=b or n,reason=why)

def align_cues(av,cfg,marks,dest):
    """Reposition only declared isolated SFX. Preserve every sample outside the approved windows."""
    if not marks:return cfg
    track=cfg['tracks'].get('sfx')
    need(track and isinstance(marks,list) and len(marks)<=64,'需要可单独识别的拟音轨和有限的校正清单')
    n=cfg['duration']
    nodes=[];destinations=[];windows=[]
    def tick(t):return round(t*48000)
    for mark in marks:
        a,b,t=mark['start'],mark['end'],mark['to']
        need(all(number(x) for x in [a,b,t]) and 0<=a<b<=n and 0<=t and t+b-a<=n and abs(t-a)<=.5,'拟音校正超出授权区间或超过半秒')
        need(any(abs(t-v)<.002 for v in cfg['events']+cfg['cuts']),'校正目标必须是工程已确认的动作时码')
        windows.append((tick(a),tick(b),tick(t)))
    windows.sort()
    need(all(i[1]<=j[0] for i,j in zip(windows,windows[1:])),'源拟音区间重叠')
    placements=sorted((t,t+b-a) for a,b,t in windows)
    need(all(i[1]<=j[0] for i,j in zip(placements,placements[1:])),'目标拟音重叠')
    cursor=0
    for a,b,t in windows:
        if a>cursor:nodes.append((cursor,a,cursor))
        nodes.append((a,b,t))
        cursor=b
    if cursor<tick(n):nodes.append((cursor,tick(n),cursor))
    graph=['[0:a]aresample=48000,apad,atrim=end_sample='+str(tick(n))+',asplit='+str(len(nodes))+''.join(f'[c{i}]' for i in range(len(nodes)))]
    for i,(a,b,t) in enumerate(nodes):
        graph.append(f'[c{i}]atrim=start_sample={a}:end_sample={b},asetpts=N/SR/TB,adelay={t}S:all=1,apad=whole_len={tick(n)}[u{i}]')
    graph.append(''.join(f'[u{i}]' for i in range(len(nodes)))+f'amix=inputs={len(nodes)}:normalize=0,atrim=end_sample={tick(n)}[fixed]')
    target=Path(dest).with_name(Path(dest).name+'.sfx.wav')
    need(not target.exists() and not target.is_symlink(),'请使用新的拟音修订文件名')
    ff(*inp(track['path'],track['start']),'-filter_complex',';'.join(graph),'-map','[fixed]','-c:a','pcm_f32le',target)
    adjusted=dict(path=str(target.resolve()),start=0,seconds=n,sha256=av.reader.digest(target))
    need(abs(info(target)[1]-n)<.001 and adjusted['sha256']!=track['sha256'],'拟音修订文件异常')
    return dict(cfg,tracks=dict(cfg['tracks'],sfx=adjusted))


def shorten(cfg,issues):
    # An editor must explicitly mark the earliest safe out point.
    target=cfg.get('safeTailEnd')
    if not target or target>=cfg['duration']-.15 or not set(cfg['tracks'])<= {'music','sfx'}:return None
    if any(t>=target-.15 for t in cfg['events']+cfg['cuts']+[s['at'] for s in cfg['sources']]):return None
    for x in issues:
        if (x['kind']=='rhythm' and x['end']>=cfg['duration']-.15 and
            any(w in x['reason'] for w in ('静止','拖沓','缩短','等待','冗长','停留偏长'))):
            return target
    return None

def fix_sound(path,out,cfg,mix,issues):
    """Only rebuild from original, time-aligned tracks. Never rewrite the original or stretch speech."""
    dest=Path(out).absolute()
    need(dest.parent.is_dir() and not dest.exists() and not dest.is_symlink(),'返修必须另存到新的文件')
    need(dest.suffix.lower() in ('.mp4','.mov','.mkv','.m4v'),'自动重混需另存为 MP4、MOV 或 MKV')
    target=shorten(cfg,issues)
    n=target or cfg['duration']
    need(cfg['sound'] and mix,'无可复核的原始音轨')
    labels=[];commands=[];inputs=inp(path)
    for i,(name,src) in enumerate(cfg['tracks'].items(),1):
        inputs+=inp(src['path'],src['start'])
        label=f's{i}'
        labels.append('['+label+']')
        f=f'[{i}:a:0]aresample=48000,apad,atrim=duration={n},asetpts=PTS-STARTPTS'
        if name=='music' and 'voice' in cfg['tracks'] and any(x['kind']=='speech' or '盖' in x['reason'] for x in issues):f+=',volume=-5dB'
        if target:f+=f',afade=t=out:st={max(0,n-.24)}:d=0.24'
        commands.append(f+'['+label+']')
    commands.append(''.join(labels)+f'amix=inputs={len(labels)}:duration=longest:normalize=0,alimiter=limit=0.94:level=false:latency=true,atrim=duration={n}[mix]')
    with tempfile.TemporaryDirectory(dir=dest.parent) as d:
        tmp=Path(d)/('repair'+dest.suffix)
        video=['-c:v','copy'] if not target else ['-c:v','libx264','-crf','14','-threads','2','-pix_fmt','yuv420p']
        ff(*inputs,'-filter_complex',';'.join(commands),'-map','0:v:0','-map','[mix]',*video,'-c:a','aac','-b:a','224k','-t',n,tmp)
        install_copy(tmp,dest)
    return dest
def comparison(av,old,new,issues,box,check,cfg):
    n,sound=av.probe(new)
    prior,was_sound=av.probe(old)
    measurements=audio_stats(new,cfg) if sound else {}
    need(sound==was_sound,'返修改变了声音配置，须另行核对')
    if max(n,prior)<=8 and issues:
        intervals=[[0,min(n,prior)]]
    else:intervals=[]
    for x in sorted(issues,key=lambda i:i['start']):
        a,b=x['start'],x['end']
        need(number(a) and number(b) and 0<=a<b<=max(prior,n)+.12,'旧版问题时间范围无效')
        left=max(0,min(a-.4,min(prior,n)-.8));right=min(prior,n,b+.4)
        need(right>left,'改动时段无法对齐')
        if intervals and left<=intervals[-1][1]:intervals[-1][1]=max(right,intervals[-1][1])
        else:intervals.append([left,right])
    need(intervals,'返修缺原始问题清单')
    items=[]
    for a,b in intervals:
        at=a
        while at<b-.0001:
            length=min(8.,b-at)
            if check:check()
            with tempfile.TemporaryDirectory(prefix='ll-compare-') as d:
                clip=Path(d)/'ab.mp4'
                graph=[]
                lengths=[length if at+length<min(n,prior)-.001 else end-at for end in (prior,n)]
                need(max(lengths)<=12,'修改范围过大，无法自动匹配旧版时段')
                for i,span in enumerate(lengths):
                    graph.append(f'[{i}:v]trim=duration={span},setpts=PTS-STARTPTS,fps=30,scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2,setsar=1[v{i}]')
                    if sound:graph.append(f'[{i}:a]apad,atrim=duration={span},asetpts=PTS-STARTPTS,aresample=48000[a{i}]')
                graph.append('[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]' if sound else '[v0][v1]concat=n=2:v=1:a=0[v]')
                maps=['-map','[a]','-c:a','aac'] if sound else ['-an']
                ff(*inp(old,at),*inp(new,at),'-filter_complex',';'.join(graph),'-map','[v]',*maps,'-c:v','libx264','-threads','2','-preset','veryfast',clip)
                prompt=f'原件起点 {at:.3f} 秒。前 {lengths[0]:.3f} 秒为旧版，后 {lengths[1]:.3f} 秒是同起点新版。拼接位置不是成片剪口。上轮问题为 '+json.dumps(issues,ensure_ascii=False)[:2200]
                prompt+='。本会话负责比较两个实际播放版本可见、可听的新旧差异。独立轨另有专门的原速独听及与混音对照会话，不得将此拼接代理当作分轨。新版与本次独立轨逐样本对照，增益偏差单位 dB 和相关度分别为 '+str((measurements.get('gainChangeDB'),measurements.get('alignment')))+'。仍听到或看到的缺陷必须退回。'
                r=record(av,box,'compare-'+str(len(items)),[av.reader.digest(old),av.reader.digest(new),prompt],lambda:inspect(av,clip,box/('compare-'+str(len(items))),'compare',prompt,check=check),'compare')
                items.append(dict(at=at,seconds=length,report=evidence(av,r,'compare')))
            at+=length
    return items


def summarize(cfg,observed,blind,mix,visual):
    def compact(data,limit):
        s=json.dumps(data,ensure_ascii=False,separators=(',',':'))
        return s if len(s)<=limit else s[:limit//2]+'（中间详见原始分段记录）'+s[-limit//2:]
    where=[dict(at=x['at'],seconds=x['seconds'],intent=x['intent']) for x in cfg['sources']]
    return '\n'.join((
        '片型、目标、脚本 '+compact([cfg[k] for k in ('genre','goal','script')],4600),
        '对照选镜单 '+compact(where,1800),
        '原片、可用时段与区域、独听详情 '+compact({k:note(d) for k,d in observed.items()},9500),
        '先前独立盲审 '+compact([note(blind),blind['issues']],2400),
        '实际分轨合成与当前混音的相对增益，负值表示偏低 '+compact(mix,1800),
        '动作、音符和音效起点的测量结果，核实是否自然，不要求每次动作机械合拍 '+compact(visual,2100),
        '分别说明观众理解与目标、源片与成片、各轨与混音、动作节拍与区域、跨镜连续性。先前意见须逐项对照，若有异议给出实际画面或声音证据；仍需修改必须写入 issues，不得仅写在意见里。'))
def long_review(av,path,cfg):
    # Detect repeats and holds on the timeline, in addition to semantic review of overlapping windows.
    n=cfg['duration']
    if n<=20:return {}
    raw=ff(*inp(path),'-map','0:v:0','-an','-vf','fps=4,scale=64:36,format=gray','-f','rawvideo','pipe:1')
    size=64*36
    need(abs(len(raw)/size/4-n)<=.3,'长片检测时间线不完整')
    seen={};repeats=[];holds=[];still=None;prev=None;keys=[]
    for i in range(0,len(raw),size):
        pic=raw[i:i+size]
        at=i/size/4
        keys.append(hashlib.sha256(bytes(b>>3 for b in pic)).digest())
        if prev:
            delta=sum(abs(a-b) for a,b in zip(pic,prev))/size
            if delta<.13:
                if still is None:still=at-.25
            elif still is not None:
                if at-still>=2:holds.append([still,at])
                still=None
        if len(keys)>=6:
            key=tuple(keys[-6:])
            if len(set(key))>2:
                if key in seen and at-seen[key]>=1.5:
                    if not repeats or at-repeats[-1][1]>=1.5:repeats.append([seen[key]-1.25,at-1.25])
                else:seen[key]=at
        prev=pic
    if still is not None and n-still>=2:holds.append([still,n])
    return dict(seconds=n,frameSamples=len(keys),possibleRepeats=repeats,holds=holds)

def review_log(data):
    parts=data['analysis']
    return dict(sessions=len(parts),reads=data['windows'],elapsedSeconds=round(sum(row.get('elapsed',0) for row in parts),3),
                spans=[[row['start'],row['end']] for row in parts],
                transitions=[dict(previousEnd=a['end'],start=b['start'],overlap=round(a['end']-b['start'],6),
                                  previous=a['judgement'],current=b['judgement']) for a,b in zip(parts,parts[1:])])

def stage_data(av,path,folder,cfg,stage,check,prior=None,callbacks=(None,None)):
    base=folder/'six'
    sha=av.reader.digest(path)
    box=base/'evidence'
    if prior:box=base/('revision-'+sha[:20])
    box.mkdir(parents=True,exist_ok=True)
    t0=time.time_ns()
    before,after=callbacks
    if check:check()
    # Blind run is isolated. Only a neutral clip, never the goal, filename, EDL, flags or prior finding, enters this session.
    blind=record(av,box,'blind',sha,lambda:inspect(av,path,box/'calls/blind','blind',check=check),'blind')
    need(blind['sha256']==sha,'盲审与当前文件版本不符')
    blind_done=time.time_ns()
    if prior and fingerprint(cfg)==prior['cfgHash']:
        observed={k:v for k,v in prior['observations'].items() if not k.startswith('region')}
        if cfg['regions']:
            # A lossless picture stream copy permits reuse only on identical decoded frames.
            if picture_hash(path)==prior['pictureHash']:
                observed.update({k:v for k,v in prior['observations'].items() if k.startswith('region')})
            else:observed=parts(av,cfg,path,box,check,1)
    else:
        if prior and prior.get('project',{}).get('sources')==cfg['sources']:
            for i,source in enumerate(cfg['sources']):
                key='source'+str(i)
                data=prior['observations'][key]
                av.reader.write(box/(key+'.json'),dict(id=fingerprint([VERSION,key,source]),digest=fingerprint(data),data=data))
        observed=parts(av,cfg,path,box,check,1 if check or before or after else 2)
    audio=audio_stats(path,cfg) if cfg['sound'] else {}
    visual=motion(path,cfg,audio)
    continuity=long_review(av,path,cfg)
    prompt=rules28.prompt()+'\n'+summarize(cfg,observed,blind,audio,visual)
    if continuity:
        prompt+='。整片解码抽样的疑似重复时刻和长停留段，逐条核对，静帧不一定是问题。'+json.dumps(continuity,ensure_ascii=False)[:1600]
    timings=sorted(set(cfg['events']+cfg['cuts']))
    if check:check()
    first=time.time_ns()
    guided=record(av,box,'guided-'+stage,[sha,prompt,timings,stage],
        lambda:inspect(av,path,box/'calls/guided','guided',prompt,cuts=timings,check=check,stage=stage),'guided')
    need(guided['record']!=blind['record'] and guided['sha256']==sha,'未取得独立对照审片结果')
    # An independent objection cannot be dropped simply because the other review passed.
    rules28.voice_check(cfg,guided)
    problems=list(blind['issues'])+list(guided['issues'])
    n=cfg['duration']
    if audio:
        for role in cfg['tracks']:
            for row in observed[role]['issues']:
                problems.append(dict(row,reason=role+' 独听，'+row['reason']))
        if abs(audio['gainChangeDB'])>12:
            problems.append(issue('成片相对已配平分轨总和的增益变化为 '+str(audio['gainChangeDB'])+' dB，须重新核对混音',n))
        if audio['alignment']<.12:
            problems.append(issue('成片与提供的音频轨时间或内容不对应',n))
    for key,d in observed.items():
        if key.startswith('region'):
            for row in d['issues']:problems.append(dict(row,reason=key+' 区域实看，'+row['reason']))
    if len(cfg['regions'])>1:
        for row in visual['regions']:
            if row['maxChange']<.01:
                problems.append(issue('分屏区域未测到独立画面变化 '+str(row['box']),n,'action'))
    if prior:
        for pair in prior.get('_comparisons',[]):
            for row in pair['report']['issues']:
                problems.append(issue('同窗返修前后对照仍存在问题，'+row['reason'],n,row['kind'],pair['at'],min(n,pair['at']+pair['seconds'])))
    need(av.reader.digest(path)==sha,'本次检查中视频已被替换')
    for media in cfg['sources']+list(cfg['tracks'].values()):
        need(av.reader.digest(Path(media['path']))==media['sha256'],'原件在审片期间发生变化')
    decision=[dict(id=src.get('id') or src['sha256'][:16],sha256=src['sha256'],start=src['start'],end=src['start']+src['seconds'],
                   timeline=src['at'],intent=src['intent'],windows=observed['source'+str(i)]['windows'],
                   cautions=observed['source'+str(i)]['issues']) for i,src in enumerate(cfg['sources'])]
    logs={k:review_log(d) for k,d in dict(observed,blind=blind,guided=guided).items()}
    for i,item in enumerate(prior.get('_comparisons',[]) if prior else []):logs['compare'+str(i)]=review_log(item['report'])
    return dict(stage=stage,sha256=sha,selection=decision,continuity=continuity,log=logs,elapsedSeconds=round((time.time_ns()-t0)/1e9,3),project=cfg,cfgHash=fingerprint(cfg),pictureHash=picture_hash(path),started=t0,
                blindDone=blind_done,guidedStarted=first,blind=blind,observations=observed,audio=audio,motion=visual,guided=guided,
                comparisons=prior.get('_comparisons',[]) if prior else [],issues=problems)
def picture_hash(path):
    return ff(*inp(path),'-map','0:v','-an','-f','hash','-hash','sha256','-').decode().strip()
def audit_record(av,fold,stage,actual,report,proof):
    need(proof['schema']==VERSION and proof['stage']==stage and proof['status']=='passed' and not proof['issues'],'缺本版六项复核')
    rounds=proof['rounds']
    need(1<=len(rounds)<=2,'轮次异常')
    x=rounds[-1]
    cfg=x['project']
    need(cfg.get('rules')==rules28.VERSION,'缺28章本版工程记录')
    rules28.deliverable(actual,cfg)
    rules28.voice_check(cfg,x['guided'])
    need(x['sha256']==report['sha256']==av.reader.digest(actual) and fingerprint(cfg)==x['cfgHash'],'交付文件或工程发生变化')
    need(not x['issues'] and x['blindDone']<=x['guidedStarted'] and x['blind']['record']!=x['guided']['record'],'独立审片未通过')
    for kind in ('blind','guided'):
        d=evidence(av,x[kind],kind)
        need(not d['issues'] and d['sha256']==x['sha256'] and d['start']==0 and abs(d['end']-cfg['duration'])<.0001,'未按当前完整版本完成两次审片')
    if cfg['duration']>20:
        need(x['continuity']['frameSamples']>0 and abs(x['continuity']['seconds']-cfg['duration'])<.001,'缺少长片时间线检查')
        for key in ('guided','blind'):
            log=review_log(x[key])
            need(log==x['log'][key] and log['sessions']>1 and all(t['overlap']>=0 for t in log['transitions']),'长片接缝或调用记录不全')
    need(x['guided']['record']==report['record'] and x['guided']['analysis']==av._detail(fold,report)['analysis'],'复查记录不匹配')
    need(cfg['sound'] is report['hasAudio'] and abs(cfg['duration']-report['end'])<=.00001,'工程时长或音轨不一致')
    if cfg['sound']:
        need(abs(x['audio']['gainChangeDB'])<=12 and x['audio']['alignment']>=.12,'混音与分轨不符')
        need(cfg['tracks'] and set(cfg['tracks'])==set(x['audio']['tracks']),'独立轨记录不全')
    need(len(x['motion']['regions'])==len(cfg['regions']),'画面区域检查不全')
    need(cfg['sources'] or cfg.get('generated'),'缺选镜或生成资料')
    for i,s in enumerate(cfg['sources']):
        unit=evidence(av,x['observations']['source'+str(i)],'source')
        need(unit['sha256']==s['sha256'] and abs(unit['start']-s['start'])<.0001 and abs(unit['end']-s['start']-s['seconds'])<.0001,'原片区间未覆盖')
    for k in cfg['tracks']:
        unit=evidence(av,x['observations'][k],'stem')
        need(not unit['issues'] and abs(unit['end']-cfg['duration'])<.12,'独听未通过')
    if cfg['regions']:
        for i in range(len(cfg['regions'])):
            d=evidence(av,x['observations']['region'+str(i)],'region')
            need(not d['issues'] and abs(d['end']-cfg['duration'])<.12,'区域实看未通过')
            need(x['motion']['regions'][i]['box']==cfg['regions'][i],'分屏区域有变动')
    if len(rounds)>1 or proof.get('previous'):
        need(x['comparisons'] and (len(rounds)==1 or rounds[0]['sha256']!=x['sha256']),'没有返修对照或重复检查原片')
        for c in x['comparisons']:need(not evidence(av,c['report'],'compare')['issues'],'对照未通过')
    for item in cfg['sources']+list(cfg['tracks'].values()):
        p=Path(item['path'])
        need(p.is_file() and not p.is_symlink() and av.reader.digest(p)==item['sha256'],'原件或分轨已变更')
    return True

def execute(av,path,folder,stage,project,cuts,silent,check,repair_to,before=None,after=None):
    path=Path(path).resolve();folder=Path(folder)
    writer=av.reader.write
    result=folder/'six/result.json'
    proof=dict(schema=VERSION,stage=stage,status='pending',issues=[],rounds=[])
    writer(result,proof)
    old=getattr(av.reader._REQUEST,'hooks',None)
    av.reader._REQUEST.hooks=(before,after)
    try:
        cfg=prepare(av,path,project,cuts,silent)
        p=project if isinstance(project,dict) else av._load(Path(project))
        prior=None
        if p.get('previous'):
            prev=Path(p['previous'])
            if not isinstance(project,dict):prev=Path(project).resolve().parent/prev
            need(prev.is_file() and av.reader.digest(prev)!=av.reader.digest(path),'旧版证据缺失或版本没有变化')
            proof['previous']=av.reader.digest(prev)
            prior=dict(cfgHash=None,_comparisons=comparison(av,prev,path,p.get('previousIssues') or [],folder/'six/prev',check,cfg))
        current=path
        for attempt in range(2):
            record=stage_data(av,current,folder,cfg,stage,check,prior,(before,after))
            proof['rounds'].append(record)
            proof['issues']=record['issues']
            proof['status']='rejected' if record['issues'] else 'passed'
            writer(result,proof)
            guided=record['guided']
            if not record['issues']:
                r={k:v for k,v in guided.items() if k!='analysis'}
                if current!=path:
                    r['repaired']=str(current)
                    revised=dict(p,tracks=cfg['tracks'],sources=cfg['sources'],cuts=cfg['cuts'],events=cfg['events'])
                    revised.pop('sfxEdits',None)
                    revised.pop('previous',None)
                    revised.pop('previousIssues',None)
                    writer(folder/'six/revised-project.json',revised)
                r['six']=fingerprint(proof)
                writer(folder/'视频理解'/(r['record']+'.json'),dict(r,analysis=guided['analysis']))
                writer(folder/'视频理解.json',r)
                return r
            can_fix=cfg['sound'] and (shorten(cfg,record['issues']) or any(i['kind'] in ('speech','sound','rumble') for i in record['issues']))
            if attempt or not repair_to or not can_fix:break
            if check:check()
            previous=current
            if p.get('sfxEdits') and any(i['kind'] in ('sound','rhythm','action') for i in record['issues']):
                cfg=align_cues(av,cfg,p['sfxEdits'],repair_to)
            current=fix_sound(previous,repair_to,cfg,record['audio'],record['issues'])
            target=shorten(cfg,record['issues'])
            if target:
                actual,has_sound=av.probe(current)
                need(has_sound and abs(actual-target)<.10,'返修时长与安全剪口不符')
                cfg=dict(cfg,duration=actual,tracks={k:dict(t,seconds=actual) for k,t in cfg['tracks'].items()})
            else:need(record['pictureHash']==picture_hash(current),'音轨返修意外改变了画面')
            prior=dict(record)
            prior['_comparisons']=comparison(av,previous,current,record['issues'],folder/'six/compare',check,cfg)
        writer(folder/'视频理解.json',dict(status='rejected',stage=stage,issues=proof['issues'],summary='六项审片退回，见逐项时码'))
        raise ValueError('六项审片退回，'+str(proof['issues'][0]['reason'])[:160])
    except Exception as e:
        if proof['status']!='rejected' or len(proof['rounds'])<2 and (repair_to and '六项审片退回' not in str(e)):
            proof.update(status='error',why=str(e)[:256])
            writer(result,proof)
        if isinstance(e,(ValueError,InterruptedError)):raise
        if isinstance(e,(OSError,KeyError,IndexError,TypeError,AttributeError)):raise ValueError('工程或轨道证据不完整，保留未审稿') from e
        raise
    finally:av.reader._REQUEST.hooks=old


def install_copy(tmp,dest):
    """Exclusive publication to a new path, including on volumes without hard links."""
    try:os.link(tmp,dest)
    except FileExistsError:raise
    except OSError:
        with Path(tmp).open('rb') as src, Path(dest).open('xb') as dst:
            try:shutil.copyfileobj(src,dst,1024*1024)
            except BaseException:
                dst.close()
                Path(dest).unlink(missing_ok=True)
                raise
