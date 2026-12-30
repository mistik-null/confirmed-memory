# SPDX-License-Identifier: Apache-2.0
"""Tests run the script as an agent would. They use a temporary project and home folder."""
import concurrent.futures as cf
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

S = str(Path(__file__).resolve().parent.parent / "scripts" / "memory.py")


class MemoryScript(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home=Path(t.name).resolve()
        self.p=self.home/"proj"
        (self.p/".git").mkdir(parents=True)
        (self.p/"src").mkdir()

    def r(self,*a,cwd=None):
        x=subprocess.run([sys.executable,S,*a],cwd=cwd or self.p,env={**os.environ,"HOME":str(self.home)},capture_output=True,text=True)
        return x.returncode,(x.stdout+x.stderr).strip()

    def test_flow(self):
        self.assertEqual(self.r("recall","x")[1],"No confirmed memory for x.")
        self.assertFalse((self.p/".confirmed-memory").exists())
        self.assertEqual(self.r("remember","Editor","Vim")[0],0)
        self.assertEqual(self.r("remember","editor","Kate")[0],2)
        self.assertEqual(self.r("recall","editor",cwd=self.p/"src")[1],"Editor = Vim (project)")
        self.assertEqual(self.r("correct","editor","Kate")[0],0)
        self.assertEqual(self.r("list")[1],"editor = Kate (project)")
        self.assertEqual(self.r("forget","editor")[0],0)
        self.assertEqual(self.r("list")[1],"No confirmed memories yet.")
        self.assertEqual(self.r("correct","editor","Vim")[0],2)
        h=self.r("history","editor")[1]
        self.assertNotIn("Vim",h)
        self.assertEqual(len(h.splitlines()),3)
        raw=(self.p/".confirmed-memory/memory.sqlite3").read_bytes()
        self.assertNotIn(b"Kate",raw)
        self.assertNotIn(b"Vim",raw)
        self.assertEqual((self.p/".confirmed-memory/.gitignore").read_text(),"*\n")

    def test_similar(self):
        self.r("remember","indent","2 spaces")
        for k in ("indentation","project indent","indents"):
            self.assertEqual(self.r("remember",k,"4")[0],2,k)
        self.assertEqual(self.r("remember","--new","project indent","4")[0],0)
        self.r("remember","test command","make test")
        self.assertEqual(self.r("remember","build command","make")[0],0)

    def test_secrets(self):
        for k,v in (("db password","hunter2"),("groq","gsk_"+"a"*30),("API key","abc"),("db","postgres://u:pw@host/x")):
            self.assertEqual(self.r("remember",k,v)[0],2,k)
        for k,v in (("sort key","created_at"),("task-runner","just"),("docs","https://a.b/c")):
            self.assertEqual(self.r("remember",k,v)[0],0,k)
        self.assertNotIn("gsk_",self.r("list")[1])

    def test_isolation(self):
        q=self.home/"other"
        q.mkdir()
        self.r("--user","remember","name","Αθηνά")
        self.r("remember","a","1")
        self.assertEqual(self.r("list",cwd=q)[1],"name = Αθηνά (all projects)")
        self.assertEqual(self.r("--user","list",cwd=q)[1],"name = Αθηνά (all projects)")
        self.assertEqual(json.loads(self.r("--json","list")[1])[0]["value"],"1")

    def test_scopes(self):
        self.r("--user","remember","indent","two")
        self.assertEqual(self.r("recall","indent")[1],"indent = two (all projects)")
        self.assertEqual(self.r("remember","indent","four")[0],0)
        self.assertEqual(self.r("recall","indent")[1],"indent = four (project)")
        self.r("forget","indent")
        self.assertEqual(self.r("recall","indent")[1],"indent = two (all projects)")
        self.assertEqual(self.r("--user","forget","indent")[0],0)
        self.assertEqual(self.r("list")[1],"No confirmed memories yet.")

    def test_parallel(self):
        with cf.ThreadPoolExecutor(8) as e:
            self.assertEqual({x[0] for x in e.map(lambda i:self.r("remember",f"topic{i}x",str(i)),range(24))},{0})
        self.assertEqual(len(self.r("list")[1].splitlines()),24)

    def test_clear(self):
        self.r("remember","a","1")
        self.assertEqual(self.r("clear")[0],2)
        self.assertEqual(self.r("clear","--yes")[0],0)
        self.assertEqual(self.r("list")[1],"No confirmed memories yet.")

    def test_corrupt(self):
        d=self.p/".confirmed-memory"
        d.mkdir()
        (d/"memory.sqlite3").write_text("not a database at all "*50)
        self.assertEqual(self.r("list")[0],3)


if __name__ == "__main__":
    unittest.main()
