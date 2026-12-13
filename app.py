
import os
import hmac
import sqlite3
import hashlib
import secrets
import calendar
from pathlib import Path
from datetime import date, datetime, timedelta
from contextlib import contextmanager

import streamlit as st
import pandas as pd


# ============================================================
# 1. APPLICATION CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="My Personal Planner",
    page_icon="📅",
    layout="wide",
    initial_sidebar_state="expanded"
)

APP_TITLE = "My Personal Planner"

# Set DATABASE_PATH as an environment variable in deployment.
# Default: local data/planner.db
DATA_DIR = Path("data")
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = os.environ.get(
    "DATABASE_PATH",
    str(DATA_DIR / "planner.db")
)

CURRENCY = "₹"

# Password hashing configuration
HASH_ITERATIONS = 600_000


# ============================================================
# 2. CUSTOM CSS - RESPONSIVE UI
# ============================================================

st.markdown("""
<style>
    .block-container {
        padding-top: 1.5rem;
        padding-bottom: 3rem;
        max-width: 1450px;
    }

    .main-title {
        font-size: 30px;
        font-weight: 750;
        margin-bottom: 4px;
    }

    .sub-title {
        color: #888;
        font-size: 14px;
        margin-bottom: 25px;
    }

    .section-heading {
        font-size: 21px;
        font-weight: 700;
        margin-top: 15px;
        margin-bottom: 12px;
    }

    .info-card {
        padding: 16px;
        border: 1px solid rgba(128,128,128,0.25);
        border-radius: 13px;
        margin-bottom: 12px;
    }

    .calendar-header {
        text-align: center;
        font-weight: 700;
        padding: 8px 0;
        font-size: 13px;
    }

    .small-muted {
        color: #888;
        font-size: 12px;
    }

    div[data-testid="stMetric"] {
        border: 1px solid rgba(128,128,128,0.22);
        padding: 14px;
        border-radius: 12px;
    }

    div.stButton > button {
        border-radius: 9px;
        min-height: 42px;
    }

    div[data-testid="stForm"] {
        border-radius: 12px;
    }

    @media (max-width: 768px) {
        .block-container {
            padding-left: 0.65rem;
            padding-right: 0.65rem;
            padding-top: 0.8rem;
        }

        .main-title {
            font-size: 24px;
        }

        .section-heading {
            font-size: 18px;
        }

        .calendar-header {
            font-size: 10px;
        }

        div[data-testid="stMetric"] {
            padding: 8px;
        }
    }
</style>
""", unsafe_allow_html=True)


# ============================================================
# 3. DATABASE CONNECTION
# ============================================================

