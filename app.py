import base64
import hashlib
import hmac
import json
import os
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from database import get_connection, init_db
from matching import get_fit_label

# Paths and MVP auth configuration.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_PATH = os.path.join(BASE_DIR, "templates", "index.html")
DEMO_TOKEN_SECRET = os.environ.get(
    "CREATORBOARD_SECRET", "creatorboard-mvp-demo-secret-change-me"
)

ALLOWED_ROLES = ("creator", "brand")
ALLOWED_PLATFORMS = ("YouTube", "Instagram", "X")
ALLOWED_STATUSES = ("applied", "shortlisted", "accepted", "rejected")


# Returns the current UTC time as a clean ISO-8601 string.
# Using a single helper keeps timestamps consistent across all tables.
def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# Hashes a plain-text password using a random 16-byte salt and PBKDF2-SHA256.
# Storing "salt$hash" ensures two users with the same password never share a hash.
def hash_password(password: str) -> str:
    salt = os.urandom(16).hex()
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        100_000,
    ).hex()
    return f"{salt}${derived}"


# Verifies a plain-text password against the stored "salt$hash" string.
# Uses hmac.compare_digest to avoid leaking timing clues while comparing hashes.
def verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash or "$" not in stored_hash:
        return False
    salt, expected_hex = stored_hash.split("$", 1)
    candidate_hex = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        100_000,
    ).hex()
    return hmac.compare_digest(candidate_hex, expected_hex)


