"""刘量视频制作预检及终审。只读本机原件，缺少证据保留草稿。"""
from pathlib import Path
import json, math, subprocess, hashlib, re, functools
VERSION='LL28.1'
ITEMS='人声 创意 画面 节奏 产品表达 素材利用 技术质量'.split()
def need(ok,msg):
    if not ok:raise ValueError('28章 · '+msg)
def text(v):
    return isinstance(v,str) and len(v.strip())>=2 and v.strip() not in ('待填','待查','未验收','未核实','未听','未看','通过','...','无','不详','未知')
def number(n):
    return type(n) in (int,float) and math.isfinite(n)
def block(s):
    need(not re.search(r'咖啡|coffee|吃.{0,4}玉灵膏.{0,5}特写|玉灵膏.{0,4}(?:进食|吃).{0,4}特写',s,re.I),'禁用素材，核实画面并换源')
def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()
def media(p):
    p=Path(p).resolve(strict=True)
    return _probe(str(p),p.stat().st_mtime_ns,p.stat().st_size)
@functools.lru_cache(maxsize=512)
def _probe(p,mt,size):
    try:
        d=json.loads(subprocess.check_output(['ffprobe','-v','error','-protocol_whitelist','file','-select_streams','v:0','-show_entries','stream=width,height,nb_frames,duration,codec_name:stream_side_data=rotation:format=duration','-of','json',p],timeout=35))
        v=d['streams'][0];w,h=v['width'],v['height']
        if any(q.get('rotation',0)%180 for q in v.get('side_data_list',[])):w,h=h,w
        seconds=float(v.get('duration') or d.get('format',{}).get('duration') or 0)
        need(seconds>0 and int(v.get('nb_frames',2))>1,'禁止用静帧冒充视频')
        return w,h,seconds
    except (IndexError,KeyError,TypeError,OSError,subprocess.SubprocessError) as e:raise ValueError('无法核实视频原件 '+p) from e
def hd(p,display=None):
    w,h,n=media(p)
    need(min(w,h)>=720 and max(w,h)>=1280,'请更换高清原件或重录 '+str(p))
    if display:need(w>=display[0] and h>=display[1],'禁止小源放大 '+str(p))
    return w,h,n
def dynamic(p,t,span):
    need(span>0 and t>=0 and t+span<=media(p)[2]+.05,'录屏入出点越界')
    try:
        data=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-protocol_whitelist','file','-ss',str(t),'-i',str(p),'-t',str(span),'-an','-vf',f'fps={min(60,10/span)},scale=160:90:flags=area,format=gray','-frames:v','10','-f','rawvideo','-'],timeout=40)
    except subprocess.SubprocessError as e:raise ValueError('实录解码失败') from e
    n=14400
    need(len(data)>=2*n and any(sum(abs(a-b)>10 for a,b in zip(data[:n],data[j:j+n]))>=16 for j in range(n,len(data),n)),'实录片段无可辨运动，请核对页面视频或真实操作')
def matrix(rows):
    need(isinstance(rows,list) and rows,'缺分组')
    seen=set();hashes=set()
    for row in rows:
        need(isinstance(row,list) and row,'空行')
        groups=set()
        for r in row:
            k=r['id'];h=r['sha256'];g=r['group']
            need(text(g) and k and re.fullmatch('[0-9a-f]{64}',h) and k not in seen and h not in hashes,'一卡一源，ID 或原件指纹重复或无效')
            seen.add(k);hashes.add(h);groups.add(g)
            block(str(r.get('title',''))+' '+g)
        need(len(groups)==1,'同排混类')
    return len(seen)