@contextmanager
def get_db():
    connection = sqlite3.connect(
        DB_PATH,
        timeout=30
    )

    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")

    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database():

    with get_db() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                password_salt TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                note_date TEXT NOT NULL,
                note TEXT NOT NULL,
                created_at TEXT NOT NULL,

                FOREIGN KEY(user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS weekly_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                week_start TEXT NOT NULL,
                note TEXT NOT NULL,
                created_at TEXT NOT NULL,

                FOREIGN KEY(user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                expense_date TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT,
                amount REAL NOT NULL CHECK(amount > 0),
                created_at TEXT NOT NULL,

                FOREIGN KEY(user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_daily_notes
            ON daily_notes(user_id, note_date)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_weekly_notes
            ON weekly_notes(user_id, week_start)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_expenses
            ON expenses(user_id, expense_date)
        """)


initialize_database()


# ============================================================
# 4. PASSWORD SECURITY
# ============================================================

def hash_password(password, salt=None):

    if salt is None:
        salt = secrets.token_bytes(32)

    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        HASH_ITERATIONS
    )

    return (
        password_hash.hex(),
        salt.hex()
    )


def verify_password(password, saved_hash, saved_salt):

    try:
        salt = bytes.fromhex(saved_salt)

        calculated_hash, _ = hash_password(
            password,
            salt
        )

        return hmac.compare_digest(
            calculated_hash,
            saved_hash
        )

    except (ValueError, TypeError):
        return False


# ============================================================
# 5. USER AUTHENTICATION
# ============================================================

def register_user(username, password):

    username = username.strip()

    if len(username) < 3:
        return False, "Username must contain at least 3 characters."

    if len(username) > 50:
        return False, "Username must not exceed 50 characters."

    if len(password) < 8:
        return False, "Password must contain at least 8 characters."

    if len(password) > 1024:
        return False, "Password is too long."

    password_hash, salt = hash_password(password)

    try:
        with get_db() as conn:

            conn.execute("""
                INSERT INTO users (
                    username,
                    password_hash,
                    password_salt,
                    created_at
                )
                VALUES (?, ?, ?, ?)
            """, (
                username,
                password_hash,
                salt,
                datetime.now().isoformat()
            ))

        return True, "Account created successfully."

    except sqlite3.IntegrityError:
        return False, "Username already exists. Please login."


def authenticate_user(username, password):

    with get_db() as conn:

        user = conn.execute("""
            SELECT *
            FROM users
            WHERE username = ?
        """, (username.strip(),)).fetchone()

    if user is None:
        return None

    if verify_password(
        password,
        user["password_hash"],
        user["password_salt"]
    ):
        return {
            "id": user["id"],
            "username": user["username"]
        }

    return None


# ============================================================
# 6. SESSION MANAGEMENT
# ============================================================

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

if "user" not in st.session_state:
    st.session_state.user = None

if "selected_date" not in st.session_state:
    st.session_state.selected_date = date.today()

if "calendar_year" not in st.session_state:
    st.session_state.calendar_year = date.today().year

if "calendar_month" not in st.session_state:
    st.session_state.calendar_month = date.today().month


def logout():

    st.session_state.authenticated = False
    st.session_state.user = None
    st.session_state.selected_date = date.today()

    for key in list(st.session_state.keys()):
        if key.startswith("edit_"):
            del st.session_state[key]

    st.rerun()


# ============================================================
# 7. AUTHENTICATION SCREEN
# ============================================================

def authentication_screen():

    st.markdown(
        '<div class="main-title">📅 My Personal Planner</div>',
        unsafe_allow_html=True
    )

    st.markdown(
        '<div class="sub-title">'
        'Manage your dates, notes, weekly plans and expenses.'
        '</div>',
        unsafe_allow_html=True
    )

    left, center, right = st.columns([1, 1.5, 1])

    with center:

        st.markdown("### Welcome!")

        login_tab, register_tab = st.tabs([
            "Login",
            "Create Account"
        ])

        with login_tab:

            with st.form("login_form"):

                username = st.text_input(
                    "Username",
                    max_chars=50
                )

                password = st.text_input(
                    "Password",
                    type="password"
                )

                submitted = st.form_submit_button(
                    "Login",
                    use_container_width=True
                )

                if submitted:

                    user = authenticate_user(
                        username,
                        password
                    )

                    if user:

                        st.session_state.authenticated = True
                        st.session_state.user = user

                        st.session_state.selected_date = date.today()

                        st.success("Login successful!")

                        st.rerun()

                    else:
                        st.error("Invalid username or password.")

        with register_tab:

            with st.form("register_form"):

                new_username = st.text_input(
                    "Choose username",
                    max_chars=50
                )

                new_password = st.text_input(
                    "Create password",
                    type="password"
                )

                confirm_password = st.text_input(
                    "Confirm password",
                    type="password"
                )

                submitted = st.form_submit_button(
                    "Create Account",
                    use_container_width=True
                )

                if submitted:

                    if new_password != confirm_password:
                        st.error("Passwords do not match.")

                    else:

                        success, message = register_user(
                            new_username,
                            new_password
                        )

                        if success:
                            st.success(message + " Please login.")

                        else:
                            st.error(message)


# ============================================================
# 8. DATE AND CALENDAR HELPERS
# ============================================================

def get_month_name(year, month):

    return date(year, month, 1).strftime("%B %Y")


def move_month(year, month, direction):

    month += direction

    if month > 12:
        month = 1
        year += 1

    elif month < 1:
        month = 12
        year -= 1

    return year, month


def get_week_start(selected_date):

    return selected_date - timedelta(
        days=selected_date.weekday()
    )


def format_date(value):

    return value.strftime("%d %B %Y")


# ============================================================
# 9. DAILY NOTES DATABASE FUNCTIONS
# ============================================================

def add_daily_note(user_id, note_date, note):

    with get_db() as conn:

        conn.execute("""
            INSERT INTO daily_notes (
                user_id,
                note_date,
                note,
                created_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            user_id,
            note_date.isoformat(),
            note.strip(),
            datetime.now().isoformat()
        ))


def get_daily_notes(user_id, note_date):

    with get_db() as conn:

        return conn.execute("""
            SELECT *
            FROM daily_notes
            WHERE user_id = ?
            AND note_date = ?
            ORDER BY id DESC
        """, (
            user_id,
            note_date.isoformat()
        )).fetchall()


def update_daily_note(user_id, note_id, note):

    with get_db() as conn:

        conn.execute("""
            UPDATE daily_notes
            SET note = ?
            WHERE id = ?
            AND user_id = ?
        """, (
            note.strip(),
            note_id,
            user_id
        ))


def delete_daily_note(user_id, note_id):

    with get_db() as conn:

        conn.execute("""
            DELETE FROM daily_notes
            WHERE id = ?
            AND user_id = ?
        """, (
            note_id,
            user_id
        ))


# ============================================================
# 10. WEEKLY NOTES DATABASE FUNCTIONS
# ============================================================

def add_weekly_note(user_id, week_start, note):

    with get_db() as conn:

        conn.execute("""
            INSERT INTO weekly_notes (
                user_id,
                week_start,
                note,
                created_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            user_id,
            week_start.isoformat(),
            note.strip(),
            datetime.now().isoformat()
        ))


def get_weekly_notes(user_id, week_start):

    with get_db() as conn:

        return conn.execute("""
            SELECT *
            FROM weekly_notes
            WHERE user_id = ?
            AND week_start = ?
            ORDER BY id DESC
        """, (
            user_id,
            week_start.isoformat()
        )).fetchall()


def update_weekly_note(user_id, note_id, note):

    with get_db() as conn:

        conn.execute("""
            UPDATE weekly_notes
            SET note = ?
            WHERE id = ?
            AND user_id = ?
        """, (
            note.strip(),
            note_id,
            user_id
        ))


def delete_weekly_note(user_id, note_id):

    with get_db() as conn:

        conn.execute("""
            DELETE FROM weekly_notes
            WHERE id = ?
            AND user_id = ?
        """, (
            note_id,
            user_id
        ))


# ============================================================
# 11. EXPENSE DATABASE FUNCTIONS
# ============================================================

def add_expense(
    user_id,
    expense_date,
    category,
    description,
    amount
):

    with get_db() as conn:

        conn.execute("""
            INSERT INTO expenses (
                user_id,
                expense_date,
                category,
                description,
                amount,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            user_id,
            expense_date.isoformat(),
            category.strip(),
            description.strip(),
            float(amount),
            datetime.now().isoformat()
        ))


def get_daily_expenses(user_id, expense_date):

    with get_db() as conn:

        return conn.execute("""
            SELECT *
            FROM expenses
            WHERE user_id = ?
            AND expense_date = ?
            ORDER BY id DESC
        """, (
            user_id,
            expense_date.isoformat()
        )).fetchall()


def update_expense(
    user_id,
    expense_id,
    category,
    description,
    amount
):

    with get_db() as conn:

        conn.execute("""
            UPDATE expenses
            SET category = ?,
                description = ?,
                amount = ?
            WHERE id = ?
            AND user_id = ?
        """, (
            category.strip(),
            description.strip(),
            float(amount),
            expense_id,
            user_id
        ))


def delete_expense(user_id, expense_id):

    with get_db() as conn:

        conn.execute("""
            DELETE FROM expenses
            WHERE id = ?
            AND user_id = ?
        """, (
            expense_id,
            user_id
        ))


def get_month_expenses(user_id, year, month):

    first_day = date(year, month, 1)

    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)

    with get_db() as conn:

        return conn.execute("""
            SELECT *
            FROM expenses
            WHERE user_id = ?
            AND expense_date >= ?
            AND expense_date < ?
            ORDER BY expense_date DESC, id DESC
        """, (
            user_id,
            first_day.isoformat(),
            next_month.isoformat()
        )).fetchall()


# ============================================================
# 12. MONTHLY CALENDAR DATA
# ============================================================

def get_calendar_data(user_id, year, month):

    first_day = date(year, month, 1)

    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)

    with get_db() as conn:

        notes = conn.execute("""
            SELECT note_date, COUNT(*) AS total
            FROM daily_notes
            WHERE user_id = ?
            AND note_date >= ?
            AND note_date < ?
            GROUP BY note_date
        """, (
            user_id,
            first_day.isoformat(),
            next_month.isoformat()
        )).fetchall()

        expenses = conn.execute("""
            SELECT
                expense_date,
                COUNT(*) AS total,
                SUM(amount) AS amount
            FROM expenses
            WHERE user_id = ?
            AND expense_date >= ?
            AND expense_date < ?
            GROUP BY expense_date
        """, (
            user_id,
            first_day.isoformat(),
            next_month.isoformat()
        )).fetchall()

    note_map = {
        row["note_date"]: row["total"]
        for row in notes
    }

    expense_map = {
        row["expense_date"]: {
            "count": row["total"],
            "amount": row["amount"] or 0
        }
        for row in expenses
    }

    return note_map, expense_map


# ============================================================
# 13. MONTHLY CALENDAR UI
# ============================================================

def show_monthly_calendar(user_id):

    year = st.session_state.calendar_year
    month = st.session_state.calendar_month

    previous_col, title_col, next_col = st.columns([1, 3, 1])

    with previous_col:

        if st.button("◀ Previous", use_container_width=True):

            year, month = move_month(year, month, -1)

            st.session_state.calendar_year = year
            st.session_state.calendar_month = month

            st.re
