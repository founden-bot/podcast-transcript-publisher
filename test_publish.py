"""Offline regression tests. No network, key or payment needed."""
from contextlib import redirect_stdout
from email.message import Message
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
from xml.etree import ElementTree

import publish as p


class Index(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.hrefs = []
        self.times = []
        self.names = set()
        self.cite = False

    def handle_starttag(self, tag, attrs):
        values = {k:v for k,v in attrs if v is not None}
        if tag == "section":
            self.ids.append(values["id"])
            self.times.append(int(values["data-second"]))
        if tag == "a" and values["href"].startswith("#t-"):
            self.hrefs.append(values["href"][1:])
        if tag == "cite":
            self.cite = True

    def handle_data(self, data):
        if self.cite:
            self.names.add(data)

    def handle_endtag(self, tag):
        if tag == "cite":
            self.cite = False


class PublisherTests(unittest.TestCase):
    def setUp(self):
        self.example = json.loads(p.SAMPLE.read_text(encoding="utf-8"))

    def test_complete_replay(self):
        out = p.render(self.example, demo=True)
        self.assertEqual(out, (p.HERE / "docs/index.html").read_text(encoding="utf-8"))
        idx = Index()
        idx.feed(out)
        self.assertEqual(len(idx.ids), 527)
        self.assertEqual(len(set(idx.ids)), len(idx.ids))
        self.assertEqual(set(idx.ids), set(idx.hrefs))
        self.assertEqual(len(idx.names), 8)
        self.assertEqual(idx.times, sorted(idx.times))
        self.assertEqual(idx.times[-1], 3164)
        self.assertIn("one muffin left", out.split('id="t-3159"')[1].split("</section>")[0])

    def test_same_second_and_hour(self):
        test = dict(self.example, duration_seconds=4000,
                    transcript="[1:00:06] Speaker 2: At 8:00?\n[1:00:06] Speaker 3: Yes.")
        idx = Index()
        idx.feed(p.render(test))
        self.assertEqual(idx.ids, ["t-3606", "t-3606-2"])
        self.assertEqual(idx.ids, idx.hrefs)
        self.assertEqual(p.clock_at(3606), "1:00:06")

    def test_escaped_text_and_no_demo_on_custom_page(self):
        out = p.render(dict(self.example, title="<x>", labels={"Speaker 1": '"<speaker>"'},
                            transcript="[0:05] Speaker 1: </p><script>1</script>\n[0:09] No label: intact"))
        for raw in ["<x>", "<speaker>", "<script>1", "suprsonic.ai", "LibriVox"]:
            self.assertNotIn(raw, out)
        self.assertIn("No label: intact", out)
        self.assertIn("&lt;script&gt;", out)
        self.assertIn("&lt;speaker&gt;", out)

    def test_bad_sources_and_missing_timing(self):
        for url in ["javascript:alert(1)", "http://audio.org", "https://key@audio.org/a", "file:///x"]:
            with self.assertRaises(ValueError):
                p.render(dict(self.example, audio_url=url))
        for bad in ["untimed", "[01:77] test", "[1:12] late\n[0:40] early", "", "[4:00:01] too far"]:
            with self.assertRaises(ValueError):
                p.render(dict(self.example, transcript=bad))

    def test_rss_roundtrip(self):
        link = "https://episodes.test/a?b=1&c=2"
        tag = p.rss(link)
        elem = ElementTree.fromstring('<item xmlns:podcast="https://podcastindex.org/namespace/1.0">'
                                      + tag + '</item>')[0]
        self.assertEqual(elem.attrib, {"url": link, "type": "text/html"})

    @patch.dict(os.environ, SUPRSONIC_API_KEY="test-only")
    @patch("publish.post")
    def test_reply_and_rebuild(self, post):
        post.return_value = {"data": self.example}
        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()):
            draft, view = Path(d)/"draft.json", Path(d)/"transcript.html"
            args = ["transcribe", self.example["audio_url"], str(draft), "--title", "Test", "--max-credits", "25"]
            p.main(args)
            with self.assertRaises(ValueError):
                p.main(args)
            data = json.loads(draft.read_text(encoding="utf-8"))
            self.assertEqual(data["labels"], {})
            data["labels"] = {"Speaker 1": "Host"}
            draft.write_text(json.dumps(data), encoding="utf-8")
            p.main(["render", str(draft), str(view)])
            self.assertIn("<cite>Host</cite>", view.read_text(encoding="utf-8"))
            self.assertNotIn("test-only", draft.read_text(encoding="utf-8") + view.read_text(encoding="utf-8"))
            post.assert_called_once()
            path, body, headers = post.call_args.args
            self.assertEqual(path, "audio/transcribe")
            self.assertEqual(body, {"audio_url": self.example["audio_url"], "by_speaker": True, "speaker_labels": True})
            self.assertEqual(headers["X-Suprsonic-Max-Credits"], "25")
            key = headers["Idempotency-Key"]
            p.transcribe(body["audio_url"], "Test", 25, "1")
            self.assertEqual(key, post.call_args.args[2]["Idempotency-Key"])
            p.transcribe(body["audio_url"], "Test", 25, "2")
            self.assertNotEqual(key, post.call_args.args[2]["Idempotency-Key"])

    @patch.dict(os.environ, SUPRSONIC_API_KEY="test-only")
    @patch("publish.time.sleep")
    @patch("publish.post")
    def test_processing(self, post, wait):
        post.side_effect = [{"data":{"status":"processing","source_job_id":"abc","retry_after_seconds":3}},
                            {"data":self.example}]
        p.transcribe(self.example["audio_url"], "Test", 25, "1")
        wait.assert_called_once_with(3)
        self.assertEqual(post.call_args.args[1]["source_job_id"], "abc")

    @patch.dict(os.environ, SUPRSONIC_API_KEY="test-only")
    @patch("publish.urllib.request.build_opener")
    def test_empty_account(self, opener):
        opener.return_value.open.side_effect = urllib.error.HTTPError(p.API, 402, "", Message(), None)
        with self.assertRaisesRegex(ValueError, "plans"):
            p.transcribe(self.example["audio_url"], "Test", 25, "1")

    @patch.dict(os.environ, SUPRSONIC_API_KEY="test-only")
    @patch("publish.post")
    def test_no_audio_for_price(self, post):
        post.return_value = {"funding":{"summary":"Estimate", "offer":{"url":"private-url"}}}
        with redirect_stdout(io.StringIO()) as out:
            p.quote(3184, 20)
        self.assertIn("Estimate", out.getvalue())
        self.assertNotIn("private-url", out.getvalue())
        self.assertNotIn("audio_url", str(post.call_args.args))
        self.assertEqual(post.call_args.args[1]["items"][0]["count"], 20)


if __name__ == "__main__":
    unittest.main()
