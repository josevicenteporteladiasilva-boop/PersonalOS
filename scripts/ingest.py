"""
PersonalOS Ingestion Helper
Usage:
    python ingest.py <batch_name> <url_1> [url_2 ...]
Supports:
    - X/Twitter status URLs (text + photos + MP4 videos via fxtwitter API)
    - Direct image URLs (pbs.twimg.com, .jpg, .png, .webp)
    - YouTube / generic video URLs (if yt-dlp is installed: downloads subtitles or video)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
BASE_INBOX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "inbox")


def fetch_url(url: str, out_path: str | None = None) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = resp.read()
        if out_path:
            with open(out_path, "wb") as f:
                f.write(data)
        return data


def ingest(batch_name: str, urls: list[str]) -> None:
    out_dir = os.path.join(BASE_INBOX, batch_name)
    os.makedirs(out_dir, exist_ok=True)
    manifest = []

    for idx, url in enumerate(urls, 1):
        url = url.strip()
        if not url:
            continue
        item = {"idx": idx, "url": url}

        m_tweet = re.search(r"(?:x\.com|twitter\.com)/([^/]+)/status/(\d+)", url)
        if m_tweet:
            user, tid = m_tweet.group(1), m_tweet.group(2)
            item["type"] = "tweet"
            try:
                raw = fetch_url(f"https://api.fxtwitter.com/{user}/status/{tid}")
                tw = json.loads(raw.decode("utf-8")).get("tweet", {})
                item["author"] = tw.get("author", {}).get("screen_name")
                item["text"] = tw.get("text")
                media = tw.get("media") or {}
                item["saved_files"] = []
                for pi, p in enumerate(media.get("photos") or [], 1):
                    pout = os.path.join(out_dir, f"item_{idx:02d}_photo_{pi}.jpg")
                    fetch_url(p["url"], pout)
                    item["saved_files"].append(pout)
                for vi, v in enumerate(media.get("videos") or [], 1):
                    if v.get("url"):
                        vout = os.path.join(out_dir, f"item_{idx:02d}_video_{vi}.mp4")
                        fetch_url(v["url"], vout)
                        item["saved_files"].append(vout)
                print(f"[OK] Tweet {idx:02d} @{user}/{tid} ({len(item['saved_files'])} media)")
            except Exception as e:
                item["error"] = str(e)
                print(f"[ERR] Tweet {idx:02d}: {e}")

        elif "pbs.twimg.com/media/" in url or re.search(r"\.(jpg|jpeg|png|webp)(\?|$)", url, re.I):
            item["type"] = "image"
            dl_url = re.sub(r"name=medium", "name=large", url)
            out = os.path.join(out_dir, f"item_{idx:02d}.jpg")
            try:
                fetch_url(dl_url, out)
                item["saved_files"] = [out]
                print(f"[OK] Image {idx:02d} -> {out}")
            except Exception as e:
                item["error"] = str(e)
                print(f"[ERR] Image {idx:02d}: {e}")

        elif any(d in url for d in ("youtube.com", "youtu.be", "tiktok.com", "instagram.com")):
            item["type"] = "video_link"
            yt_dlp = shutil.which("yt-dlp")
            if yt_dlp:
                sub_tpl = os.path.join(out_dir, f"item_{idx:02d}_%(id)s.%(ext)s")
                cmd = [
                    yt_dlp,
                    "--write-subs",
                    "--write-auto-subs",
                    "--sub-lang",
                    "pt,en,en-US",
                    "--sub-format",
                    "vtt/srt/best",
                    "--skip-download",
                    "-o",
                    sub_tpl,
                    url,
                ]
                res = subprocess.run(cmd, capture_output=True, text=True)
                item["yt_dlp_rc"] = res.returncode
                item["stdout"] = res.stdout[-500:]
                print(f"[OK] Subtitles fetched via yt-dlp for {idx:02d} (rc={res.returncode})")
            else:
                item["note"] = "yt-dlp not installed; install via `pip install yt-dlp` to extract subtitles/videos."
                print(f"[WARN] yt-dlp not found for {url}")
        else:
            item["type"] = "other"
            print(f"[INFO] Unhandled URL type {idx:02d}: {url}")

        manifest.append(item)

    manifest_path = os.path.join(out_dir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print(f"Saved manifest to {manifest_path}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python ingest.py <batch_name> <url1> [url2 ...]")
        sys.exit(1)
    ingest(sys.argv[1], sys.argv[2:])
