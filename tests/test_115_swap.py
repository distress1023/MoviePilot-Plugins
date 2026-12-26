import unittest,sys
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins.v3"))
from javorganizer import JavOrganizer
class TestSwap(unittest.TestCase):
 def setUp(self):
  self.folder=SimpleNamespace(path='/lib/',fileid='10')
  self.src=SimpleNamespace(name='ABC-123.mp4',path='/recv/ABC-123.mp4',fileid='2',type='file',parent_fileid='30',size=456)
  self.old=SimpleNamespace(name='ABC-123.mp4',path='/lib/ABC-123.mp4',fileid='1',type='file',parent_fileid='10',size=123)
  self.items=[self.old]
  self.dest=self.old.name
  self.deleted=[]
  self.fail_move=False
 def list_files(self,*a,**kw):return list(self.items)
 def rename(self,x,n):x.name=n;x.path='/lib/'+n;return True
 def move(self,x,path,n):
  if self.fail_move:return False
  self.items.append(SimpleNamespace(name=n,path='/lib/'+n,fileid=x.fileid,size=x.size,type='file'))
  return True
 def delete(self,x):self.deleted.append(x.fileid);self.items.remove(x);return True
 def stage(self):
  with patch('javorganizer.time.sleep'):
   return JavOrganizer._stage_115_replacement(self,self,self.src,self.old,self.folder,self.dest)
 def test_success(self):
  new,saved=self.stage()
  self.assertEqual(self.deleted,[])
  self.assertTrue(saved.name.endswith(".mp4"))
  JavOrganizer._finish_115_replacement(self,self,self.folder,saved,self.src,new.path)
  self.assertEqual(self.deleted,['1'])
  self.assertEqual(self.items,[new])
 def test_failure(self):
  self.fail_move=True
  with self.assertRaises(RuntimeError):self.stage()
  self.assertEqual(self.old.name,self.dest)
  self.assertFalse(self.deleted)
 def test_wrong_id(self):
  new,saved=self.stage()
  new.fileid='3'
  with self.assertRaises(RuntimeError):JavOrganizer._finish_115_replacement(self,self,self.folder,saved,self.src,new.path)
  self.assertFalse(self.deleted)
 def test_wrong_size(self):
  new,saved=self.stage()
  new.size=1
  with self.assertRaises(RuntimeError):JavOrganizer._finish_115_replacement(self,self,self.folder,saved,self.src,new.path)
  self.assertFalse(self.deleted)
 def test_self(self):
  self.old.fileid=self.src.fileid
  with self.assertRaises(ValueError): self.stage()
  self.assertFalse(self.deleted)
 def test_deferred_cleanup(self):
  import json
  from unittest.mock import Mock
  new,saved=self.stage()
  plugin=JavOrganizer.__new__(JavOrganizer)
  plugin._watcher=Mock()
  plugin._watcher._get_state.return_value=json.dumps({'2':dict(folder='10',size=456,old='1',source=self.src.path,name=saved.name,final=new.path)})
  plugin._retry_115_replacements(self,self,'115网盘Plus')
  self.assertEqual(self.deleted,['1'])
  plugin._watcher.mark_processed.assert_called_once_with('115网盘Plus:2',self.src.path,new.path,'done')
  plugin._watcher._set_state.assert_called_once_with('pending_replacements:115网盘Plus','{}')
