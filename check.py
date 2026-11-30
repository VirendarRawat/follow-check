import json
import subprocess

USERNAME = "VirendarRawat"
WHITELIST = {"claude", "PacktPublishing"}
AUTO_UNFOLLOW = False  # Keep False first to inspect; set True to unfollow non-mutuals


def gh_paginate(endpoint: str) -> list:
    out = subprocess.check_output(["gh", "api", "--paginate", endpoint], text=True)
    items = []
    decoder = json.JSONDecoder()
    idx = 0
    text = out.strip()
    while idx < len(text):
        while idx < len(text) and text[idx].isspace():
            idx += 1
        if idx >= len(text):
            break
        chunk, next_idx = decoder.raw_decode(text, idx)
        if isinstance(chunk, list):
            items.extend(chunk)
        idx = next_idx
    return items


def check_follows_back(target_user: str) -> bool:
    res = subprocess.run(
        ["gh", "api", "-i", f"users/{target_user}/following/{USERNAME}"],
        capture_output=True,
        text=True,
    )
    first_line = res.stdout.splitlines()[0] if res.stdout.splitlines() else ""
    return " 204 " in first_line


def main():
    followers = {u["login"].lower() for u in gh_paginate(f"users/{USERNAME}/followers")}
    following_map = {
        u["login"].lower(): u["login"]
        for u in gh_paginate(f"users/{USERNAME}/following")
    }
    whitelist_lower = {w.lower() for w in WHITELIST}

    candidates = sorted(
        orig_login
        for low_login, orig_login in following_map.items()
        if low_login not in followers and low_login not in whitelist_lower
    )

    print(f"Followers: {len(followers)} | Following: {len(following_map)}")
    print(f"Whitelisted kept: {sorted(WHITELIST)}")
    print("Non-mutuals outside whitelist:", candidates or "None")

    for user in candidates:
        follows_back = check_follows_back(user)
        status_label = "Follows you back" if follows_back else "Does NOT follow you back (404)"
        print(f"  - {user}: {status_label}")

        if AUTO_UNFOLLOW and not follows_back:
            subprocess.run(
                ["gh", "api", "-X", "DELETE", f"user/following/{user}"],
                check=True,
            )
            print(f"    -> Unfollowed {user}")


if __name__ == "__main__":
    main()