def pre(d):
    need(d.get('状态','制作') not in ('暂停','停止','只讨论','只写规则','先查原因','只选材'),'当前未进入正式制作阶段')
    for k in ('目标观众','核心卖点','情绪','黄金三秒','视觉风格','选材依据','技术方案'):
        need(text(d.get(k)),'导演设计缺 '+k)
    need(d.get('版式') not in ('大字报','PPT','截图漂浮'),'重新设计画面')
    if d.get('人声') is not None:
        v=d['人声'];need(v.get('速度')==1 and type(v['速度'])!=bool and v.get('保留停顿呼吸') is True and text(v.get('原速独听')) and text(v.get('前两句')),'先独听自然原声及开头')
        if '刘量' in str(d.get('定稿','')):need(v.get('量声调')==4,'刘量须逐处复听第四声')
    if d.get('音乐') is not None:
        m=d['音乐']
        for k in ('曲名版本','使用区间','情绪变化','独听'):need(text(m.get(k)),'音乐缺 '+k)
        if m.get('抖音热曲'):need(text(m.get('热度依据')),'热曲需核实')
        need(m.get('拍点') and d.get('动作和转场'),'缺音乐拍点或动作')
        for h in d['动作和转场']:
            need(h['对应拍点'] in m['拍点'],'拍点不在音乐分析内')
            need(abs(h['时间']-h['对应拍点'])<=1/d.get('fps',30) or text(h.get('偏差复核')),'动作偏拍需复核')
    cur=0;lines=[]
    for s in d['分镜']:
        need(number(s['起']) and number(s['止']) and abs(cur-s['起'])<.0001 and s['止']>s['起'],'分镜必须从零连续覆盖')
        cur=s['止']
        for k in ('文案或意图','主体动作和结果','原件实看','运镜','来源'):need(text(s.get(k)),'逐句分镜缺 '+k)
        lines.append(s.get('原文',''))
        if s.get('成批') or s.get('转牌'):
            r=s.get('分排');n=matrix(r)
            need([i['id'] for row in r for i in row]==s['各区域原件ID'] and [i['sha256'] for row in r for i in row]==s['各区域指纹'],'卡面与来源清单不一致')
            if s.get('数量展示'):need(n>3 and len(r)>1,'数量段需多排展开')
        if s.get('类型') in ('官网','工作台','一键','开源'):
            need(s.get('实录') is True and text(s.get('画面变化')),'缺真实录屏变化')
        if s.get('类型')=='一键':
            need(text(s.get('任务ID')) and text(s.get('点击反馈')) and s.get('任务ID')==s.get('输出任务ID'),'一键操作与结果不对应')
    need(abs(cur-d['时长'])<.0001,'缺少分镜尾段')
    if d.get('人声') is not None:
        need(text(d.get('定稿')) and ''.join(lines)==d['定稿'],'逐句原文未覆盖定稿')
    if d.get('品牌字标'):need(text(d.get('字体模板核对')) and text(d.get('实际尺寸检查')),'核对字形、字距及实际显示')
def seven(scores,issues):
    need(type(scores)==dict and set(scores)==set(ITEMS),'七项审美检查缺失')
    for k,row in scores.items():
        need(type(row)==dict and row.get('结论') in ('通过','退回','不适用') and text(row.get('证据')),'缺少具体证据 '+k)
        if row['结论']=='不适用':need(k=='人声','仅无口播项目可说明人声不适用')
        if row['结论']=='退回':need(issues,'退回项未写入返修清单 '+k)
def review_window(part,sound):
    seven(part.get('七项'),part['issues'])
    if sound:
        end=0
        for q in sorted(part['receipts'],key=lambda q:q['start']):
            if q['frames']>0 and q['audio'] is True:
                need(q['start']<=end+.04,'联合视听有缺口');end=max(end,q['end'])
        need(end>=part['duration']-.04,'必须同窗读取画面与声音')
def deliverable(path,cfg):
    w,h,n=media(path)
    need(min(w,h)>=1080 and (w==h or max(w,h)>=1920),'正式成片须达到横竖全高清，低清仅作预览')
    need(abs(n-cfg['duration'])<.06,'实际时长不符')
    if cfg.get('ratio') in ('16:9','9:16','1:1'):
        a,b=map(int,cfg['ratio'].split(':'));need(abs(w/h-a/b)<.003,'实际画幅不符')
    for r in cfg.get('sources',[]):
        block(Path(r['path']).name)
        hd(r['path'])
        if r.get('role') in ('site','operation','open'):dynamic(r['path'],r['start'],r['seconds'])
    if 'voice' in cfg.get('tracks',{}):need(cfg.get('voiceSpeed',1)==1,'禁止调速人声')
    need(not cfg.get('pendingApproval'),'任务未通过，请保留预览')
