"""仅用临时素材、临时数据库测试，不访问发布平台。"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'


class PublishTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_gate_denies(self):
        (self.root/'draft.mp4').write_bytes(b'incomplete')
        self.command(sys.executable,SCRIPTS/'ledger.py','start','--account','demo','--video','draft.mp4',
                     '--log','draft.db','--platform','xhs','--timing','now','--final-click','agent',status=1)
        self.assertFalse((self.root/'draft.db').exists())

    def command(self, *args, status=0, isolate=False):
        if isolate:
            # Only stub the expensive AV service for the existing SQLite + archive unit tests.
            code=('import sys,runpy;from unittest.mock import patch;sys.argv=sys.argv[1:];'
                  'sys.path.insert(0,'+repr(str(SCRIPTS))+');'
                  'patch("ll_av_gate.require_output").start();runpy.run_path(sys.argv[0],run_name="__main__")')
            args=(args[0],'-B','-c',code,*args[1:])
        result = subprocess.run(args, cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, status, result.stderr + result.stdout)
        return result.stdout

    def test_repost(self):
        (self.root / 'a.mp4').write_bytes(b'local test')
        def ledger(action, *args, status=0):
            return self.command(sys.executable, SCRIPTS/'ledger.py', action,
                                '--log','test.db','--account','test','--video','a.mp4',
                                '--platform','xhs',*args,status=status,isolate=True)
        now = ['--timing','now','--final-click','agent']
        repost = ['--repost','这条现在由你重发']
        ledger('status',status=4)
        ledger('start','--timing','now','--final-click','publisher',status=2)
        ledger('start',*now)
        ledger('start',*now,*repost,status=3)
        ledger('record','--state','live','--evidence','test')
        ledger('start',*now,status=3)
        ledger('start',*now,*repost)
        ledger('start',*now,*repost,status=3)
        self.assertIn('第2次',ledger('status'))

    def test_hd(self):
        for name,size,passed in [('low','720x1280',False),('vertical','1080x1920',True),
                                 ('square','1080x1080',True)]:
            file=name+'.mp4'
            self.command('ffmpeg','-v','error','-f','lavfi','-i','color=s='+size,
                         '-frames:v','2',file)
            check=json.loads(self.command(sys.executable,SCRIPTS/'release.py','--check-video',file))
            self.assertEqual(check['1080p检测'].startswith('达到'),passed)
            self.assertEqual(check['短边像素'],int(size.split('x')[0]))

    def test_source(self):
        for name, size in [('a.mp4','1920x1080'),('c.png','600x800')]:
            self.command('ffmpeg','-v','error','-f','lavfi','-i','color=s='+size,
                         '-frames:v','1',name)
        plan = dict(platform='channels',video='a.mp4',covers={'3:4':'c.png'},
                    title='标题',duration=3,tags=['#乙','#甲'])
        def release(*args,status=0,isolate=True):
            (self.root/'p.json').write_text(json.dumps(plan))
            return self.command(sys.executable,SCRIPTS/'release.py','p.json',*args,status=status,isolate=isolate)
        for ext in ('md','txt','docx'):
            name='copy.'+ext
            plan['copy']=name
            doc=self.root/name
            text='正文 GTP-6 #甲 #乙'
            if ext=='docx':
                with zipfile.ZipFile(doc,'w') as z:
                    z.writestr('word/document.xml','<document><p><t>'+text+'</t></p></document>')
            else:
                doc.write_text(text,encoding='utf-8')
            out=ext+'.zip'
            release('--pack',out,status=1,isolate=False)
            self.assertFalse((self.root/out).exists())
            report=json.loads(release('--pack',out))
            self.assertEqual(report['画面'],[1920,1080])
            self.assertTrue(report['1080p检测'].startswith('达到'))
            self.assertEqual(len(report['提醒']),4)
            self.assertEqual(len(report['封面']),1)
            with zipfile.ZipFile(self.root/out) as z:
                self.assertEqual(z.read('视频号-发布文案.'+ext),doc.read_bytes())
            release('--verify',out)
        plan['quality']='4k'
        release(status=1)
        plan.pop('quality')
        plan['sha256']='0'*64
        release(status=1)
