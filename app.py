import os
import hmac
import hashlib
import secrets
import json
import uuid
import re

import firebase_admin
from firebase_admin import credentials, firestore
import calendar
from pathlib import Path
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st


# ============================================================
# PAGE CONFIGURATION - MUST BE THE FIRST STREAMLIT COMMAND
# ============================================================
st.set_page_config(
    page_title="My Personal Planner",
    page_icon="📅",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ============================================================
# FIRESTORE CONFIGURATION
# ============================================================
# All accounts, notes and expenses are stored in Firebase Firestore.
# Nothing important is stored on the Streamlit server's local filesystem.
PBKDF2_ITERATIONS = 600_000
CATEGORIES = [
    "Food", "Groceries", "Travel", "Shopping", "Bills",
    "Medical", "Education", "Entertainment", "Rent",
    "Personal", "Other",
]


@st.cache_resource
def get_firestore_client():
    """Create one reusable Firestore client from Streamlit secrets."""
    if "firebase" not in st.secrets:
        raise RuntimeError(
            "Firebase credentials are missing. Add your service-account fields "
            "under [firebase] in Streamlit Secrets."
        )
    service_account = dict(st.secrets["firebase"])
    try:
        firebase_admin.get_app()
    except ValueError:
        cred = credentials.Certificate(service_account)
        firebase_admin.initialize_app(cred)
    return firestore.client()


def user_document(user_id: str):
    return get_firestore_client().collection("users").document(str(user_id))


def user_collection(user_id: str, collection_name: str):
    return user_document(user_id).collection(collection_name)


def document_rows(collection_ref):
    rows = []
    for doc in collection_ref.stream():
        item = doc.to_dict() or {}
        item["id"] = doc.id
        rows.append(item)
    return rows


# ============================================================
# STYLING
# ============================================================
st.markdown(
    """
    <style>
    .block-container {
        max-width: 1450px;
        padding-top: 1.4rem;
        padding-bottom: 3rem;
    }
    .app-subtitle {
        color: var(--text-color);
        opacity: .68;
        margin-top: -.5rem;
        margin-bottom: 1.3rem;
    }
    div[data-testid="stMetric"] {
        border: 1px solid rgba(128,128,128,.25);
        border-radius: 12px;
        padding: 12px;
    }
    div.stButton > button {
        min-height: 2.65rem;
        border-radius: 9px;
        white-space: pre-wrap;
    }
    @media (max-width: 768px) {
        .block-container {
            padding-left: .65rem;
            padding-right: .65rem;
            padding-top: .8rem;
        }
        h1 { font-size: 1.65rem !important; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ============================================================
# FIRESTORE DATA + AUTHENTICATION HELPERS
# ============================================================
def hash_password(password: str, salt: bytes | None = None):
    salt = salt or secrets.token_bytes(32)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    return digest.hex(), salt.hex()


def verify_password(password: str, saved_hash: str, saved_salt: str):
    try:
        salt = bytes.fromhex(saved_salt)
        calculated, _ = hash_password(password, salt)
        return hmac.compare_digest(calculated, saved_hash)
    except (TypeError, ValueError):
        return False


def register_user(username: str, password: str):
    username = username.strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,50}", username):
        return False, "Username must be 3–50 characters and use only letters, numbers, dots, underscores or hyphens."
    if len(password) < 8 or len(password) > 1024:
        return False, "Password must be between 8 and 1024 characters."

    uid = username.casefold()
    ref = user_document(uid)
    if ref.get().exists:
        return False, "That username is already registered."

    password_hash, salt = hash_password(password)
    ref.set({
        "username": username,
        "password_hash": password_hash,
        "password_salt": salt,
        "created_at": datetime.utcnow().isoformat(),
    })
    return True, "Account created. Please log in."


def authenticate_user(username: str, password: str):
    uid = username.strip().casefold()
    if not uid:
        return None
    snap = user_document(uid).get()
    if not snap.exists:
        return None
    data = snap.to_dict() or {}
    if verify_password(password, data.get("password_hash"), data.get("password_salt")):
        return {"id": uid, "username": data.get("username", username.strip())}
    return None


def month_bounds(year: int, month: int):
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start.isoformat(), end.isoformat()


def get_week_start(selected: date):
    """Return the Sunday that begins the selected Sunday-to-Saturday week."""
    return selected - timedelta(days=(selected.weekday() + 1) % 7)


def get_daily_notes(user_id: str, selected: date):
    q = user_collection(user_id, "daily_notes").where("note_date", "==", selected.isoformat())
    return sorted(document_rows(q), key=lambda x: x.get("created_at", ""), reverse=True)


def add_daily_note(user_id: str, selected: date, note: str):
    user_collection(user_id, "daily_notes").document(uuid.uuid4().hex).set({
        "note_date": selected.isoformat(), "note": note.strip(),
        "created_at": datetime.utcnow().isoformat(),
    })


def update_daily_note(user_id: str, note_id: str, note: str):
    user_collection(user_id, "daily_notes").document(str(note_id)).update({"note": note.strip()})


def delete_daily_note(user_id: str, note_id: str):
    user_collection(user_id, "daily_notes").document(str(note_id)).delete()


def get_weekly_notes(user_id: str, week_start: date):
    q = user_collection(user_id, "weekly_notes").where("week_start", "==", week_start.isoformat())
    return sorted(document_rows(q), key=lambda x: x.get("created_at", ""), reverse=True)


def add_weekly_note(user_id: str, week_start: date, note: str):
    user_collection(user_id, "weekly_notes").document(uuid.uuid4().hex).set({
        "week_start": week_start.isoformat(), "note": note.strip(),
        "created_at": datetime.utcnow().isoformat(),
    })


def update_weekly_note(user_id: str, note_id: str, note: str):
    user_collection(user_id, "weekly_notes").document(str(note_id)).update({"note": note.strip()})


def delete_weekly_note(user_id: str, note_id: str):
    user_collection(user_id, "weekly_notes").document(str(note_id)).delete()


def get_daily_expenses(user_id: str, selected: date):
    q = user_collection(user_id, "expenses").where("expense_date", "==", selected.isoformat())
    return sorted(document_rows(q), key=lambda x: x.get("created_at", ""), reverse=True)


def add_expense(user_id: str, selected: date, category: str, description: str, amount: float):
    user_collection(user_id, "expenses").document(uuid.uuid4().hex).set({
        "expense_date": selected.isoformat(), "category": category.strip(),
        "description": description.strip(), "amount": float(amount),
        "created_at": datetime.utcnow().isoformat(),
    })


def update_expense(user_id: str, expense_id: str, category: str, description: str, amount: float):
    user_collection(user_id, "expenses").document(str(expense_id)).update({
        "category": category.strip(), "description": description.strip(), "amount": float(amount),
    })


def delete_expense(user_id: str, expense_id: str):
    user_collection(user_id, "expenses").document(str(expense_id)).delete()


def get_month_expenses(user_id: str, year: int, month: int):
    start, end = month_bounds(year, month)
    q = user_collection(user_id, "expenses").where("expense_date", ">=", start).where("expense_date", "<", end)
    rows = document_rows(q)
    rows.sort(key=lambda x: (x.get("expense_date", ""), x.get("created_at", "")), reverse=True)
    return pd.DataFrame(rows, columns=["expense_date", "category", "description", "amount"])


def get_all_expenses(user_id: str):
    rows = document_rows(user_collection(user_id, "expenses"))
    rows.sort(key=lambda x: (x.get("expense_date", ""), x.get("created_at", "")), reverse=True)
    return pd.DataFrame(rows, columns=["expense_date", "category", "description", "amount"])


def get_calendar_indicators(user_id: str, year: int, month: int):
    start, end = month_bounds(year, month)
    notes = {}
    expenses = {}
    note_q = user_collection(user_id, "daily_notes").where("note_date", ">=", start).where("note_date", "<", end)
    for row in document_rows(note_q):
        key = row["note_date"]
        notes[key] = notes.get(key, 0) + 1
    expense_q = user_collection(user_id, "expenses").where("expense_date", ">=", start).where("expense_date", "<", end)
    for row in document_rows(expense_q):
        key = row["expense_date"]
        item = expenses.setdefault(key, {"count": 0, "total": 0.0})
        item["count"] += 1
        item["total"] += float(row.get("amount", 0) or 0)
    return notes, expenses


def build_user_backup(user_id: str):
    user = user_document(user_id).get().to_dict() or {}
    backup = {
        "format": "personal_planner_backup_v1",
        "exported_at": datetime.utcnow().isoformat(),
        "username": user.get("username", user_id),
        "daily_notes": document_rows(user_collection(user_id, "daily_notes")),
        "weekly_notes": document_rows(user_collection(user_id, "weekly_notes")),
        "expenses": document_rows(user_collection(user_id, "expenses")),
    }
    return json.dumps(backup, ensure_ascii=False, indent=2).encode("utf-8")


# ============================================================
# SESSION STATE
# ============================================================
def initialize_session():
    defaults = {
        "authenticated": False,
        "user": None,
        "selected_date": date.today(),
        "calendar_year": date.today().year,
        "calendar_month": date.today().month,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def logout():
    st.session_state.authenticated = False
    st.session_state.user = None
    st.session_state.selected_date = date.today()
    st.rerun()


# ============================================================
# DATE / QUERY HELPERS
# ============================================================
def month_bounds(year: int, month: int):
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start.isoformat(), end.isoformat()


def get_week_start(selected: date):
    """Return the Sunday that begins the selected Sunday-to-Saturday week."""
    days_since_sunday = (selected.weekday() + 1) % 7
    return selected - timedelta(days=days_since_sunday)


def get_daily_notes(user_id: int, selected: date):
    with get_db() as conn:
        return conn.execute(
            """SELECT id, note FROM daily_notes
               WHERE user_id = ? AND note_date = ?
               ORDER BY id DESC""",
            (user_id, selected.isoformat()),
        ).fetchall()


def add_daily_note(user_id: int, selected: date, note: str):
    with get_db() as conn:
        conn.execute(
            """INSERT INTO daily_notes (user_id, note_date, note, created_at)
               VALUES (?, ?, ?, ?)""",
            (user_id, selected.isoformat(), note.strip(), datetime.utcnow().isoformat()),
        )


def update_daily_note(user_id: int, note_id: int, note: str):
    with get_db() as conn:
        conn.execute(
            "UPDATE daily_notes SET note = ? WHERE id = ? AND user_id = ?",
            (note.strip(), note_id, user_id),
        )


def delete_daily_note(user_id: int, note_id: int):
    with get_db() as conn:
        conn.execute(
            "DELETE FROM daily_notes WHERE id = ? AND user_id = ?",
            (note_id, user_id),
        )


def get_weekly_notes(user_id: int, week_start: date):
    with get_db() as conn:
        return conn.execute(
            """SELECT id, note FROM weekly_notes
               WHERE user_id = ? AND week_start = ?
               ORDER BY id DESC""",
            (user_id, week_start.isoformat()),
        ).fetchall()


def add_weekly_note(user_id: int, week_start: date, note: str):
    with get_db() as conn:
        conn.execute(
            """INSERT INTO weekly_notes (user_id, week_start, note, created_at)
               VALUES (?, ?, ?, ?)""",
            (user_id, week_start.isoformat(), note.strip(), datetime.utcnow().isoformat()),
        )


def update_weekly_note(user_id: int, note_id: int, note: str):
    with get_db() as conn:
        conn.execute(
            "UPDATE weekly_notes SET note = ? WHERE id = ? AND user_id = ?",
            (note.strip(), note_id, user_id),
        )


def delete_weekly_note(user_id: int, note_id: int):
    with get_db() as conn:
        conn.execute(
            "DELETE FROM weekly_notes WHERE id = ? AND user_id = ?",
            (note_id, user_id),
        )


def get_daily_expenses(user_id: int, selected: date):
    with get_db() as conn:
        return conn.execute(
            """SELECT id, category, description, amount
               FROM expenses
               WHERE user_id = ? AND expense_date = ?
               ORDER BY id DESC""",
            (user_id, selected.isoformat()),
        ).fetchall()


def add_expense(user_id: int, selected: date, category: str, description: str, amount: float):
    with get_db() as conn:
        conn.execute(
            """INSERT INTO expenses
               (user_id, expense_date, category, description, amount, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                user_id, selected.isoformat(), category.strip(),
                description.strip(), float(amount), datetime.utcnow().isoformat()
            ),
        )


def update_expense(user_id: int, expense_id: int, category: str, description: str, amount: float):
    with get_db() as conn:
        conn.execute(
            """UPDATE expenses SET category = ?, description = ?, amount = ?
               WHERE id = ? AND user_id = ?""",
            (category.strip(), description.strip(), float(amount), expense_id, user_id),
        )


def delete_expense(user_id: int, expense_id: int):
    with get_db() as conn:
        conn.execute(
            "DELETE FROM expenses WHERE id = ? AND user_id = ?",
            (expense_id, user_id),
        )


def get_month_expenses(user_id: int, year: int, month: int):
    start, end = month_bounds(year, month)
    with get_db() as conn:
        rows = conn.execute(
            """SELECT expense_date, category, description, amount
               FROM expenses
               WHERE user_id = ? AND expense_date >= ? AND expense_date < ?
               ORDER BY expense_date DESC, id DESC""",
            (user_id, start, end),
        ).fetchall()
    return pd.DataFrame(
        [dict(row) for row in rows],
        columns=["expense_date", "category", "description", "amount"],
    )


def get_all_expenses(user_id: int):
    """Return every expense belonging to this user, across all dates."""
    with get_db() as conn:
        rows = conn.execute(
            """SELECT expense_date, category, description, amount
               FROM expenses
               WHERE user_id = ?
               ORDER BY expense_date DESC, id DESC""",
            (user_id,),
        ).fetchall()
    return pd.DataFrame(
        [dict(row) for row in rows],
        columns=["expense_date", "category", "description", "amount"],
    )


def get_calendar_indicators(user_id: int, year: int, month: int):
    """Return daily-note and expense indicators for the month."""
    start, end = month_bounds(year, month)
    with get_db() as conn:
        note_rows = conn.execute(
            """SELECT note_date, COUNT(*) AS count
               FROM daily_notes
               WHERE user_id = ? AND note_date >= ? AND note_date < ?
               GROUP BY note_date""",
            (user_id, start, end),
        ).fetchall()

        expense_rows = conn.execute(
            """SELECT expense_date, COUNT(*) AS count, SUM(amount) AS total
               FROM expenses
               WHERE user_id = ? AND expense_date >= ? AND expense_date < ?
               GROUP BY expense_date""",
            (user_id, start, end),
        ).fetchall()

    notes = {row["note_date"]: row["count"] for row in note_rows}
    expenses = {
        row["expense_date"]: {"count": row["count"], "total": row["total"] or 0}
        for row in expense_rows
    }
    return notes, expenses


# ============================================================
# AUTH SCREEN
# ============================================================
def show_auth_screen():
    st.title("📅 My Personal Planner")
    st.caption("Your personal space for monthly planning, notes and expenses.")

    _, center, _ = st.columns([1, 1.5, 1])
    with center:
        login_tab, register_tab = st.tabs(["Login", "Create account"])

        with login_tab:
            with st.form("login_form"):
                username = st.text_input("Username", max_chars=50)
                password = st.text_input("Password", type="password")
                submitted = st.form_submit_button("Login", use_container_width=True)

            if submitted:
                if not username.strip() or not password:
                    st.error("Enter both username and password.")
                else:
                    user = authenticate_user(username, password)
                    if user:
                        st.session_state.authenticated = True
                        st.session_state.user = user
                        st.session_state.selected_date = date.today()
                        st.session_state.calendar_year = date.today().year
                        st.session_state.calendar_month = date.today().month
                        st.rerun()
                    else:
                        st.error("Invalid username or password.")

        with register_tab:
            with st.form("register_form"):
                new_username = st.text_input("Choose username", max_chars=50)
                new_password = st.text_input("Create password", type="password")
                confirm = st.text_input("Confirm password", type="password")
                submitted = st.form_submit_button("Create account", use_container_width=True)

            if submitted:
                if new_password != confirm:
                    st.error("Passwords do not match.")
                else:
                    ok, message = register_user(new_username, new_password)
                    (st.success if ok else st.error)(message)


# ============================================================
# CALENDAR UI
# ============================================================
def show_calendar(user_id: int):
    year = st.session_state.calendar_year
    month = st.session_state.calendar_month

    prev_col, title_col, next_col = st.columns([1, 2, 1])
    with prev_col:
        if st.button("◀ Previous", use_container_width=True):
            if month == 1:
                year, month = year - 1, 12
            else:
                month -= 1
            st.session_state.calendar_year = year
            st.session_state.calendar_month = month
            st.rerun()

    with title_col:
        st.markdown(
            f"<h3 style='text-align:center;margin-top:.3rem'>"
            f"{calendar.month_name[month]} {year}</h3>",
            unsafe_allow_html=True,
        )

    with next_col:
        if st.button("Next ▶", use_container_width=True):
            if month == 12:
                year, month = year + 1, 1
            else:
                month += 1
            st.session_state.calendar_year = year
            st.session_state.calendar_month = month
            st.rerun()

    note_map, expense_map = get_calendar_indicators(user_id, year, month)

    st.markdown(
        "<div style='display:flex;gap:14px;flex-wrap:wrap;margin:.25rem 0 .8rem 0;"
        "font-size:.88rem'>"
        "<span>📝 Daily note saved</span><span>💰 Expense recorded</span>"
        "<span>🔵 Selected date</span></div>",
        unsafe_allow_html=True,
    )

    weekdays = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    # The eighth column is a weekly-notes panel. Weekly note text appears beside
    # the exact Sunday-Saturday calendar row it belongs to; no weekly marker is
    # added to individual dates.
    header_cols = st.columns([1, 1, 1, 1, 1, 1, 1, 2.6])
    for col, day_name in zip(header_cols[:7], weekdays):
        with col:
            st.markdown(
                f"<div style='text-align:center;font-weight:700;padding:7px 0'>"
                f"{day_name}</div>",
                unsafe_allow_html=True,
            )
    with header_cols[7]:
        st.markdown(
            "<div style='text-align:center;font-weight:700;padding:7px 0'>"
            "Weekly notes</div>",
            unsafe_allow_html=True,
        )

    # Python's default calendar starts on Monday; explicitly use Sunday-first.
    month_weeks = calendar.Calendar(firstweekday=6).monthdayscalendar(year, month)
    for week_index, week in enumerate(month_weeks):
        cols = st.columns([1, 1, 1, 1, 1, 1, 1, 2.6], gap="small")
        valid_days = [day for day in week if day != 0]
        week_start = get_week_start(date(year, month, valid_days[0])) if valid_days else None

        for day_index, day_number in enumerate(week):
            with cols[day_index]:
                if day_number == 0:
                    st.write("")
                    continue

                current = date(year, month, day_number)
                key_date = current.isoformat()
                selected = st.session_state.selected_date == current
                has_notes = note_map.get(key_date, 0) > 0
                exp = expense_map.get(key_date, {"count": 0, "total": 0})

                markers = []
                if has_notes:
                    markers.append("📝")
                if exp["count"]:
                    markers.append("💰")

                marker_line = "  ".join(markers) if markers else " "
                amount_line = f"₹{exp['total']:,.0f}" if exp["count"] else " "
                today_mark = "•" if current == date.today() else ""
                label = f"{today_mark}{day_number}\n{marker_line}\n{amount_line}"

                if st.button(
                    label,
                    key=f"cal_{year}_{month}_{day_number}",
                    type="primary" if selected else "secondary",
                    use_container_width=True,
                    help=(
                        f"{current:%A, %d %B %Y} | "
                        f"Daily notes: {note_map.get(key_date, 0)} | "
                        f"Expenses: {exp['count']}"
                    ),
                ):
                    st.session_state.selected_date = current
                    st.rerun()

        # Display every saved weekly note in the panel beside its own week row.
        with cols[7]:
            if week_start:
                week_notes = get_weekly_notes(user_id, week_start)
                if week_notes:
                    with st.container(border=True):
                        st.caption(f"{week_start:%d %b} – {(week_start + timedelta(days=6)):%d %b}")
                        for note_row in week_notes:
                            st.markdown(note_row["note"])
                else:
                    st.caption("—")


# ============================================================
# DAILY NOTES UI
# ============================================================
def show_daily_notes(user_id: int, selected: date):
    st.subheader(f"📝 Daily Notes — {selected.strftime('%d %B %Y')}")

    with st.form("add_daily_note", clear_on_submit=True):
        note = st.text_area(
            "Enter a note",
            placeholder="Plans, reminders or important activities...",
            height=100,
        )
        submitted = st.form_submit_button("＋ Add daily note", use_container_width=True)

    if submitted:
        if note.strip():
            add_daily_note(user_id, selected, note)
            st.success("Note saved.")
            st.rerun()
        else:
            st.warning("Please enter a note.")

    notes = get_daily_notes(user_id, selected)
    if not notes:
        st.info("No notes saved for this date.")
    for row in notes:
        with st.expander(f"Note #{row['id']}"):
            edited = st.text_area(
                "Edit note", value=row["note"], key=f"daily_edit_{row['id']}"
            )
            c1, c2 = st.columns(2)
            with c1:
                if st.button("Save changes", key=f"daily_save_{row['id']}", use_container_width=True):
                    if edited.strip():
                        update_daily_note(user_id, row["id"], edited)
                        st.success("Note updated.")
                        st.rerun()
                    else:
                        st.warning("Note cannot be empty.")
            with c2:
                if st.button("Delete", key=f"daily_delete_{row['id']}", use_container_width=True):
                    delete_daily_note(user_id, row["id"])
                    st.success("Note deleted.")
                    st.rerun()


# ============================================================
# WEEKLY NOTES UI
# ============================================================
def show_weekly_notes(user_id: int, selected: date):
    week_start = get_week_start(selected)
    week_end = week_start + timedelta(days=6)
    st.subheader("📆 Weekly Planner")
    st.caption(f"Sunday {week_start:%d %b %Y} – Saturday {week_end:%d %b %Y}")

    # Keep the entry area beside the saved notes so the user can see
    # the weekly notes immediately without scrolling below the form.
    add_col, saved_col = st.columns([1, 1], gap="large")

    with add_col:
        st.markdown("#### ＋ Add a weekly note")
        with st.form("add_weekly_note", clear_on_submit=True):
            note = st.text_area(
                "Weekly goal, task or reminder",
                placeholder="Example: Complete project tasks, pay bills...",
                height=150,
            )
            submitted = st.form_submit_button(
                "＋ Save weekly note", use_container_width=True
            )

        if submitted:
            if note.strip():
                add_weekly_note(user_id, week_start, note)
                st.success("Weekly note saved.")
                st.rerun()
            else:
                st.warning("Please enter a note.")

    with saved_col:
        st.markdown("#### 📌 Saved notes for this week")
        notes = get_weekly_notes(user_id, week_start)
        if not notes:
            st.info("No weekly notes saved yet.")
        for row in notes:
            with st.container(border=True):
                st.caption(f"📌 Weekly note #{row['id']}")
                st.markdown(row["note"])
                with st.expander("Edit this weekly note"):
                    edited = st.text_area(
                        "Note",
                        value=row["note"],
                        key=f"weekly_edit_{row['id']}",
                        height=110,
                        label_visibility="collapsed",
                    )
                    save_col, delete_col = st.columns(2)
                    with save_col:
                        if st.button(
                            "Save changes",
                            key=f"weekly_save_{row['id']}",
                            use_container_width=True,
                        ):
                            if edited.strip():
                                update_weekly_note(user_id, row["id"], edited)
                                st.success("Weekly note updated.")
                                st.rerun()
                            else:
                                st.warning("Note cannot be empty.")
                    with delete_col:
                        if st.button(
                            "Delete",
                            key=f"weekly_delete_{row['id']}",
                            use_container_width=True,
                        ):
                            delete_weekly_note(user_id, row["id"])
                            st.success("Weekly note deleted.")
                            st.rerun()


# ============================================================
# EXPENSE UI
# ============================================================
def show_daily_expenses(user_id: int, selected: date):
    st.subheader(f"💰 Expenditure — {selected.strftime('%d %B %Y')}")

    with st.form("add_expense", clear_on_submit=True):
        category = st.selectbox("Category", CATEGORIES)
        custom_category = st.text_input("Custom category (optional)")
        amount = st.number_input("Amount (₹)", min_value=0.0, value=0.0, step=10.0)
        description = st.text_input("Description", max_chars=250)
        submitted = st.form_submit_button("＋ Add expenditure", use_container_width=True)

    if submitted:
        final_category = custom_category.strip() or category
        if amount <= 0:
            st.warning("Enter an amount greater than zero.")
        elif len(final_category) > 60:
            st.warning("Category must not exceed 60 characters.")
        else:
            add_expense(user_id, selected, final_category, description, amount)
            st.success("Expenditure saved.")
            st.rerun()

    expenses = get_daily_expenses(user_id, selected)
    total = sum(float(row["amount"]) for row in expenses)
    st.metric("Total daily expenditure", f"₹{total:,.2f}")

    if not expenses:
        st.info("No expenditure recorded for this date.")

    for row in expenses:
        with st.expander(f"{row['category']} — ₹{row['amount']:,.2f}"):
            category_value = st.text_input(
                "Category", value=row["category"], key=f"exp_cat_{row['id']}", max_chars=60
            )
            description_value = st.text_input(
                "Description", value=row["description"], key=f"exp_desc_{row['id']}", max_chars=250
            )
            amount_value = st.number_input(
                "Amount (₹)", min_value=0.01, value=float(row["amount"]),
                step=10.0, key=f"exp_amt_{row['id']}"
            )
            c1, c2 = st.columns(2)
            with c1:
                if st.button("Save changes", key=f"exp_save_{row['id']}", use_container_width=True):
                    if not category_value.strip():
                        st.warning("Category cannot be empty.")
                    else:
                        update_expense(
                            user_id, row["id"], category_value, description_value, amount_value
                        )
                        st.success("Expenditure updated.")
                        st.rerun()
            with c2:
                if st.button("Delete", key=f"exp_delete_{row['id']}", use_container_width=True):
                    delete_expense(user_id, row["id"])
                    st.success("Expenditure deleted.")
                    st.rerun()


# ============================================================
# MONTHLY SUMMARY
# ============================================================
def show_monthly_summary(user_id: int, year: int, month: int):
    st.subheader(f"📊 Expense Summary — {calendar.month_name[month]} {year}")
    df = get_month_expenses(user_id, year, month)

    if df.empty:
        st.info("No expenditure recorded for this month.")
        return

    df["amount"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0.0)
    total = float(df["amount"].sum())
    count = len(df)
    average = total / count if count else 0.0

    c1, c2, c3 = st.columns(3)
    c1.metric("Total spent", f"₹{total:,.2f}")
    c2.metric("Transactions", f"{count}")
    c3.metric("Average transaction", f"₹{average:,.2f}")

    st.markdown("#### Category-wise breakdown")
    category_summary = df.groupby("category")["amount"].sum().sort_values(ascending=False)
    st.bar_chart(category_summary)

    category_table = category_summary.rename("Total (₹)").reset_index()
    st.dataframe(category_table, hide_index=True, use_container_width=True)

    st.markdown("#### Daily expenditure")
    daily_summary = df.groupby("expense_date")["amount"].sum().sort_index()
    st.bar_chart(daily_summary)

    st.markdown("#### Transactions")
    display_df = df.rename(columns={
        "expense_date": "Date",
        "category": "Category",
        "description": "Description",
        "amount": "Amount (₹)",
    })
    st.dataframe(display_df, hide_index=True, use_container_width=True)

    csv_bytes = df.to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        "⬇️ Download monthly expenses (CSV)",
        data=csv_bytes,
        file_name=f"expenses_{year}_{month:02d}.csv",
        mime="text/csv",
        use_container_width=True,
    )


