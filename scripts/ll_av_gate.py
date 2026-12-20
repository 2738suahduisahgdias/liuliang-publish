# SPDX-License-Identifier: MIT
"""刘量 Studio 视听核验。只能处理本次获准的素材，不以用户填写的通过状态替代实际回执。"""
import argparse
import importlib.util
import json
import math
from pathlib import Path
import re
import subprocess
import sys

def _reader():
    spec=importlib.util.spec_from_file_location('_ll_av_reader',Path(__file__).resolve().with_name('ll_av_reader.py'))
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
reader=_reader()

def _six_module():
    spec=importlib.util.spec_from_file_location('_ll_av_six',Path(__file__).resolve().with_name('ll_av_six.py'))
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
six=_six_module()
def _api():
    import types
    return types.SimpleNamespace(**{k:globals()[k] for k in ('reader','probe','_load','_detail','cover','verified')})

def _need(ok, reason):
    if not ok:
        raise ValueError(reason)

def _number(t):
    return type(t) in (float,int) and math.isfinite(t)

def cover(intervals,start,end):
    """检查连续并集。不能把首尾检查、重叠区间长度之和当成全覆盖。"""
    _need(_number(start) and _number(end) and 0<=start<end,'时间范围无效')
    cursor=start
    for a,b in sorted(intervals):
        _need(_number(a) and _number(b) and start<=a<b<=end+1e-6,'视听时码越界')
        _need(a<=cursor+1e-6,f'{cursor:g} 至 {a:g} 秒缺少实际视听回执')
        cursor=max(cursor,b)
    _need(cursor>=end-1e-6,f'从 {cursor:g} 秒到结尾未完成视听')

def probe(path):
    p=Path(path)
    _need(p.is_file() and not p.is_symlink() and p.stat().st_size>0,'没有可核对的实际视频文件')
    try:
        duration,has_audio=reader._probe(p.resolve())
        _need(_number(duration) and duration>0,'时长不正确')
        return duration,has_audio
    except Exception as e:
        raise ValueError('无法核实视频和音轨，不能放行') from e

def _load(p):
    _need(p.is_file() and not p.is_symlink() and p.stat().st_size<32000000,'缺少当前版本的可信审片记录')
    return json.loads(p.read_text(encoding='utf-8'))

def _detail(folder,r):
    token=r.get('record')
    _need(isinstance(token,str) and re.fullmatch(r'[a-f0-9]{16}-[0-9]{12,24}',token),'缺少本机审片任务编号')
    path=Path(folder)/'视频理解'/(token+'.json')
    _need(not path.parent.is_symlink(),'无效记录目录')
    data=_load(path)
    for k in ('record','stage','start','end','status','hasAudio','sha256','windows','issues'):
        _need(k in data and data[k]==r.get(k),'任务索引与工具证据不一致')
    return data

def _validate(path,folder,r,stage,allow_silent=False,start=0,seconds=None,cuts=None):
    _need(isinstance(r,dict) and r.get('stage')==stage,'视听任务类别不符')
    _need(r.get('status')==('observed' if stage=='source' else 'passed'),'未取得通过的视听回执。'+str(r.get('summary',''))[:144])
    _need(isinstance(r.get('issues'),list) and (stage=='source' or not r['issues']),'当前片段含待解决视听问题，不能认定为合格')
    duration,sound=probe(path)
    _need(sound or allow_silent is True,'缺少音轨。只有明确指定无声且核实无音轨才可通过')
    _need(r.get('hasAudio') is sound,'音轨与回执不一致')
    _need(r.get('sha256')==reader.digest(Path(path)),'媒体已换版，请重新实际看听')
    _need(_number(start) and 0<=start<duration and (seconds is None or _number(seconds) and seconds>0),'选段范围无效')
    end=duration if seconds is None else min(start+seconds,duration)
    if stage!='source':
        _need(start==0 and end>=duration-1e-6,'成片须覆盖实际完整时长')
    _need(_number(r.get('start')) and _number(r.get('end')) and abs(r['start']-start)<=1e-6 and abs(r['end']-end)<=1e-6,'回执与待验区间不同')
    detail=_detail(folder,r)
    spans=[]; count=0; dense=[]
    for window in detail['analysis']:
        a,b=window['start'],window['end']
        spans.append((a,b))
        length=window.get('duration',b-a)
        _need(_number(length) and abs(length-(b-a))<=.10,'代理与原件时长不符')
        _need(isinstance(window.get('issues'),list) and (stage=='source' or not window['issues']),'片段仍有未解决的问题')
        for k in ('visual','heard','judgement'):
            s=window[k]
            _need(isinstance(s,str) and s.strip() and not any(x in s for x in ('未核实','未实听','未实看','无法读取','无法听到','无法确认是否有声音','未能听到','未完成审片')),'缺少真实的画面、声音或对应判断')
        pictures=[];audio=[];frames=0
        for x in window['receipts']:
            left,right=x['start'],x['end']
            _need(_number(left) and _number(right) and 0<=left<right<=length+.05,'工具时间窗无效')
            right=min(right,length)
            count+=1
            _need(type(x['frames']) is int and x['frames']>=0 and type(x['audio']) is bool,'媒体回执不合法')
            if x['frames']:
                pictures.append((left,right));frames+=x['frames']
                if x.get('fps',0)>=8 and x['frames']>=min(4,max(1,int(length*6))):
                    dense.append((a+left,a+right))
            if x['audio']:audio.append((left,right))
        _need(frames>=min(8,max(1,int(length*2))),'实际画面样本不足')
        cover(pictures,0,length)
        if sound:cover(audio,0,length)
    _need(count==r['windows'],'读取次数与回执不符')
    cover(spans,start,end)
    for t in cuts or []:
        _need(_number(t),'剪口时码无效')
        if start<t<end:
            _need(any(a<=max(start,t-.10)+.002 and b>=min(end,t+.10)-.002 for a,b in dense),'缺少剪口前后加密查看')
    if stage!='source':
        proof=_load(Path(folder)/'six/result.json')
        _need(r.get('six')==six.fingerprint(proof),'六项检查缺失或记录已更改')
        six.audit_record(_api(),folder,stage,Path(path),r,proof)
        _need(sorted(set(cuts or []))==proof['rounds'][-1]['project']['cuts'],'工程剪口已改变')
    return detail

