# app_streamlit.py
import os
import requests
import streamlit as st
from datetime import datetime

# --- Config / Env ---
# In prod, set API_BASE env (e.g. https://bookmark-api.onrender.com)
API_BASE = os.getenv("API_BASE") or f"http://localhost:{os.getenv('API_PORT', '8000')}"

st.set_page_config(page_title="Bookmark Blog", layout="wide")
st.title("🔖 Bookmark Blog")

# Optional: hide Streamlit chrome for a cleaner app look
st.markdown("""
<style>
[data-testid="stToolbar"] { display: none !important; }
header, footer, #MainMenu { visibility: hidden; }
.card {
  border: 1px solid #eaeaea;
  border-radius: 14px;
  padding: 18px 20px;
  margin: 10px 0 18px 0;
  background: #fff;
  box-shadow: 0 1px 2px rgba(0,0,0,0.04);
  transition: box-shadow .15s ease, transform .05s ease;
}
.card:hover { box-shadow: 0 8px 24px rgba(0,0,0,0.06); transform: translateY(-1px); }
.card-title a { text-decoration: none; color: #1757c2; font-weight: 700; font-size: 1.15rem; }
.card-desc { color: #5f6368; margin-top: 6px; }
.meta-row { color: #6b7280; font-size: 0.92rem; margin-top: 6px; display:flex; gap:8px; align-items:center;}
.meta-emoji { font-size: 1.05rem; }
.tag-chip {
  display: inline-block;
  background: #ecfdf5;
  color: #047857;
  border: 1px solid #a7f3d0;
  padding: 3px 8px;
  border-radius: 999px;
  font-size: 0.80rem;
  margin-right: 6px;
  margin-top: 8px;
}
.divider { border-top: 1px solid #eee; margin: 18px 0; }
.pagination { display:flex; justify-content: space-between; align-items:center; margin-top: 8px; }
.page-indicator { color:#6b7280; }
.badge { display:inline-block; padding:3px 8px; border-radius:999px; background:#eef2ff; color:#4338ca; font-size:12px; }
</style>
""", unsafe_allow_html=True)

# --- Requests helpers (with short timeout + nice errors) ---
DEFAULT_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "15"))

def api_get(path: str, **params):
    try:
        r = requests.get(f"{API_BASE}{path}", params=params, timeout=DEFAULT_TIMEOUT)
        r.raise_for_status()
        return r.json()
    except requests.exceptions.RequestException as e:
        raise RuntimeError(f"API GET {path} failed ({e})")

def api_post(path: str, json: dict):
    try:
        r = requests.post(f"{API_BASE}{path}", json=json, timeout=DEFAULT_TIMEOUT)
        r.raise_for_status()
        return r.json()
    except requests.exceptions.RequestException as e:
        raise RuntimeError(f"API POST {path} failed ({e})")

