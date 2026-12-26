import sys,unittest,tempfile,time
from types import SimpleNamespace as Item
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins.v3"))
from javorganizer import JavOrganizer
from javorganizer.cloud115 import Cloud115Watcher

class TestCleanup(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=Path(tmp.name)/"watch.db"
        self.p=JavOrganizer.__new__(JavOrganizer)
        self.p._enabled=True
        self.p._config={"cloud115_watch_dirs":"/in"}
        self.p._last_115_full_scan=100
        self.p._detect_115_risk_cooldown=lambda oper:0
        self.tree={}
        self.root=self.add(None,"in")
        self.group=self.add(self.root,"ltx")
        self.video=self.add(self.group,"ABC-123")
        self.meta=self.add(self.video,"extrafanart")
        self.add(self.meta,"1.jpg","file")
        self.add(self.video,"ABC-123.nfo","file")
        self.deleted=[]
        self.restart()
        sleep=patch("javorganizer.time.sleep")
        sleep.start()
        self.addCleanup(sleep.stop)
    def add(self,parent,name,kind="dir"):
        item=Item(name=name,type=kind,path=(parent.path if parent else "/")+name+("/" if kind=="dir" else ""),
                  fileid=str(len(self.tree)+1),parent=parent,size=100*1024*1024)
        self.tree[item.fileid]=[]
        if parent:self.tree[parent.fileid].append(item)
        return item
    def restart(self):
        self.w=self.p._watcher=Cloud115Watcher(self.db)
        self.w.configure_cleanup(True,True,["/in","/in/ltx"])
    def get_item(self,f):return self.root
    def list_files(self,f,recursion=False):return list(self.tree[f.fileid])
    def delete(self,item):
        self.tree[item.parent.fileid].remove(item)
        self.deleted.append(item.name)
        return True
    def scan(self):
        return self.w.scan_watch_dirs(self,["/in"],["skip"])
    def sweep(self):
        self.p._sweep_115_residue(self,self,self.w.last_cleanable_dirs,set(),dict(cleaned_dirs=[]),True)
    def test_bottom_up(self):
        self.scan();self.sweep()
        self.assertEqual(self.deleted,["extrafanart","ABC-123"])
        self.scan();self.sweep()
        self.assertEqual(self.tree[self.root.fileid],[self.group])
    def test_new_video(self):
        self.scan();self.add(self.meta,"sample.mp4","file").size=40
        self.sweep()
        self.assertFalse(self.deleted)
    def test_arriving_folder(self):
        self.scan();self.add(self.meta,"new")
        self.sweep()
        self.assertFalse(self.deleted)
    def test_unreadable(self):
        self.scan()
        with patch.object(self,"list_files",return_value=None):self.sweep()
        self.assertFalse(self.deleted)
        self.assertEqual(self.p._last_115_full_scan,0)
    def test_blocked_or_unknown(self):
        self.add(self.meta,"archive.rar","file")
        self.add(self.group,"skip")
        self.scan();self.sweep()
        self.assertFalse(self.deleted)
    def test_failure_retry(self):
        self.scan()
        with patch.object(self,"delete",return_value=False) as delete:
            self.sweep();self.assertEqual(delete.call_count,1)
        self.restart();self.scan();self.sweep()
        self.assertEqual(self.deleted,["extrafanart","ABC-123"])
    def test_sweep_cap(self):
        for i in range(26):self.add(self.group,"Folder"+str(i))
        self.scan();self.sweep()
        self.assertEqual(len(self.deleted),20)
        self.restart();self.scan();self.sweep()
        self.assertEqual(len(self.deleted),28)
    def test_processed_video(self):
        movie=self.add(self.video,"ABC-123.mp4","file")
        self.assertEqual(len(self.scan()),1)
        self.tree[self.video.fileid].remove(movie)
        self.sweep()
        self.assertEqual(self.deleted,["extrafanart","ABC-123"])
    def test_stale_cache(self):
        self.w._save_persisted_skip_cache({"u115:"+self.video.fileid:time.time()})
        self.scan();self.sweep()
        self.assertEqual(self.deleted,["extrafanart","ABC-123"])
    def test_cooldown(self):
        self.scan();self.w.extend_risk_cooldown(200)
        self.sweep();self.assertFalse(self.deleted)
    def test_new_artwork_during_cleanup(self):
        self.scan();self.add(self.meta,"just-arrived.jpg","file")
        self.sweep()
        self.assertFalse(self.deleted)
    def test_nested_art(self):
        self.tree[self.group.fileid].remove(self.video)
        other=self.add(self.group,"set")
        self.video.parent=other
        self.video.path=other.path+"ABC-123/"
        self.meta.path=self.video.path+"extrafanart/"
        self.tree[other.fileid].append(self.video)
        self.scan();self.sweep()
        self.assertEqual(self.deleted,["extrafanart","ABC-123","set"])

