# CreatorBoard

CreatorBoard is a simple, beginner-friendly web app (like a LinkedIn jobs board for small content creators) where creators build a structured profile and apply directly to upcoming brand campaigns — removing agency middlemen.

Built with plain Python, FastAPI, SQLite, Tailwind CSS CDN, and vanilla JavaScript. No React, Node/npm build steps, Docker, ML, or external databases required.

## Project Structure

- `database.py` — creates and connects to the local SQLite database (`creatorboard.db`) with 4 core tables: `users`, `creator_profiles`, `campaigns`, and `applications`.
- `matching.py` — pure, deterministic rule-based scorer (`get_fit_label`) returning a 0–100 fit score, label (`Strong Fit`, `Partial Fit`, `Low Fit`), and plain-English reasons.
- `app.py` — FastAPI backend routes for auth, creator profiles, campaigns, applications, brand review, and serving the HTML frontend.
- `seed.py` — idempotent script that inserts 2 demo brands, 8 creators, 5 upcoming campaigns, and 3 sample applications.
- `templates/index.html` — single-file UI with Tailwind CDN and vanilla `fetch()` calls.
- `INTERVIEW_GUIDE.md` — 12 plain-English interview Q&As and next steps.

## Quick Start (Exact Commands)

```bash
pip install -r requirements.txt
python seed.py
uvicorn app:app --reload
```

Then open your browser to:

```text
http://127.0.0.1:8000
```

Interactive FastAPI API docs are automatically available at:

```text
http://127.0.0.1:8000/docs
```

## Demo Login Accounts

You can also click **Load Demo Creator** or **Load Demo Brand** in the top bar:

| Role | Email | Password |
| :--- | :--- | :--- |
| Creator (Maya Lin) | `maya@creator.demo` | `creator123` |
| Creator (Rohan Mehta) | `rohan@creator.demo` | `creator123` |
| Brand (PulseGear Audio) | `hello@pulsegear.demo` | `brand123` |
| Brand (Finly App) | `team@finlyapp.demo` | `brand123` |

## MVP Limitations (Intentional)

- **Auth:** Uses salted PBKDF2 password hashes (`hashlib`) and a lightweight signed demo bearer token clearly labeled as **MVP Demo Auth**.
- **Metrics:** Creator follower counts and engagement rates are labeled **Self-reported (MVP)** (with a few seeded profiles marked `sample_verified` for UI contrast). No live social media scraping or OAuth analytics yet.
- **No payments/escrow:** CreatorBoard handles discovery, matching, pitching, and shortlisting only.