def project(project,data,path):
    if [0,0,1,1] not in data['regions']:data['regions']=[[0,0,1,1]]+data['regions']
    for k in ('ratio','voiceSpeed','pendingApproval'):
        if k in project:data[k]=project[k]
    for raw,s in zip(project.get('sources',[]),data['sources']):
        if raw.get('role'):s['role']=raw['role']
    if project.get('requestedSeconds') is not None:need(abs(project['requestedSeconds']-data['duration'])<.04,'指定时长不符')
    if project.get('opening'):need(project.get('scriptStart')==0,'开头不能截中段')
    if project.get('lockedScript') is not None:need(project['script']==project['lockedScript'],'文案已换版')
    check_export(path,data)
    deliverable(path,data)
    data['rules']=VERSION
def prompt():
    return ('按28章审查实际画面和声音。先隔离音频静看前三秒与主体动作，再同窗听看。按文案核对真实官网原生运动、真实点击和反馈、同任务结果与个人合集区别。数量需数字变化和同类多排动态原件。禁止旧片补位、吃玉灵膏特写、咖啡、数字人冒充真人、截图漂浮、暗重绿色主题、PPT大字报、糊图、拥挤字标。逐处听刘量的量为第四声，核对原速与呼吸、鼓点转场及音效。七项逐一填时间和可见或可听证据，无人声才能说明不适用。任何一项不合格填退回并给带时间的问题，整体创意失败须重做分镜。只评价实际要求，无需无关的特效与界面。')
def voice_check(cfg,report):
    if 'voice' in cfg['tracks']:
        need(any(p['七项']['人声']['结论']!='不适用' for p in report['analysis']),'人声轨未获独立判断')

def board(brief):
    d=brief['direction']
    need(brief.get('状态') not in ('停止','暂停','只讨论','只选材','只写规则','先查原因'),'暂停制作')
    if d.get('ratio'):need(d['ratio']==brief['ratio'],'请按指定画幅制作')
    if number(brief.get('seconds')):need(abs(brief['seconds']-d['duration'])<=1/d['fps'],'时长与需求不符')
    need(d.get('voiceSpeed',1)==1,'禁止调整人声速度')
    cursor=0
    for s in d['shots']:
        need(s['startFrame']==cursor and s['endFrame']>cursor,'分镜不连续')
        cursor=s['endFrame']
        block(' '.join(str(s.get(k,'')) for k in ['file','assetName','title']))
        if s.get('分排'):matrix(s['分排'])
    need(cursor>0 and abs(cursor-d['duration']*d['fps'])<=1,'分镜长度错误')

def check_export(path,data):
    p=Path(path);file=p.parent/'effects-used.json'
    if p.name not in ('横版.mp4','竖版.mp4') or not file.exists():return
    mode='wide' if p.name=='横版.mp4' else 'tall'
    plan=json.loads((p.parent/'导演预检.json').read_text())[mode]
    pre(plan)
    proof=json.loads(file.read_text())[mode]
    need(len(proof)==len(plan['分镜']),'导出镜头表长度不符')
    need(abs(plan['时长']-data['duration'])<.04,'导出与预检时长不符')
    data['ratio']='16:9' if mode=='wide' else '9:16'
    if plan.get('人声') is not None:need('voice' in data['tracks'],'未提供原始配音')
    if plan.get('音乐') is not None:need('music' in data['tracks'],'未提供独立音乐')
    for rec in proof:
        rows=rec.get('rows',[[rec]])
        matrix(rows)
        for i,row in enumerate(rows):
            for j,a in enumerate(row):
                hits=[q for q in data['sources'] if q['sha256']==a['sha256'] and abs(q['start']-a['source_in'])<.04]
                need(hits,'导出使用的原件未列入实审')
                for q in hits:q['role']=a['role']
                box=[j/len(row),i/len(rows),1/len(row),1/len(rows)]
                if box not in data['regions']:data['regions']=data['regions']+[box]
    data['exportHash']=sha(file)
