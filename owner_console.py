import sqlite3
from pathlib import Path
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
import os
import re
import sys
import shlex

PROJECT_ROOT = Path(__file__).parent.resolve()

# Load .env before reading VENUE_DB_PATH, so this console and mcp_server
# (which loads .env on import) always open the same database.
from dotenv import load_dotenv  # noqa: E402

load_dotenv(PROJECT_ROOT / ".env")
DB_PATH = Path(os.environ.get("VENUE_DB_PATH") or PROJECT_ROOT / "data" / "venue.db")

def _get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def list_pending():
    print("\n--- PENDING APPROVALS ---")
    try:
        conn = _get_connection()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT a.id as approval_id, a.requested_at, p.id as post_id, p.platform, p.caption, p.image_path, p.scheduled_datetime
            FROM approvals a
            JOIN scheduled_posts p ON a.item_id = p.id
            WHERE a.status = 'pending' AND a.item_type = 'post'
            ORDER BY a.requested_at ASC
            """
        )
        rows = cur.fetchall()
        
        if not rows:
            print("No pending approvals found.")
            return

        for r in rows:
            print(f"\n[Approval ID: {r['approval_id']}] Requested: {r['requested_at']}")
            print(f"  Platform: {r['platform'].upper()} | Scheduled for: {r['scheduled_datetime']}")
            print(f"  Image:    {r['image_path']}")
            print(f"  Caption:  {r['caption']}")
    except Exception as e:
        print(f"Error fetching approvals: {e}")
    finally:
        if 'conn' in locals():
            conn.close()

def decide_approval(approval_id: int, decision: str, reason: str):
    try:
        conn = _get_connection()
        cur = conn.cursor()
        
        cur.execute("SELECT * FROM approvals WHERE id = ? AND status = 'pending'", (approval_id,))
        approval = cur.fetchone()
        
        if not approval:
            print(f"Error: Pending approval ID {approval_id} not found.")
            return

        # The decision only applies to a post still waiting for it. A post
        # that was cancelled (or otherwise moved on) must not be revived.
        post_id = approval["item_id"]
        cur.execute("SELECT status FROM scheduled_posts WHERE id = ?", (post_id,))
        post = cur.fetchone()
        if not post or post["status"] != "pending_approval":
            current = post["status"] if post else "missing"
            now = datetime.now(ZoneInfo("Australia/Sydney")).replace(tzinfo=None).isoformat()
            cur.execute("UPDATE approvals SET status = 'rejected', decided_at = ?, decided_by = 'system', note = 'Post no longer pending approval' WHERE id = ?", (now, approval_id))
            conn.commit()
            print(f"Error: Post {post_id} is '{current}', not 'pending_approval'. Approval {approval_id} closed.")
            return

        now = datetime.now(ZoneInfo("Australia/Sydney")).replace(tzinfo=None).isoformat()

        cur.execute(
            "UPDATE approvals SET status = ?, decided_at = ?, decided_by = 'owner', note = ? WHERE id = ?",
            (decision, now, reason, approval_id)
        )

        # Cascade to the post, guarded on its status as well.
        if decision == 'approved':
            cur.execute(
                "UPDATE scheduled_posts SET status = 'approved' WHERE id = ? AND status = 'pending_approval'",
                (post_id,),
            )
            print(f"Approval {approval_id} APPROVED. Post {post_id} is ready to be published.")
        else:
            cur.execute(
                "UPDATE scheduled_posts SET status = 'rejected', rejection_reason = ? "
                "WHERE id = ? AND status = 'pending_approval'",
                (reason, post_id),
            )
            print(f"Approval {approval_id} REJECTED. Post {post_id} status updated to rejected.")

        conn.commit()
    except Exception as e:
        print(f"Database error: {e}")
    finally:
        if 'conn' in locals():
            conn.close()

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _clean(text) -> str:
    """Customer text can carry terminal escape sequences; never print them raw."""
    return _CONTROL_CHARS.sub("", str(text or ""))


def list_dm_drafts():
    from mcp_server import server

    drafts = server.owner_list_dm_drafts()
    if not drafts:
        print("No DM replies waiting.")
        return
    for d in drafts:
        print(f"\n[Draft {d['id']}] thread {_clean(d['thread_id'])} ({_clean(d['customer_handle'])})")
        print(f"  Customer: {_clean(d['customer_message'])}")
        print(f"  Reply:    {_clean(d['message_text'])}")


def send_dm_draft(draft_id: int):
    from mcp_server import server

    result = server.owner_send_dm_draft(draft_id)
    if "error" in result:
        print(f"Error: {result['error']}")
    else:
        mode = " (simulated)" if result.get("simulated") else ""
        print(f"Draft {draft_id} SENT{mode}.")


def discard_dm_draft(draft_id: int):
    from mcp_server import server

    result = server.owner_discard_dm_draft(draft_id)
    print(f"Error: {result['error']}" if "error" in result else f"Draft {draft_id} DISCARDED.")


def main():
    print("Welcome to the Innoviz Crown Owner Console")
    print("Commands:")
    print("  list                       - Show pending approvals")
    print("  approve <id> [note]        - Approve a post")
    print("  reject <id> <reason>       - Reject a post")
    print("  dms                        - Show DM replies waiting to be sent")
    print("  send <draft id>            - Send a drafted DM reply")
    print("  discard <draft id>         - Discard a drafted DM reply")
    print("  quit / exit                - Exit console")
    
    while True:
        try:
            cmd_line = input("\nowner> ").strip()
            if not cmd_line:
                continue
                
            parts = shlex.split(cmd_line)
            cmd = parts[0].lower()
            
            if cmd in ("quit", "exit"):
                print("Goodbye.")
                break
            elif cmd == "list":
                list_pending()
            elif cmd in ("approve", "reject"):
                if len(parts) < 2:
                    print(f"Usage: {cmd} <id> [{ 'note' if cmd == 'approve' else 'reason' }]")
                    continue
                try:
                    approval_id = int(parts[1])
                except ValueError:
                    print("Error: ID must be a number.")
                    continue
                
                reason = " ".join(parts[2:]) if len(parts) > 2 else ""
                
                if cmd == "reject" and not reason:
                    print("Error: A reason is required when rejecting.")
                    continue
                    
                decide_approval(approval_id, f"{cmd}d", reason) # 'approved' or 'rejected'
            elif cmd == "dms":
                list_dm_drafts()
            elif cmd in ("send", "discard"):
                if len(parts) < 2 or not parts[1].isdigit():
                    print(f"Usage: {cmd} <draft id>")
                    continue
                (send_dm_draft if cmd == "send" else discard_dm_draft)(int(parts[1]))
            else:
                print(f"Unknown command: {cmd}")
        except KeyboardInterrupt:
            print("\nGoodbye.")
            break
        except Exception as e:
            print(f"Error: {e}")

if __name__ == "__main__":
    main()
