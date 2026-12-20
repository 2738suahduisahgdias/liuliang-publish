"""预检只读记录。终审同时核验实际文件和本轮视听工具结果。"""
import sys, json, math, argparse
from pathlib import Path
ITEMS="人声 创意 画面 节奏 产品表达 素材利用 技术质量".split()
def require(cond, why):
    if not cond: raise ValueError(why)
def has(v):
    return isinstance(v,str) and v.strip() not in ('','待填','待核','未核实','未听','未看','...')
def num(v):
    return type(v) in (int,float) and math.isfinite(v)

import importlib.util as _ilu28
_spec28=_ilu28.spec_from_file_location('_ll_rules28',Path(__file__).resolve().with_name('ll_rules28.py'))
rules28=_ilu28.module_from_spec(_spec28)
_spec28.loader.exec_module(rules28)
def check(d, stage):
    rules28.pre(d)
    n=d['时长']
    require(num(n) and n>0 and has(d['画幅']) and d['画幅']==d['指定画幅'],'时长或画幅不符')
    require(num(d['原片起点']) and d['原片起点']>=0 and (not d['指定开头'] or d['原片起点']==0),'指定开头不得截取中段')
    if '指定时长' in d:require(n==d['指定时长'],'时长与指令不符')
    for k in ('定位','创意','运镜与组合'): require(has(d[k]),'缺少'+k)
    voice=d['人声'];music=d['音乐']
    if voice is not None:
        require(voice['速度']==1 and voice['保留停顿呼吸'] is True and has(voice['原速独听']),'未核实独立自然人声或改变了语速和气口')
    if music is not None:
        require(has(music['独听']) and music['拍点'] and all(num(x) and 0<=x<n for x in music['拍点']),'音乐独听或拍点记录缺失')
    def interval(s):
        a,b=s['起'],s['止']
        require(num(a) and num(b) and 0<=a<b<=n,'时段越界')
        return a,b
    require(d['分镜'],'缺分镜')
    for s in d['分镜']:
        interval(s)
        require(all(has(s[k]) for k in ('文案或意图','主体动作和结果','原件实看')),'缺画面内容、文案或视频理解依据')
        if s.get('转牌') or s.get('成批'):
            ids=s['各区域原件ID'];sha=s['各区域指纹']
            require(len(ids)>1 and len(ids)==len(set(ids))==len(sha)==len(set(sha)) and all(map(has,ids+sha)),'缺多源或有重复牌面')
            require(s['各区独立播放'] is True,'牌内没有独立播放')
    require(isinstance(d['动作和转场'],list),'缺动作和转场清单')
    if music is not None:require(d['动作和转场'],'未记录音乐落点')
    points=[]
    for hit in d['动作和转场']:
        t=hit['时间']
        require(has(hit['动作']) and num(t) and 0<=t<n,'无效的视觉事件')
        if music is not None:
            require(hit['对应拍点'] in music['拍点'],'无对应音乐拍点')
            if t!=hit['对应拍点']:require(has(hit.get('偏差复核')),'需复核视觉落点偏差')
        points.append(t)
    if stage=='preflight':return
    require(d['整版复看'] is True and d['完整解码'] is True and has(d['去字静音检查']),'缺整版、去字或技术复核')
    require(d['整体创意合格'] is True,'创意未通过，重做分镜和素材组合')
    win=[]
    silent=d.get('明确无声') is True
    require(not silent or (voice is None and music is None and not any(d.get(k) for k in ('现场声','环境声','音效','原声'))),'无声声明与声音设计冲突')
    for w in d['联合视听']:
        a,b=interval(w)
        require(all(has(w[k]) for k in ('方法','所见','所听或无声核实','对应判断')) and w['通过'] is True,'视听证据不足或未通过')
        if not silent: require(w.get('已实听') is True,'未实听，包括原声、现场声、环境声和音效')
        require(w.get('已实看') is True,'未实际查看画面')
        win.append((a,b))
    cursor=0
    for a,b in sorted(win):
        require(a<=cursor,f'视听缺口 {cursor:g}–{a:g} 秒')
        cursor=max(b,cursor)
    require(cursor==n,'缺尾段视听证据')
    for t in points:
        if t:require(any(a<t<b for a,b in win),f'{t} 秒前后缺同窗检查')
    for key in ITEMS:
        rec=d['验收'][key]
        interval(rec)
        require((rec['结论']=='通过' or (key=='人声' and voice is None and rec['结论']=='不适用')) and has(rec['证据']),key+'未核实或不合格')
    require(d['未覆盖'] == [],'仍有未覆盖的必要检查')
