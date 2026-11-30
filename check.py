import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

USERNAME = "VirendarRawat"
WHITELIST = {"claude", "PacktPublishing"}
GRACE_DAYS = 3
AUTO_UNFOLLOW = False  # Keep False first to verify proof; set True when ready
NOTIFY_MAC = True

BASE_DIR = Path(__file__).resolve().parent
STATE_FILE = BASE_DIR / "follow_state.json"
PROOF_LOG = BASE_DIR / "unfollow_proof.log"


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


def check_follows_back(target_user: str) -> tuple[bool, str]:
    res = subprocess.run(
        ["gh", "api", "-i", f"users/{target_user}/following/{USERNAME}"],
        capture_output=True,
        text=True,
    )
    lines = res.stdout.splitlines()
    status_line = lines[0].strip() if lines else "NO_RESPONSE"
    follows = " 204 " in f" {status_line} "
    return follows, status_line


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"users": {}}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def notify(title: str, message: str) -> None:
    if not NOTIFY_MAC:
        return
    safe_title = title.replace('"', '\\"')
    safe_msg = message.replace('"', '\\"')
    subprocess.run(
        [
            "osascript",
            "-e",
            f'display notification "{safe_msg}" with title "{safe_title}"',
        ],
        check=False,
    )


def append_proof(entry: dict) -> None:
    with PROOF_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def main():
    now = datetime.now(timezone.utc)
    state = load_state()
    users_state = state["users"]

    followers_raw = gh_paginate(f"users/{USERNAME}/followers")
    following_raw = gh_paginate(f"users/{USERNAME}/following")

    current_followers = {u["login"].lower(): u["login"] for u in followers_raw}
    current_following = {u["login"].lower(): u["login"] for u in following_raw}
    whitelist_lower = {w.lower() for w in WHITELIST}

    # Track anyone currently following you
    for low, orig in current_followers.items():
        rec = users_state.setdefault(low, {"login": orig})
        rec["login"] = orig
        rec["currently_follows_me"] = True
        rec["had_followed_me"] = True
        rec.setdefault("first_seen_follower_at", now.isoformat())
        rec["last_seen_follower_at"] = now.isoformat()

    # Mark anyone no longer in current followers as not currently following
    for low, rec in users_state.items():
        if low not in current_followers:
            rec["currently_follows_me"] = False

    # Track anyone you currently follow
    for low, orig in current_following.items():
        rec = users_state.setdefault(low, {"login": orig})
        rec["login"] = orig
        rec.setdefault("first_followed_by_me_at", now.isoformat())

    to_unfollow = []

    for low, orig in sorted(current_following.items(), key=lambda x: x[1].lower()):
        if low in whitelist_lower:
            continue

        rec = users_state[low]
        follows_back, status_line = check_follows_back(orig)
        followed_at = datetime.fromisoformat(rec["first_followed_by_me_at"])
        days_following = (now - followed_at).total_seconds() / 86400

        reason = None
        if rec.get("had_followed_me") and not follows_back:
            reason = "Followed you earlier, then unfollowed you"
        elif not follows_back and days_following >= GRACE_DAYS:
            reason = f"No follow-back after {days_following:.1f} days (grace: {GRACE_DAYS}d)"

        if reason:
            to_unfollow.append(
                {
                    "timestamp": now.isoformat(),
                    "target_user": orig,
                    "reason": reason,
                    "had_followed_me": bool(rec.get("had_followed_me")),
                    "follows_back_now": follows_back,
                    "api_status_check": status_line,
                    "days_following": round(days_following, 2),
                    "auto_unfollowed": False,
                }
            )

    print(
        f"Followers: {len(current_followers)} | Following: {len(current_following)} "
        f"| Whitelisted: {len(whitelist_lower)}"
    )
    print(f"Candidates to unfollow: {len(to_unfollow)}")

    unfollowed_names = []
    for item in to_unfollow:
        user = item["target_user"]
        print(
            f"  - {user}: {item['reason']} "
            f"[proof: {item['api_status_check']}, had_followed_me={item['had_followed_me']}]"
        )
        if AUTO_UNFOLLOW:
            subprocess.run(
                ["gh", "api", "-X", "DELETE", f"user/following/{user}"],
                check=True,
            )
            item["auto_unfollowed"] = True
            users_state.get(user.lower(), {}).pop("first_followed_by_me_at", None)
            unfollowed_names.append(user)
            print(f"    -> Unfollowed {user} (logged to {PROOF_LOG.name})")
        append_proof(item)

    save_state(state)

    if unfollowed_names:
        notify(
            "GitHub Follow Check",
            f"Unfollowed ({len(unfollowed_names)}): {', '.join(unfollowed_names[:4])}",
        )
    elif to_unfollow and not AUTO_UNFOLLOW:
        notify(
            "GitHub Follow Check (Dry Run)",
            f"Found {len(to_unfollow)} candidate(s). Proof saved in unfollow_proof.log.",
        )


if __name__ == "__main__":
    main()
