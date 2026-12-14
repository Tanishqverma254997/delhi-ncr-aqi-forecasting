import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import requests

import network_recovery as net
import narrow_bulk

class Response:
    is_redirect=False
    def __init__(self,status,headers,chunks=()):
        self.status_code,self.headers,self.chunks=status,headers,chunks
    def __enter__(self):return self
    def __exit__(self,*exc):pass
    def iter_content(self,_):
        for item in self.chunks:
            if isinstance(item,Exception):raise item
            yield item

class NetworkRecovery(unittest.TestCase):
    def setUp(self):
        temp=self.enterContext(TemporaryDirectory())
        self.root=Path(temp)
        self.enterContext(patch.object(net,"LOG",self.root/"errors.jsonl"))
        self.enterContext(patch.object(net.time,"sleep"))
        self.url="https://request.gdex.ucar.edu/example.tar"
        self.dest=self.root/"download.tar"

    def test_disconnect_resumes_only_matching_etag(self):
        session=Mock()
        session.get.side_effect=[
            Response(206,{"Content-Range":"bytes 2-7/10","Content-Length":"6","ETag":'"v1"'},
                     [b"cd",requests.ConnectionError(OSError(10054,"reset"))]),
            Response(206,{"Content-Range":"bytes 4-7/10","Content-Length":"4","ETag":'"v1"'},[b"efgh"])]
        net.download(session,self.url,self.dest,start=2,stop=8,limit=6)
        self.assertEqual(self.dest.read_bytes(),b"cdefgh")
        headers=session.get.call_args.kwargs["headers"]
        self.assertEqual(headers["Range"],"bytes=4-7")
        self.assertEqual(headers["If-Range"],'"v1"')

    def test_chunked_failure_without_validator_restarts_original_range(self):
        session=Mock()
        session.get.side_effect=[
            Response(206,{"Content-Range":"bytes 0-3/*"},[b"ab",requests.exceptions.ChunkedEncodingError()]),
            Response(206,{"Content-Range":"bytes 0-3/*","Content-Length":"4"},[b"abcd"])]
        net.download(session,self.url,self.dest,start=0,stop=4,limit=4)
        self.assertEqual(self.dest.read_bytes(),b"abcd")
        self.assertEqual(session.get.call_args.kwargs["headers"]["Range"],"bytes=0-3")

    def test_changed_entity_discards_partial(self):
        session=Mock()
        session.get.side_effect=[
            Response(200,{"Content-Length":"4","ETag":'"v1"'},[b"ab",requests.Timeout()]),
            Response(206,{"Content-Range":"bytes 2-3/4","ETag":'"v2"'},[b"xx"]),
            Response(200,{"Content-Length":"4","ETag":'"v2"'},[b"wxyz"])]
        net.download(session,self.url,self.dest,limit=4)
        self.assertEqual(self.dest.read_bytes(),b"wxyz")
        self.assertNotIn("Range",session.get.call_args.kwargs["headers"])

    def test_bounded_short_body_and_persistent_logs(self):
        session=Mock()
        session.get.side_effect=lambda *a,**kw:Response(206,{"Content-Range":"bytes 0-3/*"},[b"a"])
        with self.assertRaises(net.TransferExhausted):
            net.download(session,self.url,self.dest,start=0,stop=4,limit=4)
        self.assertEqual(session.get.call_count,4)
        self.assertFalse(self.dest.exists())
        rows=[json.loads(x) for x in net.LOG.read_text().splitlines()]
        self.assertEqual([x["attempt"] for x in rows],list(range(1,5)))
        self.assertTrue(all("received=1" in x["detail"] for x in rows))

    def test_rejects_inconsistent_content_range(self):
        session=Mock()
        session.get.return_value=Response(206,{"Content-Range":"bytes 0-3/3","Content-Length":"4"},[b"abcd"])
        with self.assertRaises(net.RangeProtocolError):
            net.download(session,self.url,self.dest,start=0,stop=4,limit=4)
        self.assertFalse(self.dest.exists())

    @patch.object(narrow_bulk,"load_gdex_token",return_value="DO_NOT_LOG")
    def test_status_readtimeout_retries_and_post_timeout_does_not(self,_token):
        response=Response(200,{})
        response.json=lambda:{"status":"ok","data":{"status":"Completed"}}
        with patch.object(narrow_bulk.requests,"request",side_effect=[requests.ReadTimeout("DO_NOT_LOG"),response]) as get:
            self.assertEqual(narrow_bulk.api("status/123")["status"],"Completed")
            self.assertEqual(get.call_count,2)
        record=self.root/"screen.json"
        with patch.object(narrow_bulk.requests,"request",side_effect=requests.ReadTimeout("DO_NOT_LOG")) as post:
            with self.assertRaisesRegex(RuntimeError,"outcome unknown"):narrow_bulk.submit_once(record,{"param":"R H"})
            with self.assertRaisesRegex(RuntimeError,"Unresolved submission intent"):narrow_bulk.submit_once(record,{"param":"R H"})
            self.assertEqual(post.call_count,1)
        self.assertNotIn("DO_NOT_LOG",net.LOG.read_text())

    def test_reordered_tar_validates_end_markers(self):
        import io
        import tarfile
        from range_cycles import recover_reordered

        names=[f"gfs.0p25.20220501{cycle}.f003.grib2.nc" for cycle in ("06","00")]
        archive=io.BytesIO()
        with tarfile.open(fileobj=archive,mode="w") as tar:
            for name in reversed(names):
                member=tarfile.TarInfo(name)
                member.size=3
                tar.addfile(member,io.BytesIO(b"abc"))
        rows=[{"wfile":name,"size":3} for name in names]
        url="https://request.gdex.ucar.edu/example.grib2.nc.tar"
        good=archive.getvalue()
        bad=good[:2048]+b"X"+good[2049:]
        wire=self.root/"screen-example.grib2.nc.tar.wire"
        wire.write_bytes(bad)
        with self.assertRaisesRegex(ValueError,"end markers"):
            recover_reordered(url,rows,self.root,"screen")
        self.assertTrue(wire.with_suffix(".invalid").exists())
        wire.write_bytes(good)
        result=recover_reordered(url,rows,self.root,"screen")
        self.assertEqual(len(result),1)
        with tarfile.open(self.root/next(iter(result))) as selected:
            self.assertEqual(selected.getnames(),[names[0]])

    def test_individual_netcdf_salvage_preserves_full_inventory_gate(self):
        import tarfile
        from collect_historical import direct_archives

        control={"date":"202508010600/to/202508010600"}
        names=[f"gfs.0p25.2025080106.f{lead:03}.grib2.nc" for lead in range(3,40,3)]
        rows=[{"wfile":name,"web_path":"https://request.gdex.ucar.edu/staged/"+name,"size":3} for name in names]
        def fake_download(session,url,path,*,limit):
            self.assertEqual(limit,3)
            path.write_bytes(b"CDF")
        with patch("collect_historical.download",side_effect=fake_download) as fetch:
            result=direct_archives(self.root,"surface",control,rows)
            self.assertEqual(fetch.call_count,13)
            self.assertEqual(direct_archives(self.root,"surface",control,rows),result)
            self.assertEqual(fetch.call_count,13)
        with tarfile.open(self.root/next(iter(result))) as tar:
            self.assertEqual(tar.getnames(),names)
        second=self.root/"partial"
        second.mkdir()
        diagnostics={}
        with patch("collect_historical.download",side_effect=fake_download) as fetch:
            partial=direct_archives(second,"surface",control,rows[:-1],diagnostics=diagnostics)
            self.assertEqual(fetch.call_count,12)
        self.assertEqual(diagnostics,{"missing":[names[-1]],"duplicates":{}})
        with tarfile.open(second/next(iter(partial))) as tar:
            self.assertEqual(tar.getnames(),names[:-1])