# --- URL normalizer (keeps pasted links as-is; adds http:// if no scheme) ---
def normalize_url(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return s
    if "://" not in s and not s.startswith(("mailto:", "ftp:", "file:")):
        return f"http://{s}"
    return s

# --- Dialog (Add Tag) ---
@st.dialog("Add a new tag")
def add_tag_dialog():
    name = st.text_input("Tag name", key="dlg_tag_name")
    c1, c2 = st.columns(2)
    if c1.button("Save", type="primary", use_container_width=True, key="dlg_save"):
        n = (name or "").strip()
        if not n:
            st.error("Enter a name")
            return
        try:
            api_post("/api/tags", {"name": n})
            # clear dialog state + refresh tag cache
            for k in ["dlg_tag_name"]:
                if k in st.session_state:
                    del st.session_state[k]
            st.session_state["_tags_cache"] = None
            st.success("Tag added")
            st.rerun()
        except Exception as e:
            st.error(f"Failed to add tag: {e}")
    if c2.button("Cancel", use_container_width=True, key="dlg_cancel"):
        st.rerun()

# --- Tags cache ---
def get_tags():
    if "_tags_cache" not in st.session_state or st.session_state["_tags_cache"] is None:
        try:
            st.session_state["_tags_cache"] = api_get("/api/tags")
        except Exception:
            st.session_state["_tags_cache"] = []
    return st.session_state["_tags_cache"]

# --- Defaults / state ---
DEFAULTS = {
    "search_q": "",
    "search_tag": "",
    "add_title": "",
    "add_url": "",
    "add_desc": "",
    "add_tags_multi": [],
    "page": 1,
    "page_size": 3,
    "last_signature": "",
}
for k, v in DEFAULTS.items():
    st.session_state.setdefault(k, v)

def clear_search():
    for k in ["search_q", "search_tag", "page"]:
        if k in st.session_state:
            del st.session_state[k]
    st.rerun()

def clear_add_form():
    for k in ["add_title", "add_url", "add_desc", "add_tags_multi"]:
        if k in st.session_state:
            del st.session_state[k]
    st.rerun()

# --- Header badges ---
st.caption(f"Backend: {API_BASE}  ·  <span class='badge'>v1</span>", unsafe_allow_html=True)

# =========================
#           TABS
# =========================
tab_search, tab_add_link, tab_add_tag = st.tabs(["Search", "Add Link", "Add Tag"])

# ------- Tab 1: Search -------
with tab_search:
    with st.form(key="search_form", clear_on_submit=False):
        c1, c2, c3, c4 = st.columns([3, 2, 1, 1])
        with c1:
            search = st.text_input(
                "Search title/description or tags (OR logic)",
                value=st.session_state.get("search_q", ""),
                key="search_q",
            )
        with c2:
            tag_names = [t["Name"] for t in get_tags()]
            filter_tag = st.selectbox(
                "Filter by tag (optional)",
                [""] + tag_names,
                index=([""] + tag_names).index(st.session_state.get("search_tag", "")) if st.session_state.get("search_tag", "") in ([""] + tag_names) else 0,
                key="search_tag",
            )
        with c3:
            submitted = st.form_submit_button("Search", use_container_width=True)
        with c4:
            cleared = st.form_submit_button("Clear", use_container_width=True)
            if cleared:
                clear_search()

    # Reset pagination when filters change
    signature = f"{st.session_state.get('search_q','')}|{st.session_state.get('search_tag','')}"
    if signature != st.session_state.get("last_signature", ""):
        st.session_state["page"] = 1
        st.session_state["last_signature"] = signature

    st.markdown("<div class='divider'></div>", unsafe_allow_html=True)

    # Fetch
    try:
        params = {}
        if st.session_state.get("search_q"):
            params["search"] = st.session_state["search_q"]
        if st.session_state.get("search_tag"):
            params["tag"] = st.session_state["search_tag"]
        all_data = api_get("/api/bookmarks", **params)
    except Exception as e:
        st.error(f"Load failed: {e}")
        all_data = []

    # Pagination
    page_size = st.session_state.get("page_size", 3)
    total = len(all_data)
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = max(1, min(st.session_state.get("page", 1), total_pages))
    start = (page - 1) * page_size
    end = start + page_size
    data = all_data[start:end]

    # Cards (single column)
    for item in data:
        title = item['Title']
        href = item['Url']
        desc = item.get('Description') or ""
        dt = item.get('CreatedAt')
        try:
            ts = datetime.fromisoformat(str(dt).replace("Z", ""))
            datestr = ts.strftime('%b %d, %Y %H:%M')
        except Exception:
            datestr = str(dt) if dt else ""

        tags_raw = item.get("Tags") or ""
        tag_html = "".join([f"<span class='tag-chip'>#{t.strip()}</span>" for t in tags_raw.split(",") if t.strip()])

        st.markdown(
            f"""
            <div class="card">
              <div class="card-title"><a href="{href}" target="_blank" rel="noopener noreferrer">{title}</a></div>
              {'<div class="card-desc">'+desc+'</div>' if desc else ''}
              <div class="meta-row"><span class="meta-emoji">📅</span> <span>{datestr}</span></div>
              <div>{tag_html}</div>
            </div>
            """,
            unsafe_allow_html=True
        )

    # Pagination controls
    st.markdown("<div class='pagination'>", unsafe_allow_html=True)
    cprev, cinfo, cnext = st.columns([1,4,1])
    with cprev:
        if st.button("« Prev", disabled=(page <= 1)):
            st.session_state["page"] = max(1, page - 1)
            st.rerun()
    with cinfo:
        st.markdown(f"<div class='page-indicator'>Page {page} of {total_pages} · {total} item(s)</div>", unsafe_allow_html=True)
    with cnext:
        if st.button("Next »", disabled=(page >= total_pages)):
            st.session_state["page"] = min(total_pages, page + 1)
            st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

# ------- Tab 2: Add Link -------
with tab_add_link:
    st.subheader("Add a link")

    with st.form(key="add_form", clear_on_submit=False):
        f1, f2 = st.columns([2, 2])
        title = f1.text_input("Title", value=st.session_state.get("add_title", ""), key="add_title")
        raw_url = f2.text_input("URL", value=st.session_state.get("add_url", ""), key="add_url")
        description = st.text_area("Description", value=st.session_state.get("add_desc", ""), key="add_desc")

        tag_names = [t["Name"] for t in get_tags()]
        col_tags_a, col_tags_b = st.columns([4, 1])
        with col_tags_a:
            sel_tags = st.multiselect(
                "Tags (searchable)",
                options=tag_names,
                default=st.session_state.get("add_tags_multi", []),
                placeholder="Type to search tags…",
                key="add_tags_multi",
            )
        with col_tags_b:
            st.write("")
            if st.form_submit_button("Add Tag", help="Create a new tag"):
                add_tag_dialog()

        submit_link = st.form_submit_button("Save link", type="primary")
        if submit_link:
            if not title.strip():
                st.error("Title is required")
            else:
                url = normalize_url(raw_url)
                payload = {
                    "title": title.strip(),
                    "url": url,
                    "description": (description.strip() or None),
                    "tags": sel_tags,
                }
                try:
                    api_post("/api/bookmarks", payload)
                    st.success("Saved!")
                    clear_add_form()  # safe reset (reruns)
                except Exception as e:
                    st.error(f"Save failed: {e}")

# ------- Tab 3: Add Tag -------
with tab_add_tag:
    st.subheader("Create a new tag")
    st.caption("Use this to add tags before creating links, or use the button in the Add Link tab.")
    if st.button("Open Add Tag popup", type="primary", key="open_add_tag_from_tab"):
        add_tag_dialog()
