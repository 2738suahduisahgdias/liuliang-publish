#!/usr/bin/env python3
"""本地核对单平台定稿或打包。全程离线，只读输入，不执行发布。"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

PLATFORMS = {'douyin':'抖音', 'xhs':'小红书', 'channels':'视频号'}
SIZES = {'16:9':(1920,1080), '9:16':(1080,1920), '3:4':(1080,1440),
         '4:3':(1440,1080), '1:1':(1080,1080)}
HANDOFF = '00-发布说明.md'


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(stream):
    sha = hashlib.sha256()
    for block in iter(lambda: stream.read(2**20), b''):
        sha.update(block)
    return sha.hexdigest()


def file_hash(path):
    with path.open('rb') as f:
        return digest(f)


def command(*args):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    require(not p.returncode, p.stderr.strip()[:500] or '媒体检查失败')
    return p.stdout


def probe(f):
    return json.loads(command('ffprobe','-v','error','-protocol_whitelist','file',
        '-show_entries','format=duration,bit_rate,format_name:stream=index,codec_type,codec_name,width,height,avg_frame_rate,bit_rate,sample_rate,channels,duration:stream_disposition=attached_pic:stream_side_data=rotation',
        '-of','json',str(f)))


def decode(path, primary):
    command('ffmpeg','-nostdin','-v','error','-xerror','-threads','3','-protocol_whitelist','file',
            '-i',str(path),'-map','0:'+str(primary),'-map','0:a?','-f','null','-')


def single_track(info):
    tracks = [t for t in info['streams'] if t['codec_type']=='video' and
              not t.get('disposition',{}).get('attached_pic')]
    require(len(tracks)==1,'需要一条明确的视频画面轨或单张图片')
    v = tracks[0]
    w,h = v['width'],v['height']
    for e in v.get('side_data_list',[]):
        if int(e.get('rotation',0))%180==90:
            w,h = h,w
    return v,w,h


def prepare(path, full):
    plan = json.loads(path.read_text(encoding='utf-8-sig'))
    platform = PLATFORMS[plan['platform']]
    def src(value):
        require(isinstance(value,str) and value.strip(),'文件路径为空')
        file = (path.parent/value).resolve(strict=True)
        require(file.is_file() and file.stat().st_size>0,'文件无效 '+str(file))
        return file
    video, copy = src(plan['video']), src(plan['copy'])
    title, tags = plan['title'], plan['tags']
    require(isinstance(title,str) and title.strip() and len(title.splitlines())==1,'标题需为一行定稿')
    require(copy.suffix.lower()=='.txt','请指定该平台的定稿 TXT')
    txt = copy.read_text(encoding='utf-8-sig')
    lines = txt.splitlines()
    require(lines and lines[0]==title,'标题与定稿 TXT 首行逐字不一致')
    require(isinstance(tags,list) and all(isinstance(t,str) and re.fullmatch(r'#[^#\s]+',t) for t in tags),'话题应为带 # 的独立字符串列表')
    actual = [t for line in lines[1:] for t in re.findall(r'#[^\s#]+',line)]
    require(actual==tags and len(set(tags))==len(tags),'话题、顺序或重复项与定稿要求不符，实际为 '+str(actual))
    require(not re.search(r'GTP[- ]?\d',txt,re.I) or plan.get('literal_gtp') is True,
            '文案疑似 GTP 型号拼写，请与定稿核对，若确为原意再显式保留')
    if 'copy_sha256' in plan:
        require(file_hash(copy)==plan['copy_sha256'].lower(),'定稿 TXT 与已确认版本不一致')
    files, checks, cover_info = {}, {}, []
    def add(name, f):
        require(name not in files, '重名文件')
        files[name] = f
        checks[name] = file_hash(f)
    add(platform+'-发布文案.txt',copy)
    covers = plan['covers']
    scope = plan.get('scope','full')
    require(scope in ('platform','full'),'scope 应为 platform 或 full')
    profiles = {'xhs':['3:4'],'douyin':['4:3','3:4','9:16'],'channels':list(SIZES)}
    expected = plan.get('required_ratios',profiles[plan['platform']] if scope=='platform' else list(SIZES))
    require('scope' not in plan or 'required_ratios' not in plan,'指定自选比例时请勿同时设 scope')
    require(isinstance(expected,list) and expected and set(expected)<=set(SIZES)
            and len(set(expected))==len(expected),'封面规格列表无效')
    require(isinstance(covers,dict) and set(covers)<=set(SIZES),'封面键使用 16:9 等比例')
    missing = [r for r in expected if r not in covers]
    require(not missing,'缺少封面 '+', '.join(missing))
    require(scope=="platform" or set(covers)==set(expected),"清单含未选用的额外封面，请核对本次交付范围")
    # 对所有提供的封面都核实像素、编码和可解码性。
    for ratio, size in SIZES.items():
        if ratio not in covers:
            continue
        f = src(covers[ratio])
        v,w,h = single_track(probe(f))
        require((w,h)==size, f'{ratio} 封面实际 {w}×{h}，应为 {size[0]}×{size[1]}')
        ext = {'mjpeg':'.jpg','png':'.png','webp':'.webp'}.get(v['codec_name'])
        require(ext and f.suffix.lower() in ([ext,'.jpeg'] if ext=='.jpg' else [ext]),'图片文件内容与后缀不符 '+str(f))
        decode(f,v['index'])
        name = f"{platform}-封面-{ratio.replace(':','比')}-{w}x{h}{ext}"
        if ratio not in expected:
            continue
        add(name,f)
        cover_info.append(name)
    cover_hashes = plan.get('cover_sha256')
    if cover_hashes is not None:
        require(isinstance(cover_hashes,dict) and set(cover_hashes)==set(covers),'需为本次每个比例指定已确认的封面校验值')
        for ratio in covers:
            require(file_hash(src(covers[ratio]))==cover_hashes[ratio].lower(),ratio+' 封面与已确认版不一致')
    meta = probe(video)
    v,w,h = single_track(meta)
    fmt = meta['format']
    length = float(fmt.get('duration') or v.get('duration',0))
    require(math.isfinite(length) and length>0,'成片时长无效')
    require('image2' not in fmt['format_name'] and not fmt['format_name'].endswith('_pipe'),'输入不是成片')
    quality = plan.get('quality','4k')
    require(quality in ('4k','source'),'quality 仅可用 4k 或 source')
    if quality=='4k':
        require(max(w,h)>=3840 and min(w,h)>=2160, f'实测 {w}×{h} 低于指定 4K')
    tracks = [a for a in meta['streams'] if a['codec_type']=='audio']
    require(tracks or plan.get('silent') is True,'缺少音轨，若定稿确为无声视频请标记 silent')
    if 'duration' in plan:
        require(abs(length-float(plan['duration']))<=0.1,'实际时长与定稿相差超过 0.1 秒')
    require(re.fullmatch(r'\.[a-z0-9]{2,6}',video.suffix.lower()),'视频后缀无效')
    vname = f'{platform}-成片-{w}x{h}'+video.suffix.lower()
    add(vname,video)
    if 'sha256' in plan:
        require(checks[vname]==plan['sha256'].lower(),'成片 SHA-256 与确认版不符')
    if full:
        decode(video,v['index'])
    receipt = {'平台':platform,'标题':title,'话题':tags,'画面':[w,h],'编码':v['codec_name'],
        '时长秒':length,'帧率':v.get('avg_frame_rate'),'码率bps':v.get('bit_rate',fmt.get('bit_rate')),
        '音轨':tracks,'成片全量解码':full,'封面':cover_info,'SHA256':checks.copy(),
        '仍需人工或模型核实':'画面文字、音画、原生分辨率来源、授权及后台状态'}
    brief = [f'# {platform}发布交接','', '本包仅用于此平台。先核对用户指示、目标账号和后台同名作品。仅凭本包不得投稿。遇到待确认或可能已提交的情况先查清，避免重复。',
             '',f'成片《{vname}》为 {w} × {h}，时长 {length:.3f} 秒。',f'成片 SHA-256 为 {checks[vname]}。',
             f'标题为「{title}」。正文和话题仅用《{platform}-发布文案.txt》，首行为标题。保持原文和段落。']
    for key, label in [('short_title','短标题'),('hotspot','关联热点'),('instructions','本次交接要求')]:
        if key in plan:
            require(isinstance(plan[key],str) and plan[key].strip(),label+'为空')
            brief.append(label+'为「'+plan[key]+'」。')
    brief+=['','## 可用封面','']+['- '+e for e in cover_info]
    brief+=['','按现场槽位选择对应比例，核对裁剪预览。短标题放不下时不要擅改。话题和关联热点须分别确认。',
            '如实核查单条原创与 AI 标记、可见范围、发布时机及同步选项。提交后记录作品链接、时间、审核结果及播放器档位。无法核实的标明待查。']
    if 'scope' in plan or any(k in plan for k in ('timing','final_click','at')):
        timing = plan.get('timing','pending')
        click = plan.get('final_click','pending')
        require(timing in ('now','scheduled','pending') and click in ('agent','publisher','pending'),'发布选择无效')
        require(('at' in plan)==(timing=='scheduled'),'仅定时需提供含时区的 at')
        if timing=='scheduled':
            from datetime import datetime
            at = datetime.fromisoformat(plan['at'].replace('Z','+00:00'))
            require(at.tzinfo is not None,'缺少定时时区')
        when = {'now':'现在','scheduled':plan.get('at'),'pending':'待确认'}[timing]
        who = {'agent':'受托助手','publisher':'发布者本人','pending':'待确认'}[click]
        brief += ['',f'计划发布时间为{when}，最终点击人为{who}。本包不代表已提交或授权。未确认的选项须询问发布者。由本人点击时停在提交前。',
                  {'douyin':'分开检查横竖双封、话题与热点绑定。','xhs':'检查信息流竖封、搜索话题与活动。','channels':'核对短标题、分享预览、竖封及同步范围。'}[plan['platform']]]
    files[HANDOFF] = ('\n'.join(brief)+'\n').encode()
    checks[HANDOFF] = hashlib.sha256(files[HANDOFF]).hexdigest()
    return files,checks,receipt


def verify(path, checks):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        require(len(names)==len(checks) and set(names)==set(checks),
                'ZIP 文件清单有差异，检查漏装、重名或额外文件')
        for name,sha in checks.items():
            with z.open(name) as f:
                require(digest(f)==sha,'包内文件与定稿不一致 '+name)


def bundle(out, files, checks):
    require(not out.exists(),'为保护原件，请使用新版本文件名')
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        part = Path(temp)/'verified.zip'
        with zipfile.ZipFile(part,'x',compression=zipfile.ZIP_STORED) as z:
            for name,data in files.items():
                if isinstance(data,bytes):
                    z.writestr(name,data)
                else:
                    z.write(data, name)
        verify(part,checks)
        # 独占创建，兼容不支持硬链接的外置盘。
        with out.open('xb') as dst, part.open('rb') as source:
            for block in iter(lambda: source.read(2**20),b''):
                dst.write(block)
        verify(out,checks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan',type=Path,help='单平台 UTF-8 JSON 清单，素材相对路径按清单目录解析')
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--pack',type=Path,metavar='ZIP',help='生成新交接包并核验')
    action.add_argument('--verify',type=Path,metavar='ZIP',help='复核本工具生成的包')
    parser.add_argument('--covers-only',action='store_true',help='ZIP 仅含该平台各尺寸封面')
    parser.add_argument('--full-decode',action='store_true',help='用 ffmpeg 从头到尾解码成片')
    a = parser.parse_args()
    files,checks,report = prepare(a.plan.resolve(strict=True),a.full_decode)
    out = a.pack or a.verify
    if a.covers_only:
        require(out,'--covers-only 须与 --pack 或 --verify 同用')
        files = {k:files[k] for k in report['封面']}
        checks = {k:checks[k] for k in files}
    if out:
        require(out.suffix.lower()=='.zip','请使用 .zip 文件名')
        if a.pack:
            bundle(out,files,checks)
        else:
            verify(out,checks)
        report['已核验ZIP'] = str(out.absolute())
        report['包内文件数'] = len(files)
        report['包内清单'] = list(files)
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, AttributeError, RuntimeError, zipfile.BadZipFile) as exc:
        sys.exit(f'未通过本地检查，暂停该平台提交。{exc}')
