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
        '-show_entries','format=duration,bit_rate,format_name:stream=index,codec_type,codec_name,width,height,avg_frame_rate,field_order,bit_rate,sample_rate,channels,duration:stream_disposition=attached_pic:stream_side_data=rotation',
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


def video_check(meta):
    track,w,h = single_track(meta)
    fmt = meta['format']
    length = float(fmt.get('duration') or track.get('duration',0))
    require(math.isfinite(length) and length>0,'成片时长无效')
    require('image2' not in fmt['format_name'] and not fmt['format_name'].endswith('_pipe'),'输入不是成片')
    require(w>0 and h>0,'视频尺寸无效')
    order = track.get('field_order','unknown')
    short = min(w,h)
    if short < 1080:
        result = '低于 1080p，上传前提示发布者'
    elif order in ('tt','bb','tb','bt'):
        result = '像素达标但标记为隔行，不能认定为 1080p'
    elif order != 'progressive':
        result = '像素达标，逐行扫描未核实'
    else:
        result = '达到 1080p 或以上'
    return {'画面':[w,h],'短边像素':short,'扫描方式':order,'1080p检测':result,
            '帧率':track.get('avg_frame_rate'),'码率bps':track.get('bit_rate',fmt.get('bit_rate')),
            '时长秒':length,'编码':track.get('codec_name')}


def read_copy(path):
    if path.suffix.lower() == '.docx':
        from xml.etree import ElementTree as ET
        with zipfile.ZipFile(path) as doc:
            try:
                root = ET.fromstring(doc.read('word/document.xml'))
            except (KeyError, ET.ParseError) as exc:
                raise ValueError('无法读取 Word 正文') from exc
        return '\n'.join(
            ''.join(t.text or '' for t in p.findall('.//{*}t'))
            for p in root.findall('.//{*}p'))
    require(path.suffix.lower() in ('.txt','.md','.markdown','.html','.htm'),
            '请使用 UTF-8 文本、Markdown、HTML 或 Word DOCX')
    return path.read_text(encoding='utf-8-sig')


def prepare_mp(root, plan, full):
    """只处理显式指定的公众号定稿，不带入后台设置或本地凭据。"""
    from urllib.parse import urlsplit
    allowed = {'platform','kind','title','author','summary','original_url',
               'body','cover','images','video'}
    require(not set(plan)-allowed, '公众号清单包含未知字段，请核对公众号分册')
    require(plan['kind'] in ('article','video'), '稿件类型须为 article 或 video')
    for key in ('title','author','summary','original_url'):
        if key in plan or key == 'title':
            require(isinstance(plan[key],str) and plan[key].strip(), key+' 不能为空')
    if 'original_url' in plan:
        url = urlsplit(plan['original_url'])
        require(url.scheme in ('http','https') and url.hostname and url.username is None,
                '请核实原文链接')
    require('body' in plan if plan['kind']=='article' else 'video' in plan,
            '图文须有正文，视频稿须有视频')
    images = plan.get('images',[])
    require(isinstance(images,list), 'images 须为有序列表')
    files, covers, media = {}, {}, {}
    hd = {}
    manifest = '公众号清单.json'
    def add(name, role):
        require(isinstance(name,str) and name and '\\' not in name,'请使用相对路径')
        rel = Path(name)
        require(not rel.is_absolute() and str(rel)==name and
                all(not part.startswith('.') for part in rel.parts) and name!=manifest,
                '素材须位于清单目录内且不能是隐藏文件或清单本身')
        f = (root/rel).resolve(strict=True)
        require(root in f.parents and f.is_file() and f.stat().st_size, '无效素材 '+name)
        ext = f.suffix.lower()
        if role=='body':
            require(read_copy(f).strip(), '正文为空')
        else:
            video = role=='video'
            require(ext in (('.mp4','.mov','.m4v','.mkv','.webm') if video else
                            ('.jpg','.jpeg','.png','.webp','.gif')), '请核对媒体格式 '+name)
            info = probe(f)
            track,w,h = single_track(info)
            require(w>0 and h>0,'媒体尺寸异常')
            media[name] = [w,h]
            if video:
                hd.update(video_check(info))
            if full or not video:
                decode(f,track['index'])
        files[name] = f
        if role=='cover':
            covers[name] = media[name]
    add(plan['cover'],'cover')
    for role in ('body','video'):
        if role in plan:
            add(plan[role],role)
    for name in images:
        add(name,'image')
    checks = {name:file_hash(f) for name,f in files.items()}
    data = json.dumps({'稿件':plan,'SHA256':checks,**hd},ensure_ascii=False,indent=2).encode()
    files[manifest] = data
    checks[manifest] = hashlib.sha256(data).hexdigest()
    return files, checks, {**hd,'平台':'微信公众号','类型':plan['kind'],'标题':plan['title'],
                            '封面':covers,'媒体尺寸':media,'状态':'仅本地核验，未提交'}


