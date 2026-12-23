import os
import sqlite3

# Store the SQLite database file right next to this script so it works
# no matter which folder you launch uvicorn or seed.py from.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "creatorboard.db")


# Opens a connection to the local SQLite database file and enables two helpful
# defaults: dict-style column access (sqlite3.Row) and foreign key enforcement
# so broken user/campaign references are rejected by the database itself.
def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


# Creates all four core CreatorBoard tables if they do not exist yet.
# Running this on startup and in seed.py is safe because every statement uses
# CREATE TABLE IF NOT EXISTS, so existing data is never wiped out.
def init_db():
    conn = get_connection()
    cursor = conn.cursor()

    # 1. Users table: holds login credentials and role for both creators and brands.
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('creator', 'brand')),
            created_at TEXT NOT NULL
        );
        """
    )

    # 2. Creator profiles table: structured LinkedIn-style stats for a creator user.
    # Each creator can have at most one profile row (user_id is UNIQUE).
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS creator_profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL UNIQUE,
            handle TEXT NOT NULL,
            platform TEXT NOT NULL CHECK (platform IN ('YouTube', 'Instagram', 'X')),
            niche TEXT NOT NULL,
            sub_niche TEXT DEFAULT '',
            audience_region TEXT NOT NULL,
            followers INTEGER NOT NULL CHECK (followers >= 0),
            engagement_rate REAL NOT NULL CHECK (engagement_rate >= 0),
            rate_min INTEGER NOT NULL CHECK (rate_min >= 0),
            rate_max INTEGER NOT NULL CHECK (rate_max >= 0),
            summary TEXT DEFAULT '',
            verification_status TEXT NOT NULL DEFAULT 'self_reported'
                CHECK (verification_status IN ('self_reported', 'sample_verified')),
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        );
        """
    )

    # 3. Campaigns table: upcoming brand sponsorship opportunities creators apply to.
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS campaigns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            brand_user_id INTEGER NOT NULL,
            brand_name TEXT NOT NULL,
            title TEXT NOT NULL,
            niche TEXT NOT NULL,
            target_region TEXT NOT NULL,
            min_followers INTEGER NOT NULL CHECK (min_followers >= 0),
            max_followers INTEGER NOT NULL CHECK (max_followers >= 0),
            budget INTEGER NOT NULL CHECK (budget >= 0),
            deadline TEXT NOT NULL,
            deliverable_format TEXT NOT NULL,
            brief TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (brand_user_id) REFERENCES users (id) ON DELETE CASCADE
        );
        """
    )

    # 4. Applications table: links a creator to a campaign with a pitch note.
    # The UNIQUE(campaign_id, creator_user_id) rule prevents duplicate applications.
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            campaign_id INTEGER NOT NULL,
            creator_user_id INTEGER NOT NULL,
            pitch_note TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'applied'
                CHECK (status IN ('applied', 'shortlisted', 'accepted', 'rejected')),
            created_at TEXT NOT NULL,
            UNIQUE (campaign_id, creator_user_id),
            FOREIGN KEY (campaign_id) REFERENCES campaigns (id) ON DELETE CASCADE,
            FOREIGN KEY (creator_user_id) REFERENCES users (id) ON DELETE CASCADE
        );
        """
    )

    conn.commit()
    conn.close()
