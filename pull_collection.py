#!/usr/bin/env python3
"""Download an Instagram saved collection by collection_id.

Usage: python3 pull_collection.py <collection_id> <target_dirname>
Example: python3 pull_collection.py 17964371631115122 weight_loss_clinic
"""
import json
import sys

import instaloader

from config import SESSION_USERNAME, DOWNLOADS_DIR


def main():
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    collection_id, target = sys.argv[1], sys.argv[2]

    L = instaloader.Instaloader(
        download_video_thumbnails=True,
        download_geotags=False,
        download_comments=False,
        save_metadata=True,
        post_metadata_txt_pattern="",
        dirname_pattern=str(DOWNLOADS_DIR / "{target}"),
    )
    L.load_session_from_file(SESSION_USERNAME)

    followers_path = DOWNLOADS_DIR / target / "followers.json"
    followers_path.parent.mkdir(parents=True, exist_ok=True)
    followers_cache = {}
    if followers_path.exists():
        followers_cache = json.loads(followers_path.read_text())

    shortcodes = []
    next_max_id = None
    page = 0
    while True:
        page += 1
        params = {"max_id": next_max_id} if next_max_id else {}
        data = L.context.get_iphone_json(
            f"api/v1/feed/collection/{collection_id}/", params
        )
        page_items = data.get("items", [])
        print(f"[page {page}] {len(page_items)} items")
        for item in page_items:
            media = item.get("media", item)
            code = media.get("code")
            if code:
                shortcodes.append(code)
        if not data.get("more_available"):
            break
        next_max_id = data.get("next_max_id")
        if not next_max_id:
            break

    print(f"[total] {len(shortcodes)} shortcodes")

    ok = fail = 0
    for code in shortcodes:
        try:
            post = instaloader.Post.from_shortcode(L.context, code)
            L.download_post(post, target=target)
            owner = post.owner_username
            if owner not in followers_cache or followers_cache.get(owner) is None:
                try:
                    d = L.context.get_iphone_json(
                        "api/v1/users/web_profile_info/", {"username": owner}
                    )
                    count = (
                        d.get("data", {}).get("user", {})
                         .get("edge_followed_by", {}).get("count")
                    )
                    followers_cache[owner] = count
                    followers_path.write_text(json.dumps(followers_cache, indent=2))
                    print(f"  followers[{owner}] = {count}")
                except Exception as e:
                    print(f"  [followers skip] {owner}: {e}", file=sys.stderr)
                    followers_cache.setdefault(owner, None)
                    followers_path.write_text(json.dumps(followers_cache, indent=2))
            ok += 1
        except Exception as e:
            fail += 1
            print(f"[skip] {code}: {type(e).__name__}: {e}", file=sys.stderr)

    print(f"[done] ok={ok} fail={fail} target={DOWNLOADS_DIR / target}/")


if __name__ == "__main__":
    main()
