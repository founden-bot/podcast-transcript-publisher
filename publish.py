"""Publish a time-linked podcast transcript. Python standard library only."""
import argparse
import getpass
import hashlib
import html
import json
import math
import os
from pathlib import Path
import string
import sys
import tempfile
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from xml.sax.saxutils import quoteattr

HERE = Path(__file__).resolve().parent
API = "https://suprsonic.ai/v1/"
SOURCE = "utm_source=github&utm_medium=example&utm_campaign=podcast_publisher"
SIGNUP = "https://suprsonic.ai/get-api-key?starter=transcript&" + SOURCE
PLANS = "https://suprsonic.ai/plans?" + SOURCE + "#suprsonic-packs-heading"
SAMPLE = HERE / "example.json"
ESC = html.escape


def public_url(value):
    """The address will be published verbatim in HTML or RSS."""
    parts = urlsplit(value)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or "\\" in value or any(c.isspace() or ord(c) < 32 for c in value)):
        raise ValueError("Use a public HTTPS URL with no embedded credentials.")
    return value


def seconds(clock):
    units = clock.split(":")
    if len(units) not in (2, 3) or not all(i.isdecimal() for i in units):
        raise ValueError("Expected M:SS or H:MM:SS.")
    total = int(units[0])
    for unit in units[1:]:
        if len(unit) != 2 or int(unit) >= 60:
            raise ValueError("Invalid minute or second field.")
        total = 60 * total + int(unit)
    return total


def clock_at(second):
    minutes, s = divmod(int(second), 60)
    h, m = divmod(minutes, 60)
    return (f"{h}:{m:02}" if h else str(m)) + f":{s:02}"


def lines(transcript):
    """Parse just the API's [time] Speaker N: envelope. Keep punctuation in speech."""
    out = []
    for line in transcript.splitlines():
        if not line.strip():
            continue
        clock, sep, body = line.partition("] ")
        if not sep or not clock.startswith("["):
            raise ValueError("No line timestamps. Inspect the saved response and check by_speaker.")
        t = seconds(clock[1:])
        if out and t < out[-1][0]:
            raise ValueError("Times out of order. Review the saved transcript.")
        speaker, sep, words = body.partition(": ")
        if not (sep and speaker.startswith("Speaker ") and speaker[8:].isdecimal()):
            speaker, words = "", body
        out.append((t, speaker, words))
    if not out:
        raise ValueError("No transcript lines.")
    return out


def render(episode, demo=False):
    """Produce static HTML, still readable without JavaScript."""
    url = public_url(episode["audio_url"])
    labels = episode.get("labels", {})
    turns = lines(episode["transcript"])
    duration = episode["duration_seconds"]
    if not math.isfinite(duration) or duration < turns[-1][0]:
        raise ValueError("A time exceeds the episode duration.")
    seen = {}
    rows = []
    for t, speaker, body in turns:
        # Overlapping speakers can share a whole second. Give each a distinct permalink.
        seen[t] = seen.get(t, 0) + 1
        anchor = f"t-{t}" + (f"-{seen[t]}" if seen[t] > 1 else "")
        name = ESC(labels.get(speaker, speaker))
        cite = f"<cite>{name}</cite>" if name else ""
        rows.append(f'<section id="{anchor}" data-second="{t}">'
                    f'<a href="#{anchor}"><time datetime="PT{t}S">{clock_at(t)}</time></a>'
                    f' {cite}<p dir="auto">{ESC(body)}</p></section>')
    intro = ""
    if demo:
        intro = (f'<p class="note">LibriVox · Prepared example with roles from the script. '
                 f'Try <a href="#t-3159">the last muffin at 52:39</a>.</p>'
                 f'<p class="next"><a href="#how">How to publish</a> '
                 f'<a href="{ESC(SIGNUP)}">Get an API key</a> '
                 f'<a href="{ESC(PLANS)}">Credit packs</a></p>')
    how = (HERE / "demo-notes.html").read_text(encoding="utf-8") if demo else ""
    template = string.Template((HERE / "reader.html").read_text(encoding="utf-8"))
    return template.substitute(title=ESC(episode["title"]), audio=ESC(url), intro=intro, how=how,
                               footer=('<footer><a href="#how">Publish your own transcript with Suprsonic</a></footer>' if demo else ""),
                               duration=clock_at(duration), count=len(turns), sections="\n".join(rows))


def rss(url):
    return '<podcast:transcript url=' + quoteattr(public_url(url)) + ' type="text/html" />'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # The API key belongs only at the API origin.


