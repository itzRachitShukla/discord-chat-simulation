"""
upload_batch.py
Uploads Video 37, Video 38, and Video 39 sequentially to YouTube with public privacy status.
"""
import sys
from src.youtube_uploader import upload_video_project

def main():
    print("=" * 60, flush=True)
    print("[BATCH UPLOAD] Starting upload for Videos 37, 38, and 39...", flush=True)
    print("=" * 60, flush=True)

    # 1. Video 37 (Bleach TYBW)
    print("\n" + "#" * 60, flush=True)
    print("# 1/3: UPLOADING VIDEO 37 (Bleach TYBW What-If)", flush=True)
    print("#" * 60, flush=True)
    vid37 = upload_video_project(
        "Video 37",
        privacy_status="public",
        first_comment="Which Captain's leaked secret was the most scandalous? 💀 Byakuya's rabbit drawings or Aizen's Muken Wi-Fi?! Drop your thoughts below! 👇🔥"
    )
    if vid37:
        print(f"\n[OK] Video 37 uploaded successfully! (https://youtu.be/{vid37})", flush=True)
    else:
        print(f"\n[FAILED] Video 37 upload failed.", flush=True)
        sys.exit(1)

    # 2. Video 38 (Jujutsu Kaisen)
    print("\n" + "#" * 60, flush=True)
    print("# 2/3: UPLOADING VIDEO 38 (Jujutsu Kaisen What-If)", flush=True)
    print("#" * 60, flush=True)
    vid38 = upload_video_project(
        "Video 38",
        privacy_status="public",
        first_comment="Should Utahime sue Gojo for 680,000 yen of luxury mochi?! 😭 Drop your vote below! 👇🔥"
    )
    if vid38:
        print(f"\n[OK] Video 38 uploaded successfully! (https://youtu.be/{vid38})", flush=True)
    else:
        print(f"\n[FAILED] Video 38 upload failed.", flush=True)
        sys.exit(1)

    # 3. Video 39 (One Piece)
    print("\n" + "#" * 60, flush=True)
    print("# 3/3: UPLOADING VIDEO 39 (One Piece What-If)", flush=True)
    print("#" * 60, flush=True)
    vid39 = upload_video_project(
        "Video 39",
        privacy_status="public",
        first_comment="Is Boa Hancock the ultimate pirate waifu for funding Luffy's 500-ton meat tab?! 🍖🐍 Drop your thoughts below! 👇🔥"
    )
    if vid39:
        print(f"\n[OK] Video 39 uploaded successfully! (https://youtu.be/{vid39})", flush=True)
    else:
        print(f"\n[FAILED] Video 39 upload failed.", flush=True)
        sys.exit(1)

    print("\n" + "=" * 60, flush=True)
    print("[ALL DONE] All 3 videos have been published to YouTube!", flush=True)
    print("=" * 60, flush=True)

if __name__ == '__main__':
    main()
