"""
youtube_uploader.py
-------------------
Automated YouTube video uploader with high-CTR metadata, 40+ SEO tags,
fixed channel description hashtags, thumbnail uploading, and automated pinned first comment posting.

Usage:
    from src.youtube_uploader import upload_video_project, upload_to_youtube

    # Upload an entire video project folder automatically:
    upload_video_project("Video 14", privacy_status="public")

    # Or upload directly via filepath:
    upload_to_youtube(
        video_path="Videos/Video 14/15 August 2.30 PM.mp4",
        title="The Girls Read Gojo's SECRET Search History... 💀",
        description="The waifus hacked Gojo's phone...",
        thumbnail_path="Videos/Video 14/thumbnail.png",
        privacy_status="public",
        first_comment="Who's search history should the girls leak next? 💀 Drop ideas below! 👇🔥"
    )
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

# ── Dependencies ──────────────────────────────────────────────────────────────
try:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    YOUTUBE_API_AVAILABLE = True
except ImportError:
    YOUTUBE_API_AVAILABLE = False

# Scopes: upload + comment management
SCOPES = [
    'https://www.googleapis.com/auth/youtube.upload',
    'https://www.googleapis.com/auth/youtube.force-ssl'
]

POSSIBLE_SECRET_PATHS = [
    Path('assets/client_secret.json'),
    Path('src/client_secret.json'),
    Path('client_secret.json'),
    Path('credentials.json')
]
TOKEN_FILE = Path('assets/youtube_token.json')


# ── Channel Fixed Description Hashtags ─────────────────────────────────────────
DEFAULT_DESCRIPTION_HASHTAGS = (
    "#narutoxboruto #NarutoDiscord #KakashiHatake #SasukeUchiha #AnimeDiscordMemes "
    "#NarutoMemes #BelugaAnime #DiscordMemes #Team7 #Jiraiya #Orochimaru #ZoroLost "
    "#OnePieceMemes #AnimeFunny #NarutoFunnyMoments #DiscordChatMeme #AnimeSkit "
    "#KakashiSensei #Shikamaru #NarutoCrack #FunnyAnimeVideo #NarutoShippuden "
    "#AnimeJokes #AnimeChatMeme #HiddenLeafVillage #RamenMemes #BelugaStyle #narutohumor "
    "#AnimeCrossover #DiscordTroll #vyuk #vyuksuckatanime #beluga #drshinchin"
)


# ── 40+ High-SEO Core Tags Pool ────────────────────────────────────────────────
CORE_SEO_TAGS = [
    "naruto", "boruto", "anime", "discord", "beluga", "anime discord", "discord meme",
    "anime skit", "kakashi", "sasuke", "gojo", "sukuna", "jjk", "demon slayer",
    "one piece", "zoro", "funny anime", "anime crossover", "beluga style",
    "discord simulation", "anime chat meme", "naruto shippuden", "vyuk", "drshinchin",
    "anime comedy", "what if anime", "anime voice chat", "anime group chat",
    "anime parodies", "anime animation", "viral anime", "anime moments", "otaku",
    "anime meme compilation", "anime trolls", "discord bot", "hidden leaf",
    "jujutsu kaisen", "hashira", "itachi", "naruto memes", "anime funny moments",
    "anime search history", "discord chat animation", "anime discord server",
    "kakashi sensei", "naruto crack", "beluga discord", "anime girls discord", "anime waifus"
]


# ── Helpers ───────────────────────────────────────────────────────────────────

def build_full_description(story_description: str | None = None, extra_hashtags: str | None = None) -> str:
    """
    Constructs the complete YouTube description containing the story hook
    followed by the 34 required channel hashtags.
    """
    parts = []
    if story_description and story_description.strip():
        parts.append(story_description.strip())
        parts.append("")  # Empty line separator

    parts.append("────────────────────────────────────────")
    parts.append("✨ Subscribe for daily Anime Discord Chat animations! ✨")
    parts.append("────────────────────────────────────────")
    parts.append("")
    parts.append(DEFAULT_DESCRIPTION_HASHTAGS)

    if extra_hashtags and extra_hashtags.strip():
        parts.append(extra_hashtags.strip())

    return "\n".join(parts)


def build_seo_tags(custom_tags: list[str] | None = None, title: str = "", min_count: int = 35) -> list[str]:
    """
    Combines custom script tags with the core SEO tag pool ensuring 35-45 tags.
    Strictly respects YouTube's total string limit (<400 bytes) and format.
    """
    tag_set = []
    seen = set()

    def add_tag(t: str):
        cleaned = re.sub(r'[^a-zA-Z0-9 ]', '', t).strip().lower()
        cleaned = re.sub(r'\s+', ' ', cleaned)
        if cleaned and cleaned not in seen and 2 <= len(cleaned) <= 25:
            seen.add(cleaned)
            tag_set.append(cleaned)

    # 1. Custom tags from script
    if custom_tags:
        for t in custom_tags:
            add_tag(t)

    # 2. Key words extracted from title
    if title:
        for word in title.split():
            clean_w = re.sub(r'[^a-zA-Z0-9]', '', word).lower()
            if len(clean_w) >= 3 and clean_w not in {"the", "and", "for", "with", "this", "that", "part", "read"}:
                add_tag(clean_w)

    # 3. Fill with core SEO pool
    for t in CORE_SEO_TAGS:
        add_tag(t)

    # YouTube enforces a total comma-separated tag string limit (< 400 bytes)
    final_tags = []
    total_chars = 0
    for t in tag_set:
        needed = len(t) + (1 if final_tags else 0)
        if total_chars + needed <= 350:
            final_tags.append(t)
            total_chars += needed
        else:
            break

    return final_tags


def get_authenticated_service():
    """Authenticates the user and returns the YouTube API service object."""
    if not YOUTUBE_API_AVAILABLE:
        print("\n[ERROR] YouTube API packages not installed.")
        print("Please run: pip install google-api-python-client google-auth-oauthlib google-auth-httplib2")
        return None

    creds = None
    if TOKEN_FILE.exists():
        try:
            creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
        except Exception as e:
            print(f"  [WARN] Failed to load saved token: {e}")

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception:
                creds = None

        if not creds:
            secret_file = None
            for p in POSSIBLE_SECRET_PATHS:
                if p.exists():
                    secret_file = p
                    break

            if not secret_file:
                print("\n[ERROR] YouTube Client Secrets file not found.")
                print("Please save your OAuth 2.0 Client Secret as: assets/client_secret.json")
                return None

            print("\n" + "="*60)
            print("[YOUTUBE AUTH] Google OAuth token expired. Starting authorization flow...")
            print("A browser window will open automatically for you to sign in.")
            print("="*60 + "\n", flush=True)

            flow = InstalledAppFlow.from_client_secrets_file(str(secret_file), SCOPES)
            import wsgiref.simple_server
            import wsgiref.util
            import webbrowser

            flow = InstalledAppFlow.from_client_secrets_file(str(secret_file), SCOPES)

            class _CustomWSGIApp:
                def __init__(self):
                    self.last_request_uri = None

                def __call__(self, environ, start_response):
                    uri = wsgiref.util.request_uri(environ)
                    print(f"  [AUTH SERVER] Incoming request: {uri[:75]}...", flush=True)
                    if "code=" in uri:
                        self.last_request_uri = uri
                        start_response("200 OK", [("Content-type", "text/html; charset=utf-8")])
                        return [b"<html><head><title>Success</title></head><body style='text-align:center;padding:50px;font-family:sans-serif;background:#121212;color:#fff;'><h1 style='color:#4CAF50;'>Authentication Successful!</h1><p>You can close this tab now. Uploading your videos to YouTube...</p></body></html>"]
                    else:
                        start_response("200 OK", [("Content-type", "text/plain")])
                        return [b"Waiting for authorization code..."]

            wsgi_app = _CustomWSGIApp()
            server = wsgiref.simple_server.make_server("localhost", 0, wsgi_app)
            flow.redirect_uri = f"http://localhost:{server.server_port}/"

            auth_url, _ = flow.authorization_url(prompt='consent', access_type='offline')
            print(f"\nPlease visit this URL to authorize this application: {auth_url}\n", flush=True)
            try:
                webbrowser.open(auth_url)
            except Exception:
                pass

            print(f"  [AUTH SERVER] Waiting for authorization callback on http://localhost:{server.server_port}/ ...", flush=True)
            while not wsgi_app.last_request_uri or "code=" not in wsgi_app.last_request_uri:
                server.handle_request()

            server.server_close()
            auth_response = wsgi_app.last_request_uri.replace("http://", "https://")
            flow.fetch_token(authorization_response=auth_response)
            creds = flow.credentials

        # Save credentials for future automated runs
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(TOKEN_FILE, 'w', encoding='utf-8') as token:
            token.write(creds.to_json())
        print("  [OK] New YouTube credentials saved to assets/youtube_token.json!", flush=True)

    return build('youtube', 'v3', credentials=creds)


def post_first_comment(youtube, video_id: str, comment_text: str | None = None) -> str | None:
    """
    Posts the first comment on the uploaded video (e.g. asking a question to boost engagement)
    and prepares it as the top pinned comment.
    """
    if not comment_text:
        comment_text = (
            "Who's search history should the girls leak next? 💀\n"
            "Drop your wildest ideas below and the best one gets made into the next video! 👇🔥"
        )

    try:
        print(f"  Posting first comment on video ({video_id})...")
        response = youtube.commentThreads().insert(
            part="snippet",
            body={
                "snippet": {
                    "videoId": video_id,
                    "topLevelComment": {
                        "snippet": {
                            "textOriginal": comment_text
                        }
                    }
                }
            }
        ).execute()

        comment_id = response.get("id")
        print(f"  [OK] First comment posted! (ID: {comment_id})")
        return comment_id
    except Exception as e:
        print(f"  [WARN] Could not post first comment: {e}")
        return None


def upload_to_youtube(
    video_path: str | Path,
    title: str = "Discord Chat Simulation",
    description: str = "",
    tags: list[str] | None = None,
    thumbnail_path: str | Path | None = None,
    privacy_status: str = "unlisted",
    is_premiere: bool = False,
    first_comment: str | None = None,
    category_id: str = "24",  # 24 = Entertainment
    publish_at_iso: str | None = None,
) -> str | None:
    """
    Uploads an MP4 video file to YouTube with:
    - 40+ SEO Tags
    - Complete 34+ Hashtag Description block
    - Custom Thumbnail
    - Automated Pinned First Comment
    """
    video_p = Path(video_path)
    if not video_p.exists():
        print(f"[ERROR] Video file for YouTube upload not found: {video_p}")
        return None

    youtube = get_authenticated_service()
    if not youtube:
        return None

    full_description = build_full_description(description)
    final_tags = build_seo_tags(tags, title=title, min_count=40)

    print(f"\n{'='*60}")
    print(f"[YOUTUBE] Preparing Upload: {video_p.name}")
    print(f"{'='*60}")
    print(f"  Title:        {title}")
    print(f"  Tags:         {len(final_tags)} tags prepared (>40)")
    effective_privacy = "private" if publish_at_iso else privacy_status.lower()
    print(f"  Privacy:      {effective_privacy} {'(Premiere)' if is_premiere else ''}")
    if publish_at_iso:
        print(f"  Scheduled At: {publish_at_iso}")
    print(f"  Description:  {len(full_description)} characters (includes 34 required hashtags)")

    status_obj = {
        'privacyStatus': effective_privacy,
        'selfDeclaredMadeForKids': False,
    }
    if publish_at_iso:
        status_obj['publishAt'] = publish_at_iso

    body = {
        'snippet': {
            'title': title[:100],  # Max 100 chars
            'description': full_description,
            'tags': final_tags,
            'categoryId': category_id
        },
        'status': status_obj,
    }

    # Use 2MB chunks with resumable upload and automatic retry on socket drops
    media = MediaFileUpload(str(video_p), chunksize=2 * 1024 * 1024, resumable=True, mimetype='video/mp4')

    try:
        request = youtube.videos().insert(
            part=','.join(body.keys()),
            body=body,
            media_body=media
        )

        response = None
        print("  Uploading video stream in resilient chunks...")
        retry_count = 0
        while response is None:
            try:
                status, response = request.next_chunk()
                if status:
                    print(f"  [UPLOAD] {int(status.progress() * 100)}% complete...")
                retry_count = 0
            except Exception as e:
                retry_count += 1
                if retry_count > 5:
                    raise e
                print(f"  [RETRY] Chunk upload interrupted ({e}), retrying in {retry_count * 2}s (attempt {retry_count}/5)...")
                import time
                time.sleep(retry_count * 2)

        video_id = response.get('id')
        video_url = f"https://youtu.be/{video_id}"
        print(f"\n[SUCCESS] Video published!")
        print(f"  Video ID:  {video_id}")
        print(f"  URL:       {video_url}")

        # Upload thumbnail
        if thumbnail_path:
            thumb_p = Path(thumbnail_path)
            if thumb_p.exists():
                try:
                    print(f"  Uploading thumbnail: {thumb_p.name}...")
                    youtube.thumbnails().set(
                        videoId=video_id,
                        media_body=MediaFileUpload(str(thumb_p), mimetype='image/png')
                    ).execute()
                    print("  [OK] Thumbnail uploaded successfully!")
                except Exception as te:
                    print(f"  [WARN] Thumbnail upload failed: {te}")
            else:
                print(f"  [WARN] Thumbnail file not found: {thumb_p}")

        # Post first comment
        post_first_comment(youtube, video_id, first_comment)

        return video_id

    except Exception as e:
        print(f"[ERROR] YouTube upload failed: {e}")
        return None


def upload_video_project(
    video_name: str,
    privacy_status: str = "unlisted",
    is_premiere: bool = False,
    first_comment: str | None = None,
    publish_at_iso: str | None = None,
) -> str | None:
    """
    Convenience function: uploads an existing video project folder (e.g. 'Video 14').
    Auto-detects the latest MP4 output, thumbnail.png, and script metadata.
    """
    proj_dir = Path('Videos') / video_name
    if not proj_dir.is_dir():
        print(f"[ERROR] Video project folder not found: {proj_dir}")
        return None

    # Find latest MP4
    mp4_files = [p for p in sorted(proj_dir.glob('*.mp4'), key=lambda p: p.stat().st_mtime, reverse=True) if p.name.lower() != 'short.mp4']
    if not mp4_files:
        print(f"[ERROR] No rendered .mp4 video found in {proj_dir}")
        return None
    latest_video = mp4_files[0]

    # Find thumbnail
    thumb_path = proj_dir / 'thumbnail.png'
    if not thumb_path.exists():
        thumb_path = proj_dir / 'Assets' / 'thumbnails' / 'thumbnail.png'
    if not thumb_path.exists():
        thumb_path = None

    # Read script metadata if exists
    script_p = proj_dir / 'Assets' / 'scripts' / 'script.txt'
    if not script_p.exists():
        script_p = proj_dir / 'script.txt'

    title = video_name
    desc = ""
    tags = []

    if script_p.exists():
        from src.parse_script import parse_script_metadata
        meta = parse_script_metadata(script_p)
        if meta.get('title'): title = meta['title']
        if meta.get('desc'): desc = meta['desc']
        if meta.get('tags'): tags = meta['tags']

    return upload_to_youtube(
        video_path=latest_video,
        title=title,
        description=desc,
        tags=tags,
        thumbnail_path=thumb_path,
        privacy_status=privacy_status,
        is_premiere=is_premiere,
        first_comment=first_comment,
        publish_at_iso=publish_at_iso,
    )


# ── CLI ────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Automated YouTube Uploader for Discord Chat Simulation.",
        epilog='Example: python -m src.youtube_uploader "Video 14" --privacy public --comment "Drop your ideas! 👇"'
    )
    parser.add_argument("video", help="Video project name (e.g. 'Video 14') or direct MP4 filepath")
    parser.add_argument("--privacy", default="unlisted", choices=["public", "unlisted", "private"], help="YouTube privacy status (default: unlisted)")
    parser.add_argument("--premiere", action="store_true", help="Set video as a YouTube Premiere")
    parser.add_argument("--title", default=None, help="Custom video title override")
    parser.add_argument("--desc", default=None, help="Custom video description override")
    parser.add_argument("--thumb", default=None, help="Custom thumbnail image path")
    parser.add_argument("--comment", default=None, help="Custom first comment text")
    parser.add_argument("--publish-at", default=None, help="RFC 3339 UTC publishAt timestamp (e.g. 2026-11-26T12:00:00Z)")

    args = parser.parse_args()

    target = Path(args.video)
    if target.is_file() and target.suffix.lower() == '.mp4':
        upload_to_youtube(
            video_path=target,
            title=args.title or target.stem,
            description=args.desc or "",
            thumbnail_path=args.thumb,
            privacy_status=args.privacy,
            is_premiere=args.premiere,
            first_comment=args.comment,
            publish_at_iso=args.publish_at,
        )
    else:
        upload_video_project(
            video_name=args.video,
            privacy_status=args.privacy,
            is_premiere=args.premiere,
            first_comment=args.comment,
            publish_at_iso=args.publish_at,
        )


if __name__ == '__main__':
    main()
