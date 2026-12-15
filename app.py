"""
app.py
------
Gradio web UI for the Innoviz Crown business agent system. Designed to run
locally (`python app.py`) or deployed to Hugging Face Spaces (free CPU tier).

Three tabs:
  1. Chat            - talk to the orchestrator agent (ADK Runner + InMemorySessionService),
                        one session per browser tab, with a trace panel for the last turn.
  2. Owner approval   - the owner_console.py workflow as a UI: approve/reject posts
                         pending_approval. No LLM involved - direct SQLite reads/writes.
  3. About            - architecture, approval gate, security model, and deployment notes.

Config is read from the environment (GOOGLE_API_KEY, HF_TOKEN, AGENT_MODEL) - Spaces
injects secrets as env vars; python-dotenv loads a local .env for local development.

Deployment guards:
  APP_USERNAME / APP_PASSWORD - login for the whole app. Required on a Space
                                (SPACE_ID is set there): it will not start without them.
  AGENT_MAX_LLM_CALLS          - model calls allowed per chat turn (default 30).
"""

from __future__ import annotations

import importlib.util
import logging
import math
import re
import socket
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any

import gradio as gr
import httpx
from dotenv import load_dotenv

import chat_images
import owner_bookings_ui

PROJECT_ROOT = Path(__file__).parent.resolve()
load_dotenv(PROJECT_ROOT / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("app")

import os  # noqa: E402  (after load_dotenv, so .env values are visible below)

# VENUE_DB_PATH lets tests (or a deployment) use another database file.
DB_PATH = Path(os.environ.get("VENUE_DB_PATH") or PROJECT_ROOT / "data" / "venue.db")
GITHUB_URL = "https://github.com/brucenguyen0302-code/vr-games-ai-agent"

GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY")
HF_TOKEN = os.environ.get("HF_TOKEN")
AGENT_MODEL = os.environ.get("AGENT_MODEL", "gemini-3.1-flash-lite")

_VENUE_TZ = ZoneInfo("Australia/Sydney")  # AEST/AEDT, same clock as mcp_server.py

# ADK's default is 500 model calls per run. The heaviest eval scenario needs
# 16, so 30 leaves room while stopping an agent stuck in a loop early.
DEFAULT_MAX_LLM_CALLS = 30


def gradio_allowed_paths() -> list[str]:
    """Folders the browser may load files from: generated images only."""
    return [str(PROJECT_ROOT / chat_images.GENERATED_DIR)]


def auth_from_env() -> tuple[str, str] | None:
    """Login for the app, from APP_USERNAME and APP_PASSWORD.

    None (no login) is allowed only off Spaces. On a Space (SPACE_ID is set),
    or when only one of the two is set, refuse to start: a public app with
    the owner tab open to anyone is worse than no app.
    """
    user = os.environ.get("APP_USERNAME", "").strip()
    password = os.environ.get("APP_PASSWORD", "")
    if user and password:
        return (user, password)
    if user or password:
        raise RuntimeError("Set both APP_USERNAME and APP_PASSWORD, or neither (local use only).")
    if os.environ.get("SPACE_ID"):
        raise RuntimeError(
            "Refusing to start a Hugging Face Space without a login: set the "
            "APP_USERNAME and APP_PASSWORD secrets in the Space settings."
        )
    return None


def run_config():
    """Per-turn limits for the ADK runner."""
    from google.adk.agents.run_config import RunConfig

    return RunConfig(max_llm_calls=int(os.environ.get("AGENT_MAX_LLM_CALLS", DEFAULT_MAX_LLM_CALLS)))

logger.info(
    "Storage: %s. On Hugging Face Spaces (free tier) this directory is EPHEMERAL - "
    "it resets to the seed fixture on every Space restart.",
    DB_PATH,
)
if not GOOGLE_API_KEY:
    logger.warning("GOOGLE_API_KEY is not set - the Chat tab will not be able to reach the model.")
if not HF_TOKEN:
    logger.warning("HF_TOKEN is not set - image generation will fall back to a local mock image.")


# ---------------------------------------------------------------------------
# Startup: seed the database if it doesn't exist yet (import, don't shell out)
# ---------------------------------------------------------------------------

def _ensure_db() -> None:
    if DB_PATH.exists():
        logger.info("Found existing database at %s - skipping seed.", DB_PATH)
        return
    logger.warning(
        "No database found at %s - seeding from data/init_db.py now. "
        "NOTE: this data is EPHEMERAL - data/venue.db is not committed to git, so on "
        "Hugging Face Spaces it will be recreated from this same seed fixture every "
        "time the Space restarts. Anything written during this session (bookings, "
        "approvals, scheduled posts) will be lost on restart.",
        DB_PATH,
    )
    spec = importlib.util.spec_from_file_location("_venue_init_db", PROJECT_ROOT / "data" / "init_db.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    # init_db.py has its own DB_PATH (data/venue.db). Point it at ours, or the
    # seed overwrites data/venue.db instead of creating the file checked above.
    module.DB_PATH = str(DB_PATH)
    module.main()


_ensure_db()


# ---------------------------------------------------------------------------
# Tab 1 - Chat (orchestrator agent via ADK Runner)
# ---------------------------------------------------------------------------

APP_NAME = "innoviz_crown_ui"
_CHAT_USER_ID = "web_user"

_runner: Any = None
_session_service: Any = None
_agent_init_error: str | None = None


def _get_runner() -> Any:
    """Lazily build the orchestrator agent + Runner once, reused across all
    browser sessions (each session is distinguished by ADK session_id, not
    by a separate Runner/agent instance)."""
    global _runner, _session_service, _agent_init_error
    if _runner is not None or _agent_init_error is not None:
        return _runner
    try:
        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService

        from agents.orchestrator.agent import create_orchestrator_agent

        root_agent = create_orchestrator_agent()
        _session_service = InMemorySessionService()
        _runner = Runner(agent=root_agent, app_name=APP_NAME, session_service=_session_service)
        logger.info("Orchestrator agent initialised (model=%s).", AGENT_MODEL)
    except Exception as exc:  # noqa: BLE001 - surfaced to the UI, not swallowed
        logger.exception("Failed to initialise the orchestrator agent")
        _agent_init_error = str(exc)
    return _runner


def _quota_details(exc: Exception) -> tuple[str, int | None]:
    """Which quota a 429 hit and how many seconds to wait ('' / None if not given)."""
    body = getattr(exc, "details", None)
    items = body.get("error", {}).get("details", []) if isinstance(body, dict) else []
    quota_id, retry_s = "", None
    for item in items or []:
        kind = str(item.get("@type", ""))
        if kind.endswith("QuotaFailure"):
            ids = [v.get("quotaId", "") for v in item.get("violations", [])]
            quota_id = next((q for q in ids if q), quota_id)
        elif kind.endswith("RetryInfo"):
            match = re.fullmatch(r"(\d+(?:\.\d+)?)s", str(item.get("retryDelay", "")))
            if match:
                retry_s = math.ceil(float(match.group(1)))
    return quota_id, retry_s


def _rate_limit_message(exc: Exception, now: datetime) -> str:
    """A daily quota resets in hours, not a minute: say which one was hit."""
    quota_id, retry_s = _quota_details(exc)
    if "PerDay" in quota_id:
        when = "at midnight Pacific time"
        if retry_s is not None:
            reset = now + timedelta(seconds=retry_s)
            if reset.second or reset.microsecond:
                reset = reset.replace(second=0, microsecond=0) + timedelta(minutes=1)
            when = f"around {reset:%H:%M} Sydney time"
        return (
            "⚠️ The AI model's free daily quota is used up, so replies will fail until it "
            f"resets {when}. Trying again before then will not help."
        )
    wait = f"about {retry_s} seconds" if retry_s is not None else "a minute"
    return f"⚠️ The AI model is rate-limited right now (free-tier quota hit). Please wait {wait} and try again."


def _friendly_api_error(exc: Exception, now: datetime | None = None) -> str:
    code = getattr(exc, "code", None)
    if code == 429:
        logger.warning("Model API quota hit: %s", _quota_details(exc))
        return _rate_limit_message(exc, now or datetime.now(_VENUE_TZ))
    if code in (401, 403):
        return "⚠️ The model API rejected the request - check that `GOOGLE_API_KEY` is valid."
    message = getattr(exc, "message", None) or str(exc)
    return f"⚠️ The AI model returned an error{f' ({code})' if code else ''}: {message}"


def _render_trace_line(event: Any) -> list[str]:
    """Extract tool calls and agent transfers (name + arguments) from one ADK event."""
    lines: list[str] = []
    parts = event.content.parts if event.content else []
    for part in parts:
        fc = getattr(part, "function_call", None)
        if fc:
            args = dict(fc.args or {})
            if fc.name == "transfer_to_agent":
                target = args.get("agent_name", "?")
                lines.append(f"- **`{event.author}`** transfers control → **`{target}`**")
            else:
                if args:
                    args_str = ", ".join(f"{k}={v!r}" for k, v in args.items())
                else:
                    args_str = "(no arguments)"
                lines.append(f"- **`{event.author}`** calls tool `{fc.name}`({args_str})")
    return lines


NETWORK_ERROR_MESSAGE = (
    "⚠️ I can't reach the AI service right now. Check the internet connection, "
    "then send your message again."
)


def _network_cause(exc: BaseException) -> BaseException | None:
    """The network error behind `exc`, following "raise ... from ..." links:
    ADK re-raises a lost connection as its own error."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, (httpx.TransportError, socket.gaierror, ConnectionError, TimeoutError)):
            return current
        current = current.__cause__ or current.__context__
    return None


def _is_network_error(exc: BaseException) -> bool:
    return _network_cause(exc) is not None


async def chat_respond(message: str, history: list[dict], session_id: str):
    message = (message or "").strip()
    if not message:
        return history, "", "_No turns yet._", session_id

    if not GOOGLE_API_KEY:
        history = history + [
            {"role": "user", "content": message},
            {
                "role": "assistant",
                "content": (
                    "⚠️ `GOOGLE_API_KEY` is not configured, so I can't reach the model. "
                    "Set it in this Space's secrets (or in a local `.env` file) and restart."
                ),
            },
        ]
        return history, "", "_No trace - `GOOGLE_API_KEY` is missing._", session_id

    runner = _get_runner()
    if runner is None:
        history = history + [
            {"role": "user", "content": message},
            {"role": "assistant", "content": f"⚠️ The agent system failed to start up: {_agent_init_error}"},
        ]
        return history, "", "_No trace - startup error._", session_id

    if await _session_service.get_session(app_name=APP_NAME, user_id=_CHAT_USER_ID, session_id=session_id) is None:
        await _session_service.create_session(app_name=APP_NAME, user_id=_CHAT_USER_ID, session_id=session_id)

    history = history + [{"role": "user", "content": message}]

    from google.genai import errors, types

    from google.adk.agents.invocation_context import LlmCallsLimitExceededError

    limits = run_config()
    trace_lines: list[str] = []
    final_text = ""
    images: list[Path] = []
    try:
        new_message = types.Content(role="user", parts=[types.Part.from_text(text=message)])
        async for event in runner.run_async(
            user_id=_CHAT_USER_ID, session_id=session_id, new_message=new_message, run_config=limits
        ):
            trace_lines.extend(_render_trace_line(event))
            images.extend(chat_images.images_in_event(event, PROJECT_ROOT))
            if event.content and event.content.parts:
                for part in event.content.parts:
                    if part.text:
                        final_text = part.text
    except LlmCallsLimitExceededError:
        logger.warning("Chat turn stopped at the limit of %d model calls", limits.max_llm_calls)
        history.append({
            "role": "assistant",
            "content": (
                f"⚠️ I stopped after {limits.max_llm_calls} model calls on this message, the limit "
                "that protects the API quota. Try a shorter or more specific request."
            ),
        })
        trace_md = "\n".join(trace_lines) if trace_lines else "_No trace available._"
        return history, "", trace_md, session_id
    except errors.APIError as exc:
        history.append({"role": "assistant", "content": _friendly_api_error(exc)})
        trace_md = "\n".join(trace_lines) if trace_lines else "_No tool calls recorded before the error._"
        return history, "", trace_md, session_id
    except Exception as exc:  # noqa: BLE001 - last-resort guard so a bad turn never crashes the UI
        if _is_network_error(exc):
            logger.warning("Could not reach the model API: %s", _network_cause(exc))
            history.append({"role": "assistant", "content": NETWORK_ERROR_MESSAGE})
            trace_md = "\n".join(trace_lines) if trace_lines else "_No trace available._"
            return history, "", trace_md, session_id
        logger.exception("Unexpected error handling a chat turn")
        history.append({"role": "assistant", "content": f"⚠️ Something went wrong: {exc}"})
        trace_md = "\n".join(trace_lines) if trace_lines else "_No trace available._"
        return history, "", trace_md, session_id

    history.append({"role": "assistant", "content": final_text or "(no response)"})
    history.extend(chat_images.image_message(image) for image in dict.fromkeys(images))
    trace_md = "\n".join(trace_lines) if trace_lines else "_No tool calls or transfers this turn._"
    return history, "", trace_md, session_id


CHAT_EXAMPLES = [
    "How much is the 360 Flight for 2 people?",
    "I'd like to book the VYBOX Large Booth for 6 people this Saturday at 7pm",
    "Check my unreplied Instagram DMs and draft replies",
    "Generate a promotional image for the VR Slide",
    "Schedule an Instagram post about VYBOX for Friday",
]


# ---------------------------------------------------------------------------
# Tab 2 - Owner approval (reproduces owner_console.py - no LLM involved)
# ---------------------------------------------------------------------------

def _get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _fetch_pending_posts() -> list[dict]:
    conn = _get_connection()
    try:
        cur = conn.execute(
            """
            SELECT a.id as approval_id, a.requested_at, p.id as post_id, p.platform,
                   p.caption, p.image_path, p.scheduled_datetime
            FROM approvals a
            JOIN scheduled_posts p ON a.item_id = p.id
            WHERE a.status = 'pending' AND a.item_type = 'post' AND p.status = 'pending_approval'
            ORDER BY a.requested_at ASC
            """
        )
        return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def _decide_approval(approval_id: int, decision: str, note: str) -> str:
    conn = _get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM approvals WHERE id = ? AND status = 'pending'", (approval_id,))
        approval = cur.fetchone()
        if not approval:
            return f"⚠️ Pending approval ID {approval_id} not found (already decided?)."

        # The decision only applies to a post still waiting for it. A post
        # that was cancelled (or otherwise moved on) must not be revived.
        post_id = approval["item_id"]
        cur.execute("SELECT status FROM scheduled_posts WHERE id = ?", (post_id,))
        post = cur.fetchone()
        if not post or post["status"] != "pending_approval":
            current = post["status"] if post else "missing"
            now = datetime.now(timezone.utc).astimezone(_VENUE_TZ).replace(tzinfo=None).isoformat()
            cur.execute("UPDATE approvals SET status = 'rejected', decided_at = ?, decided_by = 'system', note = 'Post no longer pending approval' WHERE id = ?", (now, approval_id))
            conn.commit()
            return f"⚠️ Post {post_id} is '{current}', not 'pending_approval'. Approval {approval_id} closed."

        now = datetime.now(timezone.utc).astimezone(_VENUE_TZ).replace(tzinfo=None).isoformat()
        cur.execute(
            "UPDATE approvals SET status = ?, decided_at = ?, decided_by = 'owner', note = ? WHERE id = ?",
            (decision, now, note, approval_id),
        )

        # Cascade to the post, guarded on its status as well.
        if decision == "approved":
            cur.execute(
                "UPDATE scheduled_posts SET status = 'approved' WHERE id = ? AND status = 'pending_approval'",
                (post_id,),
            )
            msg = f"✅ Approval {approval_id} APPROVED. Post {post_id} is ready to be published."
        else:
            cur.execute(
                "UPDATE scheduled_posts SET status = 'rejected', rejection_reason = ? "
                "WHERE id = ? AND status = 'pending_approval'",
                (note, post_id),
            )
            msg = f"❌ Approval {approval_id} REJECTED. Post {post_id} status updated to rejected."
        conn.commit()
        return msg
    except Exception as exc:  # noqa: BLE001
        return f"⚠️ Database error: {exc}"
    finally:
        conn.close()


def _format_datetime(value: str | None) -> str:
    """Render an ISO datetime string as 'YYYY-MM-DD HH:MM', dropping microseconds."""
    if not value:
        return ""
    try:
        return datetime.fromisoformat(value).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return value


def refresh_table():
    rows = _fetch_pending_posts()
    display = [
        [
            r["approval_id"],
            r["platform"],
            _format_datetime(r["scheduled_datetime"]),
            _format_datetime(r["requested_at"]),
            r["caption"],
        ]
        for r in rows
    ]
    return display, rows


def clear_selection():
    return None, None, "", ""


def on_row_select(rows: list[dict], evt: gr.SelectData):
    if not rows or evt.index is None:
        return None, None, "", ""
    idx = evt.index[0] if isinstance(evt.index, (list, tuple)) else evt.index
    if idx is None or idx >= len(rows):
        return None, None, "", ""
    row = rows[idx]
    image_path = row.get("image_path") or ""
    image_file = chat_images.resolve_generated(image_path, PROJECT_ROOT)
    image_value = str(image_file) if image_file else None
    return image_value, row["approval_id"], row["caption"], image_path


def approve_action(approval_id: float | None, note: str) -> str:
    if not approval_id:
        return "⚠️ Select a pending approval from the table first."
    return _decide_approval(int(approval_id), "approved", (note or "").strip())


def reject_action(approval_id: float | None, note: str) -> str:
    if not approval_id:
        return "⚠️ Select a pending approval from the table first."
    if not note or not note.strip():
        return "⚠️ A reason is required to reject a post."
    return _decide_approval(int(approval_id), "rejected", note.strip())


# DM replies drafted by sales_agent. Sending is a person's decision; the
# agent has no tool that sends (see mcp_server.server.owner_send_dm_draft).


def refresh_dm_drafts() -> list[list]:
    from mcp_server import server

    return [
        [d["id"], d["customer_handle"] or "", d["message_text"], d["customer_message"] or ""]
        for d in server.owner_list_dm_drafts()
    ]


def on_dm_row_select(evt: gr.SelectData) -> int | None:
    """Clicking a draft row fills in its ID, so the owner doesn't retype it."""
    row = evt.row_value
    if evt.index is None or not row:
        return None
    return int(row[0])


def send_dm_action(draft_id: float | None) -> str:
    if not draft_id:
        return "⚠️ Click a draft row or enter its ID first."
    from mcp_server import server

    result = server.owner_send_dm_draft(int(draft_id))
    if "error" in result:
        return f"⚠️ {result['error']}"
    return f"✅ Draft {int(draft_id)} sent" + (" (simulated)." if result.get("simulated") else ".")


def discard_dm_action(draft_id: float | None) -> str:
    if not draft_id:
        return "⚠️ Click a draft row or enter its ID first."
    from mcp_server import server

    result = server.owner_discard_dm_draft(int(draft_id))
    return f"⚠️ {result['error']}" if "error" in result else f"🗑️ Draft {int(draft_id)} discarded."


# ---------------------------------------------------------------------------
# Tab 3 - About
# ---------------------------------------------------------------------------

ABOUT_MD = f"""
## About this system

**Innoviz Crown Business Agent** is a multi-agent system (Google ADK) that automates
marketing content creation and customer engagement for Innoviz Crown, a real VR
entertainment venue in Australia.

### Architecture

- **`orchestrator`** - routes each request to the right specialist via ADK's
  `transfer_to_agent`. It has no tools of its own, so it structurally cannot
  invent a price, a booking, or a post.
- **`sales_agent`** - bookings, pricing, availability, and Instagram DM/comment
  triage. It is the only agent that touches untrusted external input (customer
  messages), and carries its own prompt-injection defenses.
- **`content_agent`** - a thin router to `image_agent` / `video_agent` for
  standalone creative assets, with no publishing involved.
- **`publishing_agent`** - plans, schedules, and (once approved) publishes
  social posts.

All of them call into a shared MCP tool server (`mcp_server/server.py`), which
is the only thing that touches the SQLite database (`data/venue.db`).

### The approval gate

No post reaches Instagram or TikTok without a human saying so:

```
schedule_post → status 'pending_approval' → request_approval
   → owner reviews (this tab, or owner_console.py)
   → approved / rejected → get_approval_status
   → only 'approved' lets publish_instagram_post / publish_tiktok_post succeed
```

This is enforced at **two layers**: the agent's instructions say never to
publish without approval, and - independently - the `publish_*` tools
themselves check the approval status in the database before doing anything,
regardless of what the model believes it's allowed to do.

### Security model

- Instagram DMs/comments are wrapped as `<untrusted_user_content>` and scanned
  for prompt-injection patterns *before* an agent reasons over them.
- Medium/high-severity messages are auto-flagged for owner review by the tool
  layer itself - deterministically, not left to the model to remember.
- Every write tool validates input length/characters and uses parameterized
  SQL (no string-built queries).
- A runtime output guard checks the model's final response against the tool
  calls it actually made this turn, and rewrites any "claimed but not
  performed" narration before it reaches the user.
- Rate limiting on image generation, DM replies, and publishing.

Full detail: **[{GITHUB_URL}]({GITHUB_URL})**

### ⚠️ Important notes about this deployment

- **The database is ephemeral on Hugging Face Spaces (free tier).**
  `data/venue.db` is not committed to git - every Space restart re-seeds it
  from `data/init_db.py`'s fixture data. Bookings, approvals, and posts made
  in this UI will be lost the next time the Space restarts.
- **Instagram/TikTok publishing is simulated.** Nothing is actually posted to
  a real social account from this demo unless the deployer has configured
  real `IG_USER_ID`/`IG_ACCESS_TOKEN` credentials - TikTok publishing is
  always simulated.
"""


# ---------------------------------------------------------------------------
# Build the Blocks app
# ---------------------------------------------------------------------------

def build_demo() -> gr.Blocks:
    with gr.Blocks(title="Innoviz Crown Business Agent") as demo:
        gr.Markdown("# 🎮 Innoviz Crown Business Agent")

        with gr.Tab("Chat"):
            if not GOOGLE_API_KEY:
                gr.Markdown(
                    "⚠️ **`GOOGLE_API_KEY` is not set.** The chat will not be able to reach the "
                    "model until it's configured (Space secrets, or a local `.env` file) and the "
                    "app is restarted."
                )
            session_id_state = gr.State(value=lambda: str(uuid.uuid4()))

            chatbot = gr.Chatbot(height=480, label="Innoviz Crown Assistant")
            with gr.Row():
                msg = gr.Textbox(
                    placeholder="Ask about pricing, bookings, DMs, content, or scheduling...",
                    label="Message",
                    scale=8,
                    autofocus=True,
                )
                send_btn = gr.Button("Send", variant="primary", scale=1)

            gr.Examples(examples=CHAT_EXAMPLES, inputs=msg, label="Example prompts")

            with gr.Accordion("🔍 Trace - tool calls & agent transfers (last turn)", open=False):
                trace_md = gr.Markdown("_No turns yet._")

            clear_btn = gr.Button("Clear conversation")

            chat_inputs = [msg, chatbot, session_id_state]
            chat_outputs = [chatbot, msg, trace_md, session_id_state]
            msg.submit(chat_respond, inputs=chat_inputs, outputs=chat_outputs)
            send_btn.click(chat_respond, inputs=chat_inputs, outputs=chat_outputs)

            def _new_conversation():
                return [], "_No turns yet._", str(uuid.uuid4())

            clear_btn.click(_new_conversation, outputs=[chatbot, trace_md, session_id_state])

        with gr.Tab("Owner approval"):
            gr.Markdown(
                "### Pending post approvals\n"
                "Approve or reject posts awaiting owner sign-off before they can be "
                "published. This mirrors `owner_console.py` exactly (same tables, same "
                "status transitions) - **no AI is involved on this tab.**"
            )
            refresh_btn = gr.Button("🔄 Refresh")
            pending_state = gr.State([])
            table = gr.Dataframe(
                headers=["ID", "Platform", "Scheduled (Sydney time)", "Requested At", "Caption"],
                datatype=["number", "str", "str", "str", "str"],
                column_widths=["70px", "100px", "170px", "170px", "auto"],
                interactive=False,
                wrap=True,
                label="Pending approvals",
            )

            with gr.Row():
                with gr.Column(scale=1):
                    image_preview = gr.Image(label="Image preview", interactive=False)
                with gr.Column(scale=2):
                    selected_id = gr.Number(label="Selected Approval ID", interactive=False)
                    full_caption = gr.Textbox(label="Full caption", interactive=False, lines=4)
                    image_path_box = gr.Textbox(label="Image path", interactive=False)

            note_box = gr.Textbox(label="Note / rejection reason (required to reject)")
            with gr.Row():
                approve_btn = gr.Button("✅ Approve", variant="primary")
                reject_btn = gr.Button("❌ Reject", variant="stop")
            action_status = gr.Markdown("")

            detail_outputs = [image_preview, selected_id, full_caption, image_path_box]

            refresh_btn.click(refresh_table, outputs=[table, pending_state]).then(
                clear_selection, outputs=detail_outputs
            )
            demo.load(refresh_table, outputs=[table, pending_state])
            table.select(on_row_select, inputs=[pending_state], outputs=detail_outputs)

            approve_btn.click(
                approve_action, inputs=[selected_id, note_box], outputs=[action_status]
            ).then(refresh_table, outputs=[table, pending_state]).then(
                clear_selection, outputs=detail_outputs
            )
            reject_btn.click(
                reject_action, inputs=[selected_id, note_box], outputs=[action_status]
            ).then(refresh_table, outputs=[table, pending_state]).then(
                clear_selection, outputs=detail_outputs
            )

            gr.Markdown(
                "### DM replies waiting to be sent\n"
                "sales_agent can only draft replies. Nothing reaches a customer until "
                "you send it here or with `send <id>` in `owner_console.py`."
            )
            dm_refresh_btn = gr.Button("🔄 Refresh DM drafts")
            dm_table = gr.Dataframe(
                # The reply the owner is about to send comes first, so it is
                # on screen without scrolling sideways.
                headers=["Draft ID", "Customer", "Drafted reply", "Customer message"],
                datatype=["number", "str", "str", "str"],
                column_widths=["8%", "14%", "48%", "30%"],  # fixed shares so long text wraps
                interactive=False,
                wrap=True,
                label="Pending DM replies",
            )
            dm_id = gr.Number(label="Draft ID (click a row, or type it)", precision=0)
            with gr.Row():
                dm_send_btn = gr.Button("📨 Send reply", variant="primary")
                dm_discard_btn = gr.Button("🗑️ Discard", variant="stop")
            dm_status = gr.Markdown("")

            dm_refresh_btn.click(refresh_dm_drafts, outputs=[dm_table])
            dm_table.select(on_dm_row_select, outputs=[dm_id])
            demo.load(refresh_dm_drafts, outputs=[dm_table])
            dm_send_btn.click(send_dm_action, inputs=[dm_id], outputs=[dm_status]).then(
                refresh_dm_drafts, outputs=[dm_table]
            )
            dm_discard_btn.click(discard_dm_action, inputs=[dm_id], outputs=[dm_status]).then(
                refresh_dm_drafts, outputs=[dm_table]
            )

            owner_bookings_ui.build_section(demo)

        with gr.Tab("About"):
            gr.Markdown(ABOUT_MD)

    return demo


demo = build_demo()

if __name__ == "__main__":
    demo.queue().launch(auth=auth_from_env(), allowed_paths=gradio_allowed_paths())
