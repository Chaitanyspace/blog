from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

# --- Connection setup ---
url = URL.create(
    "mysql+pymysql",
    username="root",
    password="chaitany@1",
    host="localhost",         # use localhost
    port=3306,
    database="BookmarkBlog",  # exact case
)

engine = create_engine(url, pool_pre_ping=True)

# --- Cleanup ---
with engine.begin() as conn:
    print("⚠️ Deleting all bookmark-tag links...")
    conn.execute(text("DELETE FROM bookmarktags"))

    print("⚠️ Deleting all bookmarks...")
    conn.execute(text("DELETE FROM bookmarks"))

    print("⚠️ Deleting all tags...")
    conn.execute(text("DELETE FROM tags"))

print("✅ Cleanup complete. Database is now empty.")