def show_overall_summary(user_id: int):
    """Show all-time expenditure totals and breakdown for the signed-in user."""
    st.subheader("🌐 Overall Expenditure — All Time")
    df = get_all_expenses(user_id)

    if df.empty:
        st.info("No expenditure has been recorded yet.")
        return

    df["amount"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0.0)
    df["expense_date"] = pd.to_datetime(df["expense_date"], errors="coerce")
    df = df.dropna(subset=["expense_date"])
    if df.empty:
        st.info("No valid expenditure dates were found.")
        return

    total = float(df["amount"].sum())
    count = int(len(df))
    average = total / count if count else 0.0
    first_date = df["expense_date"].min().date()
    latest_date = df["expense_date"].max().date()

    c1, c2, c3 = st.columns(3)
    c1.metric("Total expenditure (all time)", f"₹{total:,.2f}")
    c2.metric("Total transactions", f"{count:,}")
    c3.metric("Average per transaction", f"₹{average:,.2f}")
    st.caption(f"Records from {first_date:%d %b %Y} to {latest_date:%d %b %Y}")

    st.markdown("#### All-time category-wise breakdown")
    category_summary = df.groupby("category")["amount"].sum().sort_values(ascending=False)
    st.bar_chart(category_summary)
    category_table = category_summary.rename("Total (₹)").reset_index()
    st.dataframe(category_table, hide_index=True, use_container_width=True)

    st.markdown("#### Month-wise expenditure — all recorded months")
    monthly = df.assign(month=df["expense_date"].dt.to_period("M").astype(str))
    monthly_summary = monthly.groupby("month")["amount"].sum().sort_index()
    st.bar_chart(monthly_summary)

    st.markdown("#### All expenditure records")
    display_df = df.copy()
    display_df["expense_date"] = display_df["expense_date"].dt.strftime("%d %b %Y")
    display_df = display_df.rename(columns={
        "expense_date": "Date",
        "category": "Category",
        "description": "Description",
        "amount": "Amount (₹)",
    })
    st.dataframe(display_df, hide_index=True, use_container_width=True)

    export_df = df.copy()
    export_df["expense_date"] = export_df["expense_date"].dt.strftime("%Y-%m-%d")
    csv_bytes = export_df.to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        "⬇️ Download all-time expenses (CSV)",
        data=csv_bytes,
        file_name="all_time_expenses.csv",
        mime="text/csv",
        use_container_width=True,
    )