def prepare(path, full):
    plan = json.loads(path.read_text(encoding='utf-8-sig'))
    if plan['platform']=='wechat_mp':
        return prepare_mp(path.parent,plan,full)
    platform = PLATFORMS[plan['platform']]
    def src(value):
        require(isinstance(value,str) and value.strip(),'文件路径为空')
        file = (path.parent/value).resolve(strict=True)
        require(file.is_file() and file.stat().st_size>0,'文件无效 '+str(file))
        return file
    video, copy = src(plan['video']), src(plan['copy'])
    title = plan['title']
    require(isinstance(title,str) and title.strip(),'标题为空')
    txt = read_copy(copy)
    require(txt.strip(), '定稿文案为空')
    warnings = []
    actual = re.findall(r'(?<!\S)#[^\s#]+', txt)
    tags = plan.get('tags',actual)
    if not isinstance(tags,list) or tags!=actual or len(set(actual))!=len(actual):
        warnings.append('请对照原文核实话题与顺序，文件保持原样')
    if re.search(r'GTP[- ]?\d',txt,re.I) and plan.get('literal_gtp') is not True:
        warnings.append('疑似 GTP 拼写，请对照定稿，未自动更改')
    if 'copy_sha256' in plan:
        require(file_hash(copy)==plan['copy_sha256'].lower(),'定稿文案与已确认版本不一致')
    files, checks, cover_info = {}, {}, []
    def add(name, f):
        require(name not in files, '重名文件')
        files[name] = f
        checks[name] = file_hash(f)
    copy_name = platform+'-发布文案'+copy.suffix
    add(copy_name,copy)
    covers = plan.get('covers',{})
    scope = plan.get('scope','platform')
    require(scope in ('platform','full'),'scope 应为 platform 或 full')
    require(isinstance(covers,dict),'covers 应按比例列出')
    expected = plan.get('required_ratios',list(SIZES) if scope=='full' else list(covers))
    require(isinstance(expected,list) and len(set(expected))==len(expected),'封面规格列表无效')
    if scope=='full':
        require(set(SIZES)<=set(expected),'完整五图与指定比例不一致')
    for ratio in expected:
        require(re.fullmatch(r'[1-9][0-9]*:[1-9][0-9]*',ratio),'请用宽:高标注封面比例')
        require(ratio in covers,'缺少指定封面 '+ratio)
        f = src(covers[ratio])
        v,w,h = single_track(probe(f))
        rw,rh = map(int,ratio.split(':'))
        if abs(w*rh-h*rw)>max(rw,rh):
            warnings.append(f'{ratio} 封面实际 {w}×{h}，请核实预览裁切')
        ext = {'mjpeg':'.jpg','png':'.png','webp':'.webp'}.get(v['codec_name'])
        require(ext and f.suffix.lower() in ([ext,'.jpeg'] if ext=='.jpg' else [ext]),'图片文件内容与后缀不符 '+str(f))
        decode(f,v['index'])
        name = f"{platform}-封面-{ratio.replace(':','比')}-{w}x{h}{ext}"
        add(name,f)
        cover_info.append(name)
    cover_hashes = plan.get('cover_sha256')
    if cover_hashes is not None:
        require(isinstance(cover_hashes,dict) and set(cover_hashes)==set(covers),'需为本次每个比例指定已确认的封面校验值')
        for ratio in covers:
            require(file_hash(src(covers[ratio]))==cover_hashes[ratio].lower(),ratio+' 封面与已确认版不一致')
    meta = probe(video)
    v,w,h = single_track(meta)
    hd = video_check(meta)
    length = hd['时长秒']
    if not hd['1080p检测'].startswith('达到'):
        warnings.append(hd['1080p检测'])
    quality = plan.get('quality','source')
    require(quality in ('4k','source'),'quality 仅可用 4k 或 source')
    if quality=='4k':
        require(max(w,h)>=3840 and min(w,h)>=2160, f'实测 {w}×{h} 低于指定 4K')
    tracks = [a for a in meta['streams'] if a['codec_type']=='audio']
    if not tracks and not plan.get('silent'):
        warnings.append('未检测到音轨，请核对是否为无声定稿')
    if 'duration' in plan:
        if abs(length-float(plan['duration']))>0.1:
            warnings.append('实际时长与定稿相差超过 0.1 秒，请核对版本')
    require(re.fullmatch(r'\.[a-z0-9]{2,6}',video.suffix.lower()),'视频后缀无效')
    vname = f'{platform}-成片-{w}x{h}'+video.suffix.lower()
    add(vname,video)
    if 'sha256' in plan:
        require(checks[vname]==plan['sha256'].lower(),'成片 SHA-256 与确认版不符')
    if full:
        decode(video,v['index'])
    receipt = {**hd,'平台':platform,'标题':title,'话题':tags,
        '音轨':tracks,'提醒':warnings,'成片全量解码':full,'封面':cover_info,'SHA256':checks.copy(),
        '仍需人工或模型核实':'画面文字、音画、原生分辨率来源、授权及后台状态'}
    brief = [f'# {platform}发布交接','', '本包仅用于此平台。先核对用户指示、目标账号和后台同名作品。仅凭本包不得投稿。遇到待确认或可能已提交的情况先查清，避免重复。',
             '',f'成片《{vname}》为 {w} × {h}，时长 {length:.3f} 秒。',f"发布前检测结果为{hd['1080p检测']}。仅核对文件规格，原始素材与在线画质另查。",f'成片 SHA-256 为 {checks[vname]}。',
             f'标题为「{title}」。正文和话题仅用《{copy_name}》，避免重复标题。保持原文和段落。']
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
    if warnings:
        brief += ['', '## 核对提醒'] + ['- '+note for note in warnings]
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
    parser.add_argument('--check-video',type=Path,help='只检测待上传视频的 1080p 规格，不需要清单')
    parser.add_argument('plan',nargs='?',type=Path,help='单平台 UTF-8 JSON 清单，素材相对路径按清单目录解析')
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--pack',type=Path,metavar='ZIP',help='生成新交接包并核验')
    action.add_argument('--verify',type=Path,metavar='ZIP',help='复核本工具生成的包')
    parser.add_argument('--covers-only',action='store_true',help='ZIP 仅含该平台各尺寸封面')
    parser.add_argument('--full-decode',action='store_true',help='用 ffmpeg 从头到尾解码成片')
    a = parser.parse_args()
    if a.check_video:
        if a.plan or a.pack or a.verify or a.covers_only:
            parser.error('--check-video 单独使用，可附加 --full-decode')
        video = a.check_video.resolve(strict=True)
        meta = probe(video)
        report = video_check(meta)
        if a.full_decode:
            decode(video,single_track(meta)[0]['index'])
        print(json.dumps({'文件':str(video),**report},ensure_ascii=False,indent=2))
        return
    if not a.plan:
        parser.error('请指定清单或 --check-video 视频文件')
    files,checks,report = prepare(a.plan.resolve(strict=True),a.full_decode)
    out = a.pack or a.verify
    if a.covers_only:
        require(out,'--covers-only 须与 --pack 或 --verify 同用')
        require(report['封面'],'未指定要单独打包的封面')
        files = {k:files[k] for k in report['封面']}
        checks = {k:checks[k] for k in files}
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0,str(_Path(__file__).resolve().parent))
    from ll_av_gate import require_output
    if not a.covers_only:
        for name,item in files.items():
            if isinstance(item,Path) and ('-成片-' in name or item.suffix.lower() in ('.mp4','.mov','.m4v','.mkv','.webm')):
                require_output(item,stage='publish')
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
        sys.exit(f'本地检查未完成，请核对具体原因。{exc}')
