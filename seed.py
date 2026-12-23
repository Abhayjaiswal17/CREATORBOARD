from datetime import datetime, timezone

from app import hash_password
from database import get_connection, init_db


# Returns a consistent UTC timestamp string for newly seeded records.
# Matches the exact format used by app.py so dates look uniform in the UI.
def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# Inserts a user if the email does not exist yet, and returns that user's id.
# Checking first makes seed.py idempotent so running it twice never duplicates rows.
def get_or_create_user(conn, name: str, email: str, password: str, role: str) -> int:
    email_lower = email.strip().lower()
    existing = conn.execute(
        "SELECT id FROM users WHERE email = ?",
        (email_lower,),
    ).fetchone()
    if existing:
        return existing["id"]

    cursor = conn.execute(
        """
        INSERT INTO users (name, email, password_hash, role, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (name, email_lower, hash_password(password), role, now_iso()),
    )
    return cursor.lastrowid


# Inserts a creator profile only if that creator user does not have one yet.
# Leaves any edits the user later made through the UI completely untouched.
def seed_creator_profile(conn, user_id: int, profile: dict) -> bool:
    existing = conn.execute(
        "SELECT id FROM creator_profiles WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    if existing:
        return False

    conn.execute(
        """
        INSERT INTO creator_profiles (
            user_id, handle, platform, niche, sub_niche, audience_region,
            followers, engagement_rate, rate_min, rate_max, summary,
            verification_status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            profile["handle"],
            profile["platform"],
            profile["niche"],
            profile["sub_niche"],
            profile["audience_region"],
            profile["followers"],
            profile["engagement_rate"],
            profile["rate_min"],
            profile["rate_max"],
            profile["summary"],
            profile["verification_status"],
        ),
    )
    return True