def _base_example():
    scope={'起':0,'止':10}
    return {'指定画幅':'横版','画幅':'横版','指定开头':True,'原片起点':0,'时长':10,'指定时长':10,
        '定位':'','创意':'','运镜与组合':'','人声':{'速度':1,'保留停顿呼吸':False,'原速独听':''},
        '音乐':{'独听':'','拍点':[]},'分镜':[{**scope,'文案或意图':'','主体动作和结果':'','原件实看':'','转牌':True,'各区域原件ID':[],'各区域指纹':[],'各区独立播放':False}],
        '动作和转场':[{'时间':0,'动作':'','对应拍点':0}],'联合视听':[{**scope,'方法':'','所见':'','所听或无声核实':'','对应判断':'','已实看':False,'已实听':False,'通过':False}],
        '整版复看':False,'完整解码':False,'去字静音检查':'','整体创意合格':False,'未覆盖':['待核实'],
        '验收':{k:{**scope,'结论':'未核实','证据':''} for k in ITEMS}}
def example():
    d=_base_example()
    d.update({k:'' for k in ['定稿','目标观众','核心卖点','情绪','黄金三秒','视觉风格','选材依据','技术方案']})
    d['分镜'][0].update(原文='',运镜='',来源='',分排=[])
    if d.get('人声') is not None:d['人声'].update(前两句='',量声调=None)
    if d.get('音乐') is not None:d['音乐'].update(曲名版本='',使用区间='',情绪变化='')
    return d
if __name__=='__main__':
    p=argparse.ArgumentParser(allow_abbrev=False,description=__doc__+' 无配音或无配乐的对应字段填 null。')
    p.add_argument('--example',action='store_true')
    p.add_argument('stage',nargs='?',choices=['preflight','review'])
    p.add_argument('record',nargs='?',type=Path)
    p.add_argument('--media',type=Path)
    p.add_argument('--av-dir',type=Path)
    p.add_argument('--project',type=Path)
    p.add_argument('--authorize-proxy',action='store_true')
    p.add_argument('--silent-requested',action='store_true')
    a=p.parse_args()
    if a.example: print(json.dumps(example(),ensure_ascii=False,indent=2));sys.exit(0)
    if not a.stage or not a.record:p.error('需要阶段与记录路径')
    try:
        d=json.loads(a.record.read_text(encoding='utf-8-sig'))
        check(d,a.stage)
        if a.stage=='review':
            import ll_av_gate as av
            require(a.media and a.av_dir,'终审需要 --media 实际文件与 --av-dir 视听证据目录')
            duration,sound=av.probe(a.media)
            rules28.deliverable(a.media,{'duration':duration,'ratio':{'横版':'16:9','竖版':'9:16','方形':'1:1'}.get(d['画幅'],d['画幅'])})
            require(abs(d['时长']-duration)<.001,'申报时长与实际时长不符')
            silent=d.get('明确无声') is True
            require(silent==a.silent_requested and silent==(not sound),'无声任务需要明确指定并核实无音轨')
            cuts=sorted(set(h['时间'] for h in d['动作和转场'] if 0<h['时间']<duration))
            if a.authorize_proxy:av.run(a.media,a.av_dir,'final',True,None,silent,project=a.project)
            require(av.verified(a.media,a.av_dir,'final'),'缺少本版完整视听结果或剪口复核')
            project=av._load(a.av_dir/'six/result.json')['rounds'][-1]['project']
            require(set(round(t,6) for t in cuts)<=set(project['cuts']+project['events']),'动作或剪口未在工程中实审')
    except (OSError,KeyError,TypeError,json.JSONDecodeError) as e:p.error('文件或字段异常 '+str(e))
    except ValueError as e:sys.exit('未通过 '+str(e))
    print('制作预检通过，尚未审片。' if a.stage=='preflight' else '终审记录与本版实际视听回执相符，发布仍需独立授权。')
