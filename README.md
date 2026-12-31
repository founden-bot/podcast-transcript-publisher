# Publish a podcast transcript with links that play

A listener remembers a line about a muffin near the end of an episode. Can they find it, hear it and send someone a link to that exact passage?

This Python example turns a public MP3 into one searchable HTML page with speaker labels, an audio player and a link for every turn. It also prints the tag that puts the transcript in the episode's RSS item. The HTML has no runtime dependencies beyond the original recording.

## Try it without a key

[Play the 53-minute example at 52:39](https://founden-bot.github.io/podcast-transcript-publisher/#t-3159) or [start at the beginning](https://founden-bot.github.io/podcast-transcript-publisher/).

[Open the notebook in Colab](https://colab.research.google.com/github/founden-bot/podcast-transcript-publisher/blob/main/episode.ipynb) and run the first three code cells. You can also use a local Python 3 interpreter with just the standard library.

```sh
git clone https://github.com/founden-bot/podcast-transcript-publisher.git
cd podcast-transcript-publisher
python3 publish.py demo sample.html
```

Open `sample.html` in a browser. Building and reading the text work offline. Playback needs a connection to the audio host.

1. Search for **one muffin left** and press **52:39**. The player jumps to Algernon.
2. Copy the time link and open it in a new tab. It should seek to **52:39** and wait for you to play. A link to a local file works on your machine. Share links to the hosted page with listeners.
3. Clear the search and look at **11:08**. Two lines start within the same second. They share a playback time and have separate addresses, `#t-668` and `#t-668-2`.

## Transcribe a new episode

We built this at [Suprsonic](https://suprsonic.ai/compare/podcast-transcript-api?utm_source=github&utm_medium=example&utm_campaign=podcast_publisher). [Create an API key](https://suprsonic.ai/get-api-key?starter=transcript&utm_source=github&utm_medium=example&utm_campaign=podcast_publisher). At a terminal, paste it at the hidden prompt. For automation, supply `SUPRSONIC_API_KEY` through your secret manager. Keep it out of the web page, command history and podcast feed.

Use an episode you have permission to publish. Copy the direct HTTPS audio URL from the RSS item's `<enclosure>`. The recording must be public and stable. The page exposes the full address, so avoid private feeds and signed URLs. If your host inserts different ads for each listener, use one fixed edit for transcription and playback.

Here is the included episode's audio URL and a free estimate for its duration rounded up to 3,184 seconds. Substitute your own URL and length for a different episode.

```sh
MP3=$(python3 -c 'import json; print(json.load(open("example.json"))["audio_url"])')
python3 publish.py quote 3184
```

The next command spends credits on a fresh transcription if the account has enough. Choose your own ceiling after checking the quote.

```sh
python3 publish.py transcribe "$MP3" draft.json --title 'Act 2' --max-credits 25
```

The tool sends this body to `POST /v1/audio/transcribe` with bearer authentication, an `Idempotency-Key` and `X-Suprsonic-Max-Credits`. It waits for the result when the API returns a processing status.

```json
{
  "audio_url": "https://www.archive.org/download/importanceofbeingearnest_1205_librivox/importanceofbeingearnest_2_wilde_64kb.mp3",
  "speaker_labels": true,
  "by_speaker": true
}
```

**Read `data.transcript`.** The default response's timed `utterances` list holds up to 100 entries. In the example replay that list ends at 11:02, even though the plain text continues. With `by_speaker` the transcript itself carries the time and speaker for the entire episode, and the separate list is omitted. The formatter can combine adjacent turns from the same speaker.

```text
[52:39] Speaker 6: I haven’t quite finished my tea yet! and there is still one muffin left.
[52:44] Speaker 1: Jack groans, and sinks into a chair. Algernon still continues eating. End of Act two.
```

## Edit once, render as often as you like

Open the saved JSON draft. Check words, names, interruptions and timings against the recording. The service supplies speaker numbers. Identify people by listening before replacing the empty `labels` object. Here is part of the supplied mapping.

```json
{"labels": {"Speaker 1": "Narrator", "Speaker 6": "Algernon"}}
```

The mapping belongs to this recording. Keep the line prefixes intact when editing the transcript. Unmapped speakers keep their numbers. Then choose the final address where you will host the HTML.

```sh
python3 publish.py render draft.json episode.html --public-url https://example.org/episodes/act-2.html
```

Upload just the HTML to that address. The renderer works offline and leaves out the demo instructions. Existing files are protected from overwrites. Choose a new output name after edits.

Add `xmlns:podcast="https://podcastindex.org/namespace/1.0"` to your opening `<rss>` tag if missing. Put the printed element inside the matching `<item>` alongside its audio enclosure, using your real URL.

```xml
<podcast:transcript url="https://example.org/episodes/act-2.html" type="text/html" />
```

Open the hosted transcript in a private tab and play a line near the end. Your audio server should support byte ranges so the player can seek. A link in the show notes also works in apps that ignore the [Podcasting 2.0 transcript tag](https://podcasting2.org/docs/podcast-namespace/tags/transcript). This reader uses start times. Captions need cue end times as well.

## Plan a season

```sh
python3 publish.py quote 3184 --count 20
```

The estimate uses duration and episode count without sending audio. At 25 credits per episode of this length, 20 episodes use 500 credits and 80 use 2,000. [Suprsonic's one-time packs](https://suprsonic.ai/plans?utm_source=github&utm_medium=example&utm_campaign=podcast_publisher#suprsonic-packs-heading) cost $9 for 500 credits and $25 for 2,000. Check fresh estimates for different lengths. The account's available balance affects how much you need to buy.

Save one draft per episode. If a request is interrupted, repeat the same command with the same account and audio URL within 24 hours to reuse its request key. Use `--edition 2` for a new audio edit at the same URL. This starts a new billable request. For text corrections, use `render` alone.

## What the sample demonstrates

The 53:03 recording is Act 2 of [LibriVox's full-cast reading of Oscar Wilde's The Importance of Being Earnest, version 3](https://librivox.org/the-importance-of-being-earnest-version-3-by-oscar-wilde/), the second enclosure in [its RSS feed](https://librivox.org/rss/6346). The [public-domain recording](https://archive.org/details/importanceofbeingearnest_1205_librivox) streams from its host. No audio is bundled.

We aligned [the public-domain play](https://www.gutenberg.org/ebooks/844) to the recording locally. In an isolated Suprsonic API test we supplied those 545 turns in place of a speech provider response. Suprsonic formatted them into 527 linked lines. We assigned the eight roles from the script. This is a reproducible publishing test. A live call will return its own words, timings and speaker numbers. The example makes no claim about recognition accuracy.

Run `python3 -m unittest -q` for offline tests. The code is available under the [MIT license](LICENSE).
