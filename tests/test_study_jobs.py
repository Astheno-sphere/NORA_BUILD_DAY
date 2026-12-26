from tempfile import TemporaryDirectory
import unittest
from nbd.jobs import work, request


class Queue(unittest.TestCase):
    def test_scope_and_failure(self):
        with TemporaryDirectory() as folder:
            db = folder + "/jobs.sqlite"
            a = ("one","Alice","analyst")
            b = ("two","Bob","admin")
            data = {"model":"solar","params":{}}
            job = request(db,a,"submit",data)
            self.assertRaises(PermissionError,request,db,b,"status",job)
            self.assertRaises(PermissionError,request,db,("one","R","reader"),"submit",data)
            work(db,lambda p:"ok")
            self.assertEqual(request(db,a,"download",job)["packet"],"ok")
            job = request(db,a,"submit",data)
            work(db,lambda p:1/0)
            self.assertEqual(request(db,a,"status",job)["state"],"failed")
            job = request(db,a,"submit",data)
            request(db,a,"cancel",job)
            self.assertFalse(work(db,lambda p:"bad"))