# Creates a lightweight, HMAC-signed demo bearer token containing basic user info.
# This is intentionally labeled as an MVP demo auth mechanism so beginners can
# read it without needing external JWT libraries or an extra sessions table.
def create_demo_token(user_id: int, email: str, role: str) -> str:
    payload = {
        "user_id": user_id,
        "email": email,
        "role": role,
        "issued_at": utc_now_iso(),
    }
    raw_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(raw_bytes).decode("ascii").rstrip("=")
    signature = hmac.new(
        DEMO_TOKEN_SECRET.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"{payload_b64}.{signature}"


# Validates the signature on a demo bearer token and extracts its user payload.
# Returns None if the token format is wrong or if someone tampered with it.
def decode_demo_token(token: str) -> Optional[dict]:
    if not token or "." not in token:
        return None
    payload_b64, received_sig = token.split(".", 1)
    expected_sig = hmac.new(
        DEMO_TOKEN_SECRET.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(received_sig, expected_sig):
        return None

    # Restore removed base64 padding before decoding JSON.
    padding = "=" * (-len(payload_b64) % 4)
    try:
        decoded_bytes = base64.urlsafe_b64decode(payload_b64 + padding)
        return json.loads(decoded_bytes.decode("utf-8"))
    except (ValueError, json.JSONDecodeError):
        return None


# Converts a SQLite user row into a safe dictionary with the password removed.
# We call this before returning any user data to the browser.
def safe_user_dict(user_row) -> dict:
    return {
        "id": user_row["id"],
        "name": user_row["name"],
        "email": user_row["email"],
        "role": user_row["role"],
        "created_at": user_row["created_at"],
    }


# Looks up a creator's structured profile row by user_id and converts it to a dict.
# Returns None when the creator has not saved a profile yet.
def fetch_creator_profile(conn, user_id: int) -> Optional[dict]:
    row = conn.execute(
        "SELECT * FROM creator_profiles WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    return dict(row) if row else None


# Extracts the Bearer token from the Authorization header and loads the user row.
# Raises HTTP 401 when the header is missing, malformed, or points to no user.
def get_current_user(authorization: Optional[str] = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Please log in to continue.")

    token = authorization.replace("Bearer ", "", 1).strip()
    payload = decode_demo_token(token)
    if not payload or "user_id" not in payload:
        raise HTTPException(status_code=401, detail="Invalid or expired demo token.")

    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM users WHERE id = ?",
            (payload["user_id"],),
        ).fetchone()
    finally:
        conn.close()

    if not row:
        raise HTTPException(status_code=401, detail="User account no longer exists.")
    return safe_user_dict(row)


# Optional version of get_current_user used by public routes like GET /campaigns.
# If no valid token is sent, it simply returns None instead of blocking the request.
def get_optional_current_user(
    authorization: Optional[str] = Header(default=None),
) -> Optional[dict]:
    if not authorization or not authorization.startswith("Bearer "):
        return None
    token = authorization.replace("Bearer ", "", 1).strip()
    payload = decode_demo_token(token)
    if not payload or "user_id" not in payload:
        return None

    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM users WHERE id = ?",
            (payload["user_id"],),
        ).fetchone()
    finally:
        conn.close()

    return safe_user_dict(row) if row else None


# ---------- Pydantic request models ----------


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    email: str = Field(..., min_length=3, max_length=150)
    password: str = Field(..., min_length=4, max_length=100)
    role: str


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileRequest(BaseModel):
    name: Optional[str] = Field(default=None, max_length=100)
    handle: str = Field(..., min_length=1, max_length=100)
    platform: str
    niche: str = Field(..., min_length=1, max_length=100)
    sub_niche: str = Field(default="", max_length=120)
    audience_region: str = Field(..., min_length=1, max_length=80)
    followers: int = Field(..., ge=0)
    engagement_rate: float = Field(..., ge=0, le=100)
    rate_min: int = Field(..., ge=0)
    rate_max: int = Field(..., ge=0)
    summary: str = Field(default="", max_length=1000)


class CampaignCreateRequest(BaseModel):
    brand_name: str = Field(..., min_length=1, max_length=120)
    title: str = Field(..., min_length=1, max_length=150)
    niche: str = Field(..., min_length=1, max_length=100)
    target_region: str = Field(..., min_length=1, max_length=80)
    min_followers: int = Field(..., ge=0)
    max_followers: int = Field(..., ge=0)
    budget: int = Field(..., ge=0)
    deadline: str = Field(..., min_length=4, max_length=40)
    deliverable_format: str = Field(..., min_length=1, max_length=150)
    brief: str = Field(..., min_length=1, max_length=2000)


class ApplyRequest(BaseModel):
    pitch_note: str = Field(..., min_length=5, max_length=1500)


class StatusUpdateRequest(BaseModel):
    status: str


# Runs once when the FastAPI app boots so the SQLite tables are guaranteed to
# exist before the very first HTTP request arrives.
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="CreatorBoard API", lifespan=lifespan)


# ---------- Frontend route ----------


# Serves the single-file Tailwind + vanilla JavaScript frontend at "/".
# Returns a clear 500 message if templates/index.html is missing.
@app.get("/", response_class=HTMLResponse)
def serve_home():
    if not os.path.exists(TEMPLATE_PATH):
        raise HTTPException(status_code=500, detail="templates/index.html not found.")
    with open(TEMPLATE_PATH, "r", encoding="utf-8") as html_file:
        return HTMLResponse(content=html_file.read())


# ---------- Auth routes ----------


# Creates a new creator or brand account with a salted password hash and
# immediately logs the user in by returning a signed MVP demo bearer token.
@app.post("/auth/register", status_code=201)
def register_user(data: RegisterRequest):
    name = data.name.strip()
    email = data.email.strip().lower()
    role = data.role.strip().lower()

    if not name:
        raise HTTPException(status_code=400, detail="Name cannot be blank.")
    if "@" not in email or "." not in email:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if role not in ALLOWED_ROLES:
        raise HTTPException(status_code=400, detail="Role must be 'creator' or 'brand'.")

    password_hash = hash_password(data.password)
    created_at = utc_now_iso()

    conn = get_connection()
    try:
        cursor = conn.execute(
            """
            INSERT INTO users (name, email, password_hash, role, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (name, email, password_hash, role, created_at),
        )
        conn.commit()
        user_id = cursor.lastrowid
    except sqlite3.IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists.",
        )
    finally:
        conn.close()

    token = create_demo_token(user_id, email, role)
    return {
        "token": token,
        "user": {
            "id": user_id,
            "name": name,
            "email": email,
            "role": role,
            "created_at": created_at,
        },
        "auth_note": "MVP demo bearer token (not production OAuth/JWT).",
    }


# Authenticates an existing user by checking their email and salted password hash.
# Returns the user object and a demo bearer token if the credentials match.
@app.post("/auth/login")
def login_user(data: LoginRequest):
    email = data.email.strip().lower()
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM users WHERE email = ?",
            (email,),
        ).fetchone()
    finally:
        conn.close()

    if not row or not verify_password(data.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    token = create_demo_token(row["id"], row["email"], row["role"])
    return {
        "token": token,
        "user": safe_user_dict(row),
        "auth_note": "MVP demo bearer token (not production OAuth/JWT).",
    }


# Returns the currently authenticated user plus their creator profile (if any).
# The frontend calls this on page refresh to restore the logged-in view.
@app.get("/auth/me")
def get_me(current_user: dict = Depends(get_current_user)):
    profile = None
    if current_user["role"] == "creator":
        conn = get_connection()
        try:
            profile = fetch_creator_profile(conn, current_user["id"])
        finally:
            conn.close()
    return {"user": current_user, "profile": profile}


# ---------- Creator profile routes ----------


# Fetches the logged-in creator's profile row so they can view or edit it.
# Brands are blocked here because only creators have a creator profile.
@app.get("/profile")
def get_my_profile(current_user: dict = Depends(get_current_user)):
    if current_user["role"] != "creator":
        raise HTTPException(status_code=403, detail="Only creator accounts have profiles.")

    conn = get_connection()
    try:
        profile = fetch_creator_profile(conn, current_user["id"])
    finally:
        conn.close()

    return {"profile": profile}


# Creates or updates the logged-in creator's structured profile in SQLite.
# Checks platform and rate range explicitly so bad data cannot break matching.
@app.put("/profile")
def upsert_my_profile(
    data: ProfileRequest,
    current_user: dict = Depends(get_current_user),
):
    if current_user["role"] != "creator":
        raise HTTPException(status_code=403, detail="Only creators can edit a creator profile.")
    if data.platform not in ALLOWED_PLATFORMS:
        raise HTTPException(
            status_code=400,
            detail="Platform must be YouTube, Instagram, or X.",
        )
    if data.rate_max < data.rate_min:
        raise HTTPException(
            status_code=400,
            detail="Maximum rate must be greater than or equal to minimum rate.",
        )

    handle = data.handle.strip()
    niche = data.niche.strip()
    sub_niche = data.sub_niche.strip()
    region = data.audience_region.strip()
    summary = data.summary.strip()
    new_name = data.name.strip() if data.name is not None else None

    if new_name == "":
        raise HTTPException(status_code=400, detail="Display name cannot be blank.")

    conn = get_connection()
    try:
        if new_name:
            conn.execute(
                "UPDATE users SET name = ? WHERE id = ?",
                (new_name, current_user["id"]),
            )

        existing = conn.execute(
            "SELECT id, verification_status FROM creator_profiles WHERE user_id = ?",
            (current_user["id"],),
        ).fetchone()

        if existing:
            conn.execute(
                """
                UPDATE creator_profiles
                SET handle = ?, platform = ?, niche = ?, sub_niche = ?,
                    audience_region = ?, followers = ?, engagement_rate = ?,
                    rate_min = ?, rate_max = ?, summary = ?
                WHERE user_id = ?
                """,
                (
                    handle,
                    data.platform,
                    niche,
                    sub_niche,
                    region,
                    data.followers,
                    data.engagement_rate,
                    data.rate_min,
                    data.rate_max,
                    summary,
                    current_user["id"],
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO creator_profiles (
                    user_id, handle, platform, niche, sub_niche, audience_region,
                    followers, engagement_rate, rate_min, rate_max, summary,
                    verification_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'self_reported')
                """,
                (
                    current_user["id"],
                    handle,
                    data.platform,
                    niche,
                    sub_niche,
                    region,
                    data.followers,
                    data.engagement_rate,
                    data.rate_min,
                    data.rate_max,
                    summary,
                ),
            )

        conn.commit()
        saved_profile = fetch_creator_profile(conn, current_user["id"])
        updated_user_row = conn.execute(
            "SELECT * FROM users WHERE id = ?",
            (current_user["id"],),
        ).fetchone()
    finally:
        conn.close()

    return {
        "user": safe_user_dict(updated_user_row),
        "profile": saved_profile,
        "message": "Profile saved.",
    }


# ---------- Campaign routes ----------


# Lists upcoming brand campaigns with optional niche and keyword search filters.
# When a creator is logged in, it also attaches their deterministic fit score
# and whether they have already applied to each campaign.
@app.get("/campaigns")
def list_campaigns(
    niche: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    current_user: Optional[dict] = Depends(get_optional_current_user),
):
    sql = "SELECT * FROM campaigns WHERE 1 = 1"
    params = []

    if niche and niche.strip() and niche.strip().lower() != "all":
        sql += " AND LOWER(niche) = ?"
        params.append(niche.strip().lower())

    if search and search.strip():
        like_term = f"%{search.strip().lower()}%"
        sql += (
            " AND (LOWER(title) LIKE ? OR LOWER(brand_name) LIKE ?"
            " OR LOWER(brief) LIKE ? OR LOWER(niche) LIKE ?)"
        )
        params.extend([like_term, like_term, like_term, like_term])

    sql += " ORDER BY deadline ASC, id DESC"

    conn = get_connection()
    try:
        campaign_rows = conn.execute(sql, params).fetchall()
        creator_profile = None
        applied_ids = set()

        if current_user and current_user["role"] == "creator":
            creator_profile = fetch_creator_profile(conn, current_user["id"])
            app_rows = conn.execute(
                "SELECT campaign_id FROM applications WHERE creator_user_id = ?",
                (current_user["id"],),
            ).fetchall()
            applied_ids = {r["campaign_id"] for r in app_rows}

        # Also return applicant counts so brands can manage their own posts easily.
        count_rows = conn.execute(
            "SELECT campaign_id, COUNT(*) AS total FROM applications GROUP BY campaign_id"
        ).fetchall()
        applicant_counts = {r["campaign_id"]: r["total"] for r in count_rows}
    finally:
        conn.close()

    campaigns = []
    for row in campaign_rows:
        item = dict(row)
        item["applicant_count"] = applicant_counts.get(item["id"], 0)
        item["already_applied"] = item["id"] in applied_ids

        if current_user and current_user["role"] == "creator":
            item["fit"] = get_fit_label(creator_profile, item)
        else:
            item["fit"] = None

        campaigns.append(item)

    return {"campaigns": campaigns}


# Lets a logged-in brand account publish a new upcoming campaign.
# Checks that max_followers is at least min_followers so matching math stays valid.
@app.post("/campaigns", status_code=201)
def create_campaign(
    data: CampaignCreateRequest,
    current_user: dict = Depends(get_current_user),
):
    if current_user["role"] != "brand":
        raise HTTPException(status_code=403, detail="Only brand accounts can post campaigns.")
    if data.max_followers < data.min_followers:
        raise HTTPException(
            status_code=400,
            detail="Max followers must be greater than or equal to min followers.",
        )

    created_at = utc_now_iso()
    conn = get_connection()
    try:
        cursor = conn.execute(
            """
            INSERT INTO campaigns (
                brand_user_id, brand_name, title, niche, target_region,
                min_followers, max_followers, budget, deadline,
                deliverable_format, brief, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                current_user["id"],
                data.brand_name.strip(),
                data.title.strip(),
                data.niche.strip(),
                data.target_region.strip(),
                data.min_followers,
                data.max_followers,
                data.budget,
                data.deadline.strip(),
                data.deliverable_format.strip(),
                data.brief.strip(),
                created_at,
            ),
        )
        conn.commit()
        new_row = conn.execute(
            "SELECT * FROM campaigns WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    finally:
        conn.close()

    return {"campaign": dict(new_row), "message": "Campaign published."}


# ---------- Application routes ----------


# Submits a creator's pitch note to a specific campaign.
# Blocks brands, missing campaigns, and duplicate applications (HTTP 409).
@app.post("/campaigns/{campaign_id}/apply", status_code=201)
def apply_to_campaign(
    campaign_id: int,
    data: ApplyRequest,
    current_user: dict = Depends(get_current_user),
):
    if current_user["role"] != "creator":
        raise HTTPException(status_code=403, detail="Only creators can apply to campaigns.")

    pitch_note = data.pitch_note.strip()
    if len(pitch_note) < 5:
        raise HTTPException(
            status_code=400,
            detail="Please write a short pitch note (at least 5 characters).",
        )

    conn = get_connection()
    try:
        campaign = conn.execute(
            "SELECT id, title FROM campaigns WHERE id = ?",
            (campaign_id,),
        ).fetchone()
        if not campaign:
            raise HTTPException(status_code=404, detail="Campaign not found.")

        existing = conn.execute(
            """
            SELECT id FROM applications
            WHERE campaign_id = ? AND creator_user_id = ?
            """,
            (campaign_id, current_user["id"]),
        ).fetchone()
        if existing:
            raise HTTPException(
                status_code=409,
                detail="You have already applied to this campaign.",
            )

        created_at = utc_now_iso()
        cursor = conn.execute(
            """
            INSERT INTO applications (
                campaign_id, creator_user_id, pitch_note, status, created_at
            ) VALUES (?, ?, ?, 'applied', ?)
            """,
            (campaign_id, current_user["id"], pitch_note, created_at),
        )
        conn.commit()
        application_id = cursor.lastrowid
    except sqlite3.IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="You have already applied to this campaign.",
        )
    finally:
        conn.close()

    return {
        "application": {
            "id": application_id,
            "campaign_id": campaign_id,
            "creator_user_id": current_user["id"],
            "pitch_note": pitch_note,
            "status": "applied",
            "created_at": created_at,
        },
        "message": "Application submitted.",
    }


# Returns all applications submitted by the logged-in creator along with the
# joined campaign info so the "My Applications" tab shows status and pitch history.
@app.get("/applications/mine")
def get_my_applications(current_user: dict = Depends(get_current_user)):
    if current_user["role"] != "creator":
        raise HTTPException(
            status_code=403,
            detail="Only creators have a personal applications list.",
        )

    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT
                a.id,
                a.campaign_id,
                a.pitch_note,
                a.status,
                a.created_at,
                c.brand_name,
                c.title AS campaign_title,
                c.niche,
                c.target_region,
                c.budget,
                c.deadline,
                c.deliverable_format
            FROM applications a
            JOIN campaigns c ON c.id = a.campaign_id
            WHERE a.creator_user_id = ?
            ORDER BY a.id DESC
            """,
            (current_user["id"],),
        ).fetchall()
    finally:
        conn.close()

    return {"applications": [dict(r) for r in rows]}


# Returns every applicant for one campaign, restricted to the brand user who
# created that campaign. Includes each creator's profile summary and fit score.
@app.get("/campaigns/{campaign_id}/applications")
def get_campaign_applications(
    campaign_id: int,
    current_user: dict = Depends(get_current_user),
):
    if current_user["role"] != "brand":
        raise HTTPException(status_code=403, detail="Only brands can view applicants.")

    conn = get_connection()
    try:
        campaign = conn.execute(
            "SELECT * FROM campaigns WHERE id = ?",
            (campaign_id,),
        ).fetchone()
        if not campaign:
            raise HTTPException(status_code=404, detail="Campaign not found.")
        if campaign["brand_user_id"] != current_user["id"]:
            raise HTTPException(
                status_code=403,
                detail="You can only view applicants for your own campaigns.",
            )

        rows = conn.execute(
            """
            SELECT
                a.id,
                a.campaign_id,
                a.creator_user_id,
                a.pitch_note,
                a.status,
                a.created_at,
                u.name AS creator_name,
                u.email AS creator_email,
                p.handle,
                p.platform,
                p.niche,
                p.sub_niche,
                p.audience_region,
                p.followers,
                p.engagement_rate,
                p.rate_min,
                p.rate_max,
                p.summary,
                p.verification_status
            FROM applications a
            JOIN users u ON u.id = a.creator_user_id
            LEFT JOIN creator_profiles p ON p.user_id = a.creator_user_id
            WHERE a.campaign_id = ?
            ORDER BY a.id DESC
            """,
            (campaign_id,),
        ).fetchall()
    finally:
        conn.close()

    campaign_dict = dict(campaign)
    applicants = []
    for row in rows:
        item = dict(row)
        profile_summary = None
        if item.get("handle") is not None:
            profile_summary = {
                "handle": item["handle"],
                "platform": item["platform"],
                "niche": item["niche"],
                "sub_niche": item["sub_niche"],
                "audience_region": item["audience_region"],
                "followers": item["followers"],
                "engagement_rate": item["engagement_rate"],
                "rate_min": item["rate_min"],
                "rate_max": item["rate_max"],
                "summary": item["summary"],
                "verification_status": item["verification_status"],
            }
        item["creator_profile"] = profile_summary
        item["fit"] = get_fit_label(profile_summary, campaign_dict)
        applicants.append(item)

    return {"campaign": campaign_dict, "applications": applicants}


# Updates an application's status ("applied", "shortlisted", "accepted", or
# "rejected"). Only the brand owner of the linked campaign is allowed to change it.
@app.patch("/applications/{application_id}/status")
def update_application_status(
    application_id: int,
    data: StatusUpdateRequest,
    current_user: dict = Depends(get_current_user),
):
    if current_user["role"] != "brand":
        raise HTTPException(
            status_code=403,
            detail="Only brand accounts can update application status.",
        )

    new_status = data.status.strip().lower()
    if new_status not in ALLOWED_STATUSES:
        raise HTTPException(
            status_code=400,
            detail="Status must be applied, shortlisted, accepted, or rejected.",
        )

    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT a.id, c.brand_user_id
            FROM applications a
            JOIN campaigns c ON c.id = a.campaign_id
            WHERE a.id = ?
            """,
            (application_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Application not found.")
        if row["brand_user_id"] != current_user["id"]:
            raise HTTPException(
                status_code=403,
                detail="You can only update applications for your own campaigns.",
            )

        conn.execute(
            "UPDATE applications SET status = ? WHERE id = ?",
            (new_status, application_id),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "id": application_id,
        "status": new_status,
        "message": f"Application marked as {new_status}.",
    }