# ============================================================
# MAIN DASHBOARD
# ============================================================
def show_dashboard():
    user = st.session_state.user
    user_id = str(user["id"])

    with st.sidebar:
        st.title("📅 My Planner")
        st.caption(f"Signed in as {user['username']}")
        st.download_button(
            "⬇️ Download full data backup",
            data=build_user_backup(user_id),
            file_name=f"planner_backup_{user['username']}.json",
            mime="application/json",
            use_container_width=True,
            help="Save a copy of all your daily notes, weekly notes and expenses on your device.",
        )
        page = st.radio("Navigation", ["Monthly Calendar", "Expense Summary"])
        st.divider()
        if st.button("Log out", use_container_width=True):
            logout()

    st.title("My Personal Planner")
    st.caption("Plan your dates, organize notes and track your spending. Your records are stored in Firebase Firestore.")

    year = st.session_state.calendar_year
    month = st.session_state.calendar_month

    if page == "Monthly Calendar":
        show_calendar(user_id)
        st.divider()

        selected = st.session_state.selected_date
        st.subheader(f"Selected date: {selected.strftime('%A, %d %B %Y')}")

        daily_notes = get_daily_notes(user_id, selected)
        daily_expenses = get_daily_expenses(user_id, selected)
        daily_total = sum(float(row["amount"]) for row in daily_expenses)

        c1, c2 = st.columns(2)
        c1.metric("Daily notes", len(daily_notes))
        c2.metric("Daily expenditure", f"₹{daily_total:,.2f}")

        st.divider()
        tab_daily, tab_weekly, tab_expenses = st.tabs(
            ["📝 Daily Notes", "📌 Weekly Notes", "💰 Expenditure"]
        )
        with tab_daily:
            show_daily_notes(user_id, selected)
        with tab_weekly:
            show_weekly_notes(user_id, selected)
        with tab_expenses:
            show_daily_expenses(user_id, selected)

        st.divider()
        show_monthly_summary(user_id, year, month)

    else:
        monthly_tab, overall_tab = st.tabs(["📅 Monthly expenditure", "🌐 Overall expenditure"])
        with monthly_tab:
            show_monthly_summary(user_id, year, month)
        with overall_tab:
            show_overall_summary(user_id)


# ============================================================
# APP ENTRY POINT
# ============================================================
def main():
    initialize_session()
    try:
        get_firestore_client()
    except Exception as exc:
        st.error("Could not connect to Firebase Firestore.")
        st.code(str(exc))
        st.info("Check the Firebase setup instructions and Streamlit Secrets before using the planner.")
        st.stop()

    if st.session_state.authenticated and st.session_state.user:
        show_dashboard()
    else:
        show_auth_screen()


if __name__ == "__main__":
    main()