def _marker(folder,stage):
    _need(stage in ('source','final','delivery','review','publish','draft','output'),'未识别的检查阶段')
    return Path(folder)/('ll-av-'+stage+'.json')

def accept(path,folder,report,stage='final',*,allow_silent=False,start=0,seconds=None,cuts=None):
    """只接收可信服务进程保存在工作目录的回执。不可把 HTTP 请求体当成 report。"""
    marker=_marker(folder,stage)
    reader.write(marker,{'approved':False})
    try:
        _validate(path,folder,report,stage,allow_silent,start,seconds,cuts)
        current=_load(Path(folder)/'视频理解.json')
        _need(current==report,'本轮审片结果已变更')
        reader.write(marker,dict(version=1,approved=True,record=report['record'],sha256=report['sha256'],
                                  stage=stage,start=start,seconds=seconds,cuts=cuts or [],allow_silent=allow_silent is True))
        return report
    except (OSError,TypeError,KeyError,IndexError,AttributeError) as e:
        raise ValueError('缺少可核实的视听证据，保留为未审稿') from e

def verified(path,folder,stage='final',*,start=0,seconds=None,cuts=None):
    try:
        m=_load(_marker(folder,stage))
        if m.get('approved') is not True or m['stage']!=stage:return False
        if stage!='source' and cuts is not None:
            if not all(_number(v) for v in cuts):return False
            cuts=sorted(set(round(t,6) for t in cuts))
        if m['start']!=start or m['seconds']!=seconds or (cuts is not None and list(cuts)!=m['cuts']):return False
        r=_load(Path(folder)/'视频理解.json')
        if r['record']!=m['record'] or r['sha256']!=m['sha256']:return False
        _validate(path,folder,r,stage,m['allow_silent'],start,seconds,m['cuts'])
        return True
    except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError,OverflowError):
        return False

def run(path,folder,stage='final',consent=False,cuts=None,allow_silent=False,check=None,start=0,seconds=None,project=None,repair_to=None,before_window=None,after_window=None):
    marker=_marker(folder,stage)
    reader.write(marker,{'approved':False})
    _need(consent is True,'未授权本次代理交给视听工具。仅可保留未审草稿，不能通过验收')
    duration,sound=probe(path)
    _need(sound or allow_silent is True,'无音轨且未明确指定无声作品')
    _need(_number(start) and 0<=start<duration and (seconds is None or _number(seconds) and seconds>0),'无效范围')
    _need(stage=='source' or (start==0 and (seconds is None or seconds>=duration)),'终审不可只审片段')
    cuts=list(cuts or [])
    _need(all(_number(t) for t in cuts),'无效剪口')
    if stage!='source':
        _need(seconds is None or abs(duration-seconds)<.0001,'终审请提交完整视频')
        r=six.execute(_api(),path,folder,stage,project,cuts,allow_silent,check,repair_to,before_window,after_window)
        path=Path(r.get('repaired',path))
        cuts=_load(Path(folder)/'six/result.json')['rounds'][-1]['project']['cuts']
        return accept(path,folder,r,stage,allow_silent=allow_silent,cuts=cuts)
    r=reader.inspect_video(Path(path).resolve(),folder,stage=stage,enabled=True,check=check,cuts=cuts,start=start,seconds=seconds,before_window=before_window,after_window=after_window)
    return accept(path,folder,r,stage,allow_silent=allow_silent,start=start,seconds=seconds,cuts=cuts)