# Inserts a campaign only when a matching title + brand_user_id is not present.
# Returns the campaign's id so sample applications can safely link to it.
def get_or_create_campaign(conn, brand_user_id: int, campaign: dict) -> int:
    existing = conn.execute(
        "SELECT id FROM campaigns WHERE brand_user_id = ? AND title = ?",
        (brand_user_id, campaign["title"]),
    ).fetchone()
    if existing:
        return existing["id"]

    cursor = conn.execute(
        """
        INSERT INTO campaigns (
            brand_user_id, brand_name, title, niche, target_region,
            min_followers, max_followers, budget, deadline,
            deliverable_format, brief, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            brand_user_id,
            campaign["brand_name"],
            campaign["title"],
            campaign["niche"],
            campaign["target_region"],
            campaign["min_followers"],
            campaign["max_followers"],
            campaign["budget"],
            campaign["deadline"],
            campaign["deliverable_format"],
            campaign["brief"],
            now_iso(),
        ),
    )
    return cursor.lastrowid


# Inserts a sample application only if the creator has not already applied to
# that campaign, matching the UNIQUE(campaign_id, creator_user_id) table rule.
def seed_application(
    conn, campaign_id: int, creator_user_id: int, pitch_note: str, status: str
) -> bool:
    existing = conn.execute(
        "SELECT id FROM applications WHERE campaign_id = ? AND creator_user_id = ?",
        (campaign_id, creator_user_id),
    ).fetchone()
    if existing:
        return False

    conn.execute(
        """
        INSERT INTO applications (
            campaign_id, creator_user_id, pitch_note, status, created_at
        ) VALUES (?, ?, ?, ?, ?)
        """,
        (campaign_id, creator_user_id, pitch_note, status, now_iso()),
    )
    return True


# Populates creatorboard.db with 2 demo brand accounts, 8 creator profiles,
# 5 upcoming campaigns, and 3 sample applications without duplicating records.
def seed_database():
    init_db()
    conn = get_connection()

    try:
        # 1. Seed 2 demo brand accounts.
        pulse_id = get_or_create_user(
            conn, "PulseGear Audio", "hello@pulsegear.demo", "brand123", "brand"
        )
        finly_id = get_or_create_user(
            conn, "Finly App", "team@finlyapp.demo", "brand123", "brand"
        )

        # 2. Seed 8 creator users + structured profiles.
        creators_data = [
            {
                "name": "Maya Lin",
                "email": "maya@creator.demo",
                "handle": "@mayasetups",
                "platform": "YouTube",
                "niche": "Tech",
                "sub_niche": "Desk Setups & Audio Gear",
                "audience_region": "US",
                "followers": 48000,
                "engagement_rate": 5.4,
                "rate_min": 800,
                "rate_max": 1400,
                "summary": "Practical desk setup tours, mic tests, and honest wireless earbud comparisons for remote workers.",
                "verification_status": "self_reported",
            },
            {
                "name": "Rohan Mehta",
                "email": "rohan@creator.demo",
                "handle": "@rohanmoney",
                "platform": "YouTube",
                "niche": "Personal Finance",
                "sub_niche": "Investing for Beginners",
                "audience_region": "India",
                "followers": 62000,
                "engagement_rate": 6.1,
                "rate_min": 600,
                "rate_max": 1100,
                "summary": "Plain-English explainers on budgeting, index funds, and personal finance apps for young professionals.",
                "verification_status": "sample_verified",
            },
            {
                "name": "Elena Brooks",
                "email": "elena@creator.demo",
                "handle": "@elenamoves",
                "platform": "Instagram",
                "niche": "Fitness",
                "sub_niche": "Home Workouts & Mobility",
                "audience_region": "US",
                "followers": 35000,
                "engagement_rate": 4.8,
                "rate_min": 450,
                "rate_max": 900,
                "summary": "Short 20-minute apartment-friendly workouts and gear reviews focused on consistency.",
                "verification_status": "self_reported",
            },
            {
                "name": "Devon Carter",
                "email": "devon@creator.demo",
                "handle": "@devonplaysindie",
                "platform": "YouTube",
                "niche": "Gaming",
                "sub_niche": "Indie Reviews & Handhelds",
                "audience_region": "UK",
                "followers": 95000,
                "engagement_rate": 4.2,
                "rate_min": 1200,
                "rate_max": 2000,
                "summary": "Deep-dive indie game reviews and cozy handheld console setups.",
                "verification_status": "self_reported",
            },
            {
                "name": "Sofia Alvarez",
                "email": "sofia@creator.demo",
                "handle": "@sofiaskinnotes",
                "platform": "Instagram",
                "niche": "Skincare",
                "sub_niche": "Minimalist Routines",
                "audience_region": "Global",
                "followers": 28000,
                "engagement_rate": 7.2,
                "rate_min": 400,
                "rate_max": 750,
                "summary": "Simple, dermatologist-informed routines with high save rates on carousels and Reels.",
                "verification_status": "sample_verified",
            },
            {
                "name": "Kenji Sato",
                "email": "kenji@creator.demo",
                "handle": "@kenjibuilds",
                "platform": "X",
                "niche": "Productivity",
                "sub_niche": "Coding Habits & Tools",
                "audience_region": "Global",
                "followers": 21000,
                "engagement_rate": 3.9,
                "rate_min": 300,
                "rate_max": 650,
                "summary": "Daily threads on lightweight developer workflows, focus systems, and budgeting time.",
                "verification_status": "self_reported",
            },
            {
                "name": "Priya Nair",
                "email": "priya@creator.demo",
                "handle": "@priyagadgets",
                "platform": "Instagram",
                "niche": "Tech",
                "sub_niche": "Budget Gadgets & Everyday Carry",
                "audience_region": "India",
                "followers": 115000,
                "engagement_rate": 5.0,
                "rate_min": 900,
                "rate_max": 1600,
                "summary": "Fast-paced Reels testing affordable tech accessories under $100.",
                "verification_status": "self_reported",
            },
            {
                "name": "Liam O'Connor",
                "email": "liam@creator.demo",
                "handle": "@liamcarryon",
                "platform": "YouTube",
                "niche": "Travel",
                "sub_niche": "Solo Carry-On & Creator Gear",
                "audience_region": "UK",
                "followers": 41000,
                "engagement_rate": 5.8,
                "rate_min": 700,
                "rate_max": 1300,
                "summary": "Packing guides, city vlogs, and compact audio gear field tests from trains and cafés.",
                "verification_status": "self_reported",
            },
        ]

        creator_ids = {}
        profiles_added = 0
        for creator in creators_data:
            uid = get_or_create_user(
                conn, creator["name"], creator["email"], "creator123", "creator"
            )
            creator_ids[creator["email"]] = uid
            if seed_creator_profile(conn, uid, creator):
                profiles_added += 1

        # 3. Seed 5 upcoming campaigns across both demo brands.
        campaigns_data = [
            {
                "brand_user_id": pulse_id,
                "brand_name": "PulseGear Audio",
                "title": "PulseBuds Pro Launch Review",
                "niche": "Tech",
                "target_region": "US",
                "min_followers": 25000,
                "max_followers": 100000,
                "budget": 1200,
                "deadline": "2027-02-15",
                "deliverable_format": "1 YouTube integration (60-90s)",
                "brief": "We are launching PulseBuds Pro with adaptive call noise reduction. Looking for a real-world desk or commute mic test with honest pros and cons.",
            },
            {
                "brand_user_id": pulse_id,
                "brand_name": "PulseGear Audio",
                "title": "Desk Audio Setup Shorts",
                "niche": "Tech",
                "target_region": "Global",
                "min_followers": 15000,
                "max_followers": 80000,
                "budget": 850,
                "deadline": "2027-03-01",
                "deliverable_format": "2 Instagram Reels or YouTube Shorts",
                "brief": "Show a clean before-and-after audio upgrade featuring our compact USB mic in a realistic home workspace.",
            },
            {
                "brand_user_id": finly_id,
                "brand_name": "Finly App",
                "title": "Zero-Fee Investing Walkthrough",
                "niche": "Personal Finance",
                "target_region": "India",
                "min_followers": 30000,
                "max_followers": 120000,
                "budget": 950,
                "deadline": "2027-02-20",
                "deliverable_format": "1 dedicated YouTube walkthrough",
                "brief": "Walk first-time investors through setting up a simple monthly SIP goal inside Finly with clear risk disclaimers.",
            },
            {
                "brand_user_id": finly_id,
                "brand_name": "Finly App",
                "title": "30-Day Budget Reset Challenge",
                "niche": "Productivity",
                "target_region": "Global",
                "min_followers": 10000,
                "max_followers": 60000,
                "budget": 550,
                "deadline": "2027-03-10",
                "deliverable_format": "3-post X thread + Day 30 recap",
                "brief": "Share how you track weekly subscriptions and small expenses in under 5 minutes every Sunday using Finly templates.",
            },
            {
                "brand_user_id": pulse_id,
                "brand_name": "PulseGear Audio",
                "title": "Creator Travel Mic Field Test",
                "niche": "Travel",
                "target_region": "UK",
                "min_followers": 20000,
                "max_followers": 90000,
                "budget": 1000,
                "deadline": "2027-03-25",
                "deliverable_format": "1 YouTube vlog segment (90s)",
                "brief": "Test our clip-on wireless mic outdoors on a windy city walk or train station platform and share unedited audio samples.",
            },
        ]

        campaign_ids = {}
        for camp in campaigns_data:
            cid = get_or_create_campaign(conn, camp["brand_user_id"], camp)
            campaign_ids[camp["title"]] = cid

        # 4. Seed 3 sample applications connecting creators to campaigns.
        apps_added = 0
        sample_apps = [
            (
                campaign_ids["PulseBuds Pro Launch Review"],
                creator_ids["maya@creator.demo"],
                "Hi PulseGear team! I run a weekly desk setup channel (48K subs, US-heavy audience) and can include a side-by-side Zoom call mic test against AirPods Pro.",
                "shortlisted",
            ),
            (
                campaign_ids["Zero-Fee Investing Walkthrough"],
                creator_ids["rohan@creator.demo"],
                "Would love to film a step-by-step beginner SIP walkthrough for my Indian audience. Happy to include your exact disclosure language and pinned link.",
                "applied",
            ),
            (
                campaign_ids["30-Day Budget Reset Challenge"],
                creator_ids["kenji@creator.demo"],
                "My X audience loves simple Sunday reset checklists. I can break down a 5-minute expense audit workflow with screenshots from Finly.",
                "accepted",
            ),
        ]

        for cid, uid, pitch, status in sample_apps:
            if seed_application(conn, cid, uid, pitch, status):
                apps_added += 1

        conn.commit()
    finally:
        conn.close()

    print("Seed complete!")
    print(f"- New creator profiles added: {profiles_added}")
    print(f"- New sample applications added: {apps_added}")
    print("Demo Creator login: maya@creator.demo / creator123")
    print("Demo Brand login:   hello@pulsegear.demo / brand123")


if __name__ == "__main__":
    seed_database()
