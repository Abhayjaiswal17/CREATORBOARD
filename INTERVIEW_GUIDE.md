# CreatorBoard — Beginner-Friendly Interview Guide

This guide gives you 12 short, plain-English answers you can use if someone asks you to walk through **CreatorBoard** in an interview or project demo.

---

### 1. What problem does CreatorBoard solve?
Small content creators often struggle to land brand deals without going through agencies that take a large cut. CreatorBoard works like a LinkedIn jobs board where creators fill out one structured profile and apply directly to upcoming brand campaigns.

### 2. Why did you choose FastAPI + SQLite + one HTML file?
For an MVP, simplicity makes it faster to build, debug, and explain. FastAPI gives automatic validation and docs at `/docs`, SQLite stores everything in one local file (`creatorboard.db`) with zero setup, and a single HTML file avoids Node/React build complexity.

### 3. Walk me through your database tables.
There are four tables in `database.py`:
- `users`: login details (`name`, `email`, `password_hash`, `role`).
- `creator_profiles`: one structured profile per creator (`user_id` is `UNIQUE`), including niche, region, followers, engagement rate, and rates.
- `campaigns`: upcoming brand sponsorships linked to a brand user.
- `applications`: links a creator to a campaign with a pitch note and status (`applied`, `shortlisted`, `accepted`, `rejected`).

### 4. How do you prevent duplicate applications?
In two places! First, `applications` has a database rule `UNIQUE (campaign_id, creator_user_id)` so SQLite itself blocks duplicates. Second, `POST /campaigns/{id}/apply` checks first and also catches `sqlite3.IntegrityError`, returning a clear HTTP `409 Conflict` error.

### 5. How does the matching algorithm (`matching.py`) work?
It is a pure, deterministic function called `get_fit_label(creator_profile, campaign)`. It adds points out of 100 using plain `if/else` rules:
- Niche match: up to 35 points
- Follower range match: up to 25 points
- Budget vs. rate range overlap: up to 25 points
- Audience region match: up to 15 points

Then it returns the score, a label (`Strong Fit`, `Partial Fit`, or `Low Fit`), and short bullet-point reasons so the decision is transparent — no "black box" AI.

### 6. Why did you NOT use machine learning or embeddings for matching?
With only a handful of campaigns and structured fields (niche, followers, budget, region), simple rules are faster, easier to test, and explainable to both creators and brands. You only need ML once you have lots of historical acceptance data to learn from.

### 7. How are passwords stored safely?
We never store plain-text passwords. In `app.py`, `hash_password()` creates a random 16-byte salt and hashes the password with Python's built-in `hashlib.pbkdf2_hmac("sha256", ...)` (100,000 iterations). It stores `salt$hash`, and `verify_password()` uses `hmac.compare_digest()` to check logins safely.

### 8. How does login/auth work in this MVP?
When a user logs in or registers, the server creates a lightweight HMAC-signed demo bearer token containing their `user_id`, `email`, and `role`. The browser stores it in `localStorage` and sends it in the `Authorization: Bearer ...` header. It is clearly labeled **MVP Demo Auth** because it does not include refresh tokens, expiration rotation, or HttpOnly cookies yet.

### 9. How do you stop a brand from viewing another brand's applicants?
Both `GET /campaigns/{id}/applications` and `PATCH /applications/{id}/status` check `campaign["brand_user_id"] != current_user["id"]`. If another brand (or a creator) tries to access it, the API returns HTTP `403 Forbidden`.

### 10. What does "idempotent" mean in `seed.py`?
It means you can run `python seed.py` once or ten times and get the exact same result without crashes or duplicate rows. Each helper checks if the record already exists before inserting it.

### 11. How do you protect against SQL injection and broken HTML?
All SQL queries use `?` placeholders (parameterized queries) instead of string formatting, so user input is treated strictly as data. On the frontend, `escapeHtml()` cleans text before putting it into `innerHTML`.

### 12. Why are creator stats labeled "Self-reported (MVP)"?
Without connecting to YouTube, Instagram, or X APIs, brands should know that follower and engagement numbers were typed in by the creator. Showing an honest badge builds trust and sets clear expectations for an MVP.

---

## What I'd Improve Next

1. **Production authentication:** Move from the signed demo bearer token to expiring tokens in `HttpOnly` cookies (or a server-side `sessions` table), add password reset, and require a strong secret from environment variables.
2. **Verified creator stats:** Add optional OAuth connections (starting with YouTube Data API) to automatically pull real subscriber and view counts instead of relying only on self-reported numbers.
3. **Campaign discovery & sorting:** Let creators sort Upcoming Campaigns by highest Fit Score, newest, or highest budget, and save bookmarked campaigns.
4. **Messaging & notifications:** Add simple email notifications when a creator applies or when a brand updates an application status to `shortlisted` or `accepted`.
5. **Automated tests:** Write a small `pytest` suite covering `get_fit_label()`, duplicate application prevention, and brand ownership permissions.
6. **Production database:** When traffic grows beyond a single local server, migrate from SQLite to a hosted PostgreSQL database.