def require_output(path,stage='final',cuts=None,allow_silent=False):
    """原有制作和发布工具的出口。只有指定本次文件的明确授权才自动调用。"""
    import os
    path=Path(path).absolute()
    folder=path.with_name(path.name+'.av')/stage
    if verified(path,folder,stage,cuts=cuts):
        return
    if stage!='publish' and os.environ.get('LL_AV_AUTHORIZED_FILE')==str(path):
        config=os.environ.get('LL_AV_PROJECT')
        _need(stage=='source' or config,'请用 LL_AV_PROJECT 明确指定本次获准的独立轨和工程清单')
        run(path,folder,stage,True,cuts,allow_silent,project=config)
        return
    extra=''.join(f' --cut {t}' for t in (cuts or []))+(' --silent-requested' if allow_silent else '')
    raise ValueError(f'仅保留为未审稿。请在获准后运行 python3 -B scripts/ll_av_gate.py "{path}" --stage {stage} --out "{folder}" --authorize-proxy{extra}{"" if stage=="source" else " --project 工程清单.json"}，完成核验后重试。')

def deliver(path,folder,out,cuts=None):
    import shutil, tempfile, os
    path,folder,out=map(Path,(path,folder,out))
    _need(verified(path,folder,'final',cuts=cuts),'只有本版终审合格的实际文件才可交付')
    _need(out.suffix.lower()==path.suffix.lower(),'请保留实际文件格式')
    _need(not out.exists() and not out.is_symlink(),'请使用新的交付位置')
    with tempfile.TemporaryDirectory(dir=out.parent) as d:
        tmp=Path(d)/'checked'
        shutil.copyfile(path,tmp)
        _need(verified(tmp,folder,'final',cuts=cuts),'复制期间发生换版，停止交付')
        six.install_copy(tmp,out)

def main():
    p=argparse.ArgumentParser(allow_abbrev=False,description="真实视听检查。仅 --authorize-proxy 才传本次代理。失败时不通过。")
    p.add_argument('file',type=Path)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--stage',choices=['source','final','publish'],default='final')
    p.add_argument('--cut',type=float,action='append',default=[])
    p.add_argument('--start',type=float,default=0)
    p.add_argument('--seconds',type=float)
    p.add_argument('--authorize-proxy',action='store_true')
    p.add_argument('--silent-requested',action='store_true')
    p.add_argument('--verify-only',action='store_true')
    p.add_argument('--project',type=Path,help='含本版制作目标、选镜、轨道、区域与剪口的可信工程 JSON')
    p.add_argument('--repair-to',type=Path,help='仅对可修正的问题另存一份返修稿，复审通过前不可交付')
    p.add_argument('--deliver',type=Path,help='整片验收成功后复制到新的交付文件，不覆盖旧版')
    a=p.parse_args()
    if a.verify_only and (a.repair_to or a.authorize_proxy):p.error('只读复验不能发起制作或上传')
    if a.repair_to and a.stage!='final':p.error('仅成片验收阶段可以生成返修稿')
    if a.deliver and a.stage!='final':p.error('原片观察和发布准备不能替代终审')
    try:
        if a.verify_only:
            _need(verified(a.file,a.out,a.stage,start=a.start,seconds=a.seconds,cuts=a.cut or None),'没有与当前文件相符的完整视听结果')
            if a.project and a.stage!='source':
                x=_load(a.out/'six/result.json')['rounds'][-1]
                _need(six.fingerprint(six.prepare(_api(),a.file,a.project,a.cut,a.silent_requested))==x['cfgHash'],'工程或分轨已改变')
        else:
            r=run(a.file,a.out,a.stage,a.authorize_proxy,a.cut,a.silent_requested,start=a.start,seconds=a.seconds,project=a.project,repair_to=a.repair_to)
            a.file=Path(r.get('repaired',a.file))
        if a.deliver:deliver(a.file,a.out,a.deliver,a.cut or None)
        if a.stage=='source':
            print('已观察原片，需核对记录中的问题和可用区间。不能替代成片验收。')
            return 0
        print('视听检查通过。画面按时间窗采样，不能据此声称逐帧复看或已获发布授权。')
    except (OSError,ValueError) as e:
        print('未通过：'+str(e)[:240],file=sys.stderr)
        return 2
    return 0
if __name__=='__main__':sys.exit(main())