def api_key():
    key = os.environ.get("SUPRSONIC_API_KEY", "").strip()
    if not key and sys.stdin.isatty():
        print(f"Get a Suprsonic key at {SIGNUP}", file=sys.stderr)
        key = getpass.getpass("Paste API key (hidden): ").strip()
    if not key:
        raise ValueError("Set SUPRSONIC_API_KEY in this terminal. Get a key at " + SIGNUP)
    return key


def post(path, body, headers=None, *, key):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode(), headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json",
        "User-Agent": "podcast-transcript-publisher", **(headers or {})})
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=180) as reply:
            result = json.load(reply)
    except urllib.error.HTTPError as error:
        if error.code == 402:
            raise ValueError("Check your balance and spending limits. Credit packs: " + PLANS) from None
        if error.code == 401:
            raise ValueError("Check SUPRSONIC_API_KEY. " + SIGNUP) from None
        raise ValueError(f"HTTP {error.code}. Check the input and account before retrying.") from None
    if result.get("success") is False:
        raise ValueError((result.get("error") or {}).get("title") or "Request failed.")
    return result


def quote(duration, count):
    if not math.isfinite(duration) or duration <= 0 or count <= 0:
        raise ValueError("Supply the duration in seconds and a positive episode count.")
    reply = post("budget/estimate", {"items": [{"capability": "transcribe",
                 "params": {"by_speaker": True, "speaker_labels": True},
                 "duration_seconds": duration, "count": count}]}, key=api_key())
    data = reply.get("data", reply)
    print(data["funding"]["summary"])
    if data["funding"].get("offer"):
        print(PLANS)  # Keep private checkout links out of build logs.


def transcribe(url, title, maximum, edition):
    if maximum <= 0:
        raise ValueError("Specify a positive maximum number of credits.")
    body = {"audio_url": public_url(url), "by_speaker": True, "speaker_labels": True}
    key = api_key()
    while True:
        digest = hashlib.sha256(json.dumps([edition, body], sort_keys=True).encode()).hexdigest()
        result = post("audio/transcribe", body, {"Idempotency-Key": "episode-" + digest,
                                               "X-Suprsonic-Max-Credits": str(maximum)}, key=key)
        data = result["data"]
        if data.get("status") != "processing":
            break
        if data.get("source_job_id"):
            body["source_job_id"] = data["source_job_id"]
        time.sleep(data["retry_after_seconds"])
    return {"title": title, "audio_url": url, "duration_seconds": data["duration_seconds"],
            "labels": {}, "transcript": data["transcript"]}


def write_new(dest, value):
    """Publish a complete file without replacing an editor's corrections."""
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
        staged = Path(tmp.name)
        try:
            tmp.write(value.encode("utf-8"))
            tmp.close()
            os.link(staged, dest)
        finally:
            staged.unlink(missing_ok=True)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="Render the bundled example without an API call")
    price = commands.add_parser("quote", help="Estimate credits for episodes of the same length")
    price.add_argument("seconds", type=float)
    price.add_argument("--count", type=int, default=1)
    run = commands.add_parser("transcribe", help="Send a public audio enclosure to Suprsonic")
    run.add_argument("audio_url")
    run.add_argument("draft", type=Path)
    run.add_argument("--title", required=True)
    run.add_argument("--max-credits", required=True, type=int)
    run.add_argument("--edition", default="1", help="Change for a new edit at the same audio URL")
    build = commands.add_parser("render", help="Convert an edited draft to HTML, offline")
    build.add_argument("draft", type=Path)
    for parser in (demo, build):
        parser.add_argument("output", type=Path)
        parser.add_argument("--public-url", help="Print the RSS item tag for this final HTML address")
    args = cli.parse_args(argv)
    if args.command == "quote":
        quote(args.seconds, args.count)
    elif args.command == "transcribe":
        if args.draft.exists() or args.draft.is_symlink() or not args.draft.parent.is_dir():
            raise ValueError("Choose a new draft path in an existing folder. Use render for an existing file.")
        episode = transcribe(args.audio_url, args.title, args.max_credits, args.edition)
        write_new(args.draft, json.dumps(episode, ensure_ascii=False, indent=2) + "\n")
        print(f"Saved {args.draft}. Check names, words and times before publication.")
    else:
        source = SAMPLE if args.command == "demo" else args.draft
        tag = rss(args.public_url) if args.public_url else None
        result = render(json.loads(source.read_text(encoding="utf-8")), demo=args.command == "demo")
        write_new(args.output, result)
        print(f"Saved {args.output}.")
        if tag:
            print(tag)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as problem:
        sys.exit(str(problem))
