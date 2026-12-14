import calendar
import json
import uuid
import textwrap
from datetime import date, datetime, timedelta

import gspread
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials

st.set_page_config(page_title="My Personal Planner", page_icon="📅", layout="wide", initial_sidebar_state="expanded")

CATEGORIES = ["Food", "Groceries", "Travel", "Shopping", "Bills", "Medical", "Education", "Entertainment", "Rent", "Personal", "Other"]
HEADERS = {
    "DailyNotes": ["id", "note_date", "note", "created_at", "updated_at"],
    "WeeklyNotes": ["id", "week_start", "note", "created_at", "updated_at"],
    "Expenses": ["id", "expense_date", "category", "description", "amount", "created_at", "updated_at"],
}

st.markdown("""
<style>
.block-container{max-width:1500px;padding-top:1.2rem;padding-bottom:3rem}
div[data-testid="stMetric"]{border:1px solid rgba(128,128,128,.25);border-radius:12px;padding:12px}
div.stButton>button{min-height:2.6rem;border-radius:9px;white-space:pre-wrap}
@media(max-width:768px){.block-container{padding-left:.65rem;padding-right:.65rem;padding-top:.7rem}h1{font-size:1.6rem!important}}
</style>
""", unsafe_allow_html=True)

# -------------------- GOOGLE SHEETS CONNECTION --------------------
@st.cache_resource
def get_spreadsheet():
    if "gcp_service_account" not in st.secrets or "spreadsheet_id" not in st.secrets:
        raise RuntimeError("Missing [gcp_service_account] credentials or spreadsheet_id in Streamlit Secrets.")
    scopes = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive.file"]
    # Streamlit TOML may contain either real newlines or literal \n sequences.
    # Normalize both, and repair a key pasted without PEM header/footer lines.
    service_account_info = dict(st.secrets["gcp_service_account"])
    private_key = str(service_account_info.get("private_key", "")).strip()
    private_key = private_key.replace("\\n", "\n").replace("\r\n", "\n")
    if private_key and "-----BEGIN PRIVATE KEY-----" not in private_key:
        # Accept the base64 body alone, but reject unrelated/malformed text.
        key_body = "".join(private_key.split())
        if key_body.startswith("MII"):
            private_key = "-----BEGIN PRIVATE KEY-----\n" + "\n".join(textwrap.wrap(key_body, 64)) + "\n-----END PRIVATE KEY-----\n"
    service_account_info["private_key"] = private_key
    credentials = Credentials.from_service_account_info(service_account_info, scopes=scopes)
    client = gspread.authorize(credentials)
    return client.open_by_key(st.secrets["spreadsheet_id"])


@st.cache_resource
def ensure_worksheets():
    spreadsheet = get_spreadsheet()
    for title, headers in HEADERS.items():
        try:
            ws = spreadsheet.worksheet(title)
        except gspread.WorksheetNotFound:
            ws = spreadsheet.add_worksheet(title=title, rows=1000, cols=max(10, len(headers)))
        first = ws.row_values(1)
        if not first:
            ws.append_row(headers, value_input_option="RAW")
        elif first != headers:
            raise RuntimeError(f"The header row in tab '{title}' does not match the expected columns. Do not edit the first row; expected: {headers}")


@st.cache_resource
def worksheet(tab):
    """Reuse worksheet handles instead of repeatedly resolving sheet metadata."""
    return get_spreadsheet().worksheet(tab)


@st.cache_data(ttl=30, show_spinner=False)
def all_rows(tab):
    """Read each tab at most once per 30 seconds, then reuse the snapshot."""
    values = worksheet(tab).get_all_records()
    return [dict(row) for row in values if row.get("id")]


def invalidate_data_cache():
    # Call after every successful write so the next rerun shows the new data.
    all_rows.clear()


def add_row(tab, row):
    ws = worksheet(tab)
    headers = HEADERS[tab]
    ws.append_row([row.get(h, "") for h in headers], value_input_option="USER_ENTERED")
    invalidate_data_cache()


def update_row(tab, record_id, changes):
    ws = worksheet(tab)
    headers = HEADERS[tab]
    id_col = headers.index("id") + 1
    values = ws.get_all_values()
    target_row = next((i + 1 for i, row in enumerate(values[1:], start=1)
                       if row and str(row[0]) == str(record_id)), None)
    if not target_row:
        raise ValueError("Record not found. Refresh the page and try again.")
    current = values[target_row - 1] if target_row <= len(values) else []
    current += [""] * (len(headers) - len(current))
    row_data = dict(zip(headers, current))
    row_data.update(changes)
    ws.update(range_name=f"A{target_row}:{gspread.utils.rowcol_to_a1(target_row, len(headers))}", values=[[row_data.get(h, "") for h in headers]], value_input_option="USER_ENTERED")
    invalidate_data_cache()


def delete_row(tab, record_id):
    ws = worksheet(tab)
    id_col = HEADERS[tab].index("id") + 1
    values = ws.get_all_values()
    target_row = next((i + 1 for i, row in enumerate(values[1:], start=1)
                       if row and str(row[0]) == str(record_id)), None)
    if target_row:
        ws.delete_rows(target_row)
        invalidate_data_cache()


def stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")

# -------------------- DATA ACCESS --------------------
def get_daily_notes(selected):
    rows = [r for r in all_rows("DailyNotes") if str(r.get("note_date")) == selected.isoformat()]
    return sorted(rows, key=lambda r: str(r.get("created_at", "")), reverse=True)


def add_daily_note(selected, note):
    add_row("DailyNotes", {"id": uuid.uuid4().hex, "note_date": selected.isoformat(), "note": note.strip(), "created_at": stamp(), "updated_at": stamp()})


def get_weekly_notes(week_start):
    rows = [r for r in all_rows("WeeklyNotes") if str(r.get("week_start")) == week_start.isoformat()]
    return sorted(rows, key=lambda r: str(r.get("created_at", "")), reverse=True)


def add_weekly_note(week_start, note):
    add_row("WeeklyNotes", {"id": uuid.uuid4().hex, "week_start": week_start.isoformat(), "note": note.strip(), "created_at": stamp(), "updated_at": stamp()})


def get_daily_expenses(selected):
    rows = [r for r in all_rows("Expenses") if str(r.get("expense_date")) == selected.isoformat()]
    return sorted(rows, key=lambda r: str(r.get("created_at", "")), reverse=True)


def add_expense(selected, category, description, amount):
    add_row("Expenses", {"id": uuid.uuid4().hex, "expense_date": selected.isoformat(), "category": category.strip(), "description": description.strip(), "amount": float(amount), "created_at": stamp(), "updated_at": stamp()})


def get_all_expenses():
    rows = all_rows("Expenses")
    for row in rows:
        try: row["amount"] = float(str(row.get("amount", 0)).replace(",", ""))
        except (ValueError, TypeError): row["amount"] = 0.0
    rows.sort(key=lambda r: (str(r.get("expense_date", "")), str(r.get("created_at", ""))), reverse=True)
    return pd.DataFrame(rows, columns=["expense_date", "category", "description", "amount"])


def get_month_expenses(year, month):
    df = get_all_expenses()
    if df.empty: return df
    prefix = f"{year:04d}-{month:02d}-"
    return df[df["expense_date"].astype(str).str.startswith(prefix)].copy()


def get_calendar_indicators(year, month):
    notes, expenses = {}, {}
    start = date(year, month, 1)
    end = date(year + (month == 12), (month % 12) + 1, 1)
    for row in all_rows("DailyNotes"):
        d = str(row.get("note_date", ""))
        if start.isoformat() <= d < end.isoformat(): notes[d] = notes.get(d, 0) + 1
    for row in all_rows("Expenses"):
        d = str(row.get("expense_date", ""))
        if start.isoformat() <= d < end.isoformat():
            item = expenses.setdefault(d, {"count": 0, "total": 0.0})
            item["count"] += 1
            try: item["total"] += float(str(row.get("amount", 0)).replace(",", ""))
            except (ValueError, TypeError): pass
    return notes, expenses


def week_start_for(day):
    return day - timedelta(days=(day.weekday() + 1) % 7)

# -------------------- UI --------------------
def show_calendar():
    year, month = st.session_state.cal_year, st.session_state.cal_month
    p, t, n = st.columns([1, 2, 1])
    with p:
        if st.button("◀ Previous", use_container_width=True):
            year, month = (year - 1, 12) if month == 1 else (year, month - 1)
            st.session_state.cal_year, st.session_state.cal_month = year, month
            st.rerun()
    with t: st.markdown(f"<h3 style='text-align:center'>{calendar.month_name[month]} {year}</h3>", unsafe_allow_html=True)
    with n:
        if st.button("Next ▶", use_container_width=True):
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
            st.session_state.cal_year, st.session_state.cal_month = year, month
            st.rerun()

    note_map, expense_map = get_calendar_indicators(year, month)
    st.caption("📝 Daily note saved     💰 Expense recorded     🔵 Selected date")
    headings = st.columns([1,1,1,1,1,1,1,2.5])
    for col, name in zip(headings[:7], ["Sun","Mon","Tue","Wed","Thu","Fri","Sat"]):
        col.markdown(f"<div style='text-align:center;font-weight:700'>{name}</div>", unsafe_allow_html=True)
    headings[7].markdown("<div style='text-align:center;font-weight:700'>Weekly notes</div>", unsafe_allow_html=True)
    weeks = calendar.Calendar(firstweekday=6).monthdayscalendar(year, month)
    for wi, week in enumerate(weeks):
        cols = st.columns([1,1,1,1,1,1,1,2.5], gap="small")
        valid = [d for d in week if d]
        ws = week_start_for(date(year, month, valid[0])) if valid else None
        for i, num in enumerate(week):
            with cols[i]:
                if not num:
                    st.write(""); continue
                current = date(year, month, num); key = current.isoformat()
                exp = expense_map.get(key, {"count":0,"total":0})
                marks = ("📝 " if note_map.get(key,0) else "") + ("💰" if exp["count"] else "")
                label = f"{'•' if current == date.today() else ''}{num}\n{marks or ' '}\n{('₹'+format(exp['total'], ',.0f')) if exp['count'] else ' '}"
                if st.button(label, key=f"day_{year}_{month}_{num}", type="primary" if st.session_state.selected_date == current else "secondary", use_container_width=True, help=current.strftime("%A, %d %B %Y")):
                    st.session_state.selected_date = current; st.rerun()
        with cols[7]:
            if ws:
                notes = get_weekly_notes(ws)
                if notes:
                    with st.container(border=True):
                        st.caption(f"{ws:%d %b} – {(ws+timedelta(days=6)):%d %b}")
                        for item in notes: st.markdown("📌 " + str(item.get("note", "")))
                else: st.caption("—")


def show_daily_notes(selected):
    st.subheader(f"📝 Daily Notes — {selected:%d %B %Y}")
    with st.form("add_daily", clear_on_submit=True):
        note = st.text_area("Enter a note", placeholder="Plans, reminders or important activities...", height=100)
        submit = st.form_submit_button("＋ Add daily note", use_container_width=True)
    if submit:
        if note.strip(): add_daily_note(selected, note); st.success("Note saved to Google Sheets."); st.rerun()
        else: st.warning("Please enter a note.")
    rows = get_daily_notes(selected)
    if not rows: st.info("No notes saved for this date.")
    for row in rows:
        rid = str(row["id"])
        with st.expander(f"Note — {str(row.get('created_at',''))[:16]}"):
            edited = st.text_area("Edit note", value=str(row.get("note", "")), key=f"dn_{rid}")
            c1,c2 = st.columns(2)
            if c1.button("Save changes", key=f"dns_{rid}", use_container_width=True):
                if edited.strip(): update_row("DailyNotes", rid, {"note":edited.strip(),"updated_at":stamp()}); st.success("Updated."); st.rerun()
                else: st.warning("Note cannot be empty.")
            if c2.button("Delete", key=f"dnd_{rid}", use_container_width=True): delete_row("DailyNotes",rid); st.success("Deleted."); st.rerun()


def show_weekly_notes(selected):
    ws = week_start_for(selected); we = ws + timedelta(days=6)
    st.subheader("📆 Weekly Planner"); st.caption(f"Sunday {ws:%d %b %Y} – Saturday {we:%d %b %Y}")
    left,right = st.columns(2, gap="large")
    with left:
        with st.form("add_weekly", clear_on_submit=True):
            note = st.text_area("Weekly goal, task or reminder", height=150, placeholder="Tasks, goals, reminders...")
            submit = st.form_submit_button("＋ Save weekly note", use_container_width=True)
        if submit:
            if note.strip(): add_weekly_note(ws,note); st.success("Weekly note saved."); st.rerun()
            else: st.warning("Please enter a note.")
    with right:
        st.markdown("#### 📌 Saved notes for this week")
        rows = get_weekly_notes(ws)
        if not rows: st.info("No weekly notes saved yet.")
        for row in rows:
            rid=str(row["id"])
            with st.container(border=True):
                st.markdown(str(row.get("note","")))
                with st.expander("Edit this note"):
                    edited=st.text_area("Note",value=str(row.get("note","")),key=f"wn_{rid}")
                    c1,c2=st.columns(2)
                    if c1.button("Save",key=f"wns_{rid}",use_container_width=True):
                        if edited.strip(): update_row("WeeklyNotes",rid,{"note":edited.strip(),"updated_at":stamp()}); st.rerun()
                        else: st.warning("Note cannot be empty.")
                    if c2.button("Delete",key=f"wnd_{rid}",use_container_width=True): delete_row("WeeklyNotes",rid); st.rerun()


def show_expenses(selected):
    st.subheader(f"💰 Expenditure — {selected:%d %B %Y}")
    with st.form("add_expense",clear_on_submit=True):
        category=st.selectbox("Category",CATEGORIES); custom=st.text_input("Custom category (optional)")
        amount=st.number_input("Amount (₹)",min_value=0.0,value=0.0,step=10.0); description=st.text_input("Description",max_chars=250)
        submit=st.form_submit_button("＋ Add expenditure",use_container_width=True)
    if submit:
        final=custom.strip() or category
        if amount<=0: st.warning("Enter an amount greater than zero.")
        elif len(final)>60: st.warning("Category must not exceed 60 characters.")
        else: add_expense(selected,final,description,amount); st.success("Expense saved to Google Sheets."); st.rerun()
    rows=[r for r in all_rows("Expenses") if str(r.get("expense_date"))==selected.isoformat()]
    total=sum(float(str(r.get("amount",0)).replace(",","")) for r in rows)
    st.metric("Total daily expenditure",f"₹{total:,.2f}")
    if not rows: st.info("No expenditure recorded for this date.")
    for row in sorted(rows,key=lambda x:str(x.get("created_at","")),reverse=True):
        rid=str(row["id"])
        try: old_amount=float(str(row.get("amount",0)).replace(",",""))
        except ValueError: old_amount=0.01
        with st.expander(f"{row.get('category','')} — ₹{old_amount:,.2f}"):
            cat=st.text_input("Category",value=str(row.get("category","")),key=f"ec_{rid}",max_chars=60)
            desc=st.text_input("Description",value=str(row.get("description","")),key=f"ed_{rid}",max_chars=250)
            amt=st.number_input("Amount (₹)",min_value=0.01,value=max(0.01,old_amount),step=10.0,key=f"ea_{rid}")
            c1,c2=st.columns(2)
            if c1.button("Save changes",key=f"es_{rid}",use_container_width=True):
                if cat.strip(): update_row("Expenses",rid,{"category":cat.strip(),"description":desc.strip(),"amount":amt,"updated_at":stamp()}); st.rerun()
                else: st.warning("Category cannot be empty.")
            if c2.button("Delete",key=f"edl_{rid}",use_container_width=True): delete_row("Expenses",rid); st.rerun()


def show_monthly_summary(year,month):
    st.subheader(f"📊 Expense Summary — {calendar.month_name[month]} {year}")
    df=get_month_expenses(year,month)
    if df.empty: st.info("No expenditure recorded for this month."); return
    df["amount"]=pd.to_numeric(df["amount"],errors="coerce").fillna(0)
    total=float(df.amount.sum()); count=len(df)
    a,b,c=st.columns(3); a.metric("Total spent",f"₹{total:,.2f}"); b.metric("Transactions",count); c.metric("Average transaction",f"₹{total/count:,.2f}")
    st.markdown("#### Category-wise breakdown"); cats=df.groupby("category")["amount"].sum().sort_values(ascending=False); st.bar_chart(cats)
    st.dataframe(cats.rename("Total (₹)").reset_index(),hide_index=True,use_container_width=True)
    st.markdown("#### Daily expenditure"); daily=df.groupby("expense_date")["amount"].sum().sort_index(); st.bar_chart(daily)
    st.markdown("#### Transactions"); st.dataframe(df.rename(columns={"expense_date":"Date","category":"Category","description":"Description","amount":"Amount (₹)"}),hide_index=True,use_container_width=True)
    st.download_button("⬇️ Download monthly expenses (CSV)",df.to_csv(index=False).encode("utf-8-sig"),file_name=f"expenses_{year}_{month:02d}.csv",mime="text/csv",use_container_width=True)


def show_overall_summary():
    st.subheader("🌐 Overall Expenditure — All Time"); df=get_all_expenses()
    if df.empty: st.info("No expenditure recorded yet."); return
    df["amount"]=pd.to_numeric(df["amount"],errors="coerce").fillna(0); dates=pd.to_datetime(df["expense_date"],errors="coerce"); df=df.assign(_date=dates).dropna(subset=["_date"])
    total=float(df.amount.sum()); count=len(df)
    a,b,c=st.columns(3); a.metric("Total expenditure (all time)",f"₹{total:,.2f}"); b.metric("Total transactions",f"{count:,}"); c.metric("Average per transaction",f"₹{total/count:,.2f}")
    st.caption(f"Records from {df._date.min():%d %b %Y} to {df._date.max():%d %b %Y}")
    st.markdown("#### All-time category-wise breakdown"); cats=df.groupby("category")["amount"].sum().sort_values(ascending=False); st.bar_chart(cats); st.dataframe(cats.rename("Total (₹)").reset_index(),hide_index=True,use_container_width=True)
    st.markdown("#### Month-wise expenditure"); monthly=df.assign(month=df._date.dt.to_period("M").astype(str)).groupby("month")["amount"].sum().sort_index(); st.bar_chart(monthly)
    export=df.drop(columns=["_date"]).copy(); export["expense_date"]=pd.to_datetime(export["expense_date"]).dt.strftime("%Y-%m-%d")
    st.dataframe(export.rename(columns={"expense_date":"Date","category":"Category","description":"Description","amount":"Amount (₹)"}),hide_index=True,use_container_width=True)
    st.download_button("⬇️ Download all-time expenses (CSV)",export.to_csv(index=False).encode("utf-8-sig"),file_name="all_time_expenses.csv",mime="text/csv",use_container_width=True)


def backup_json():
    return json.dumps({"exported_at":stamp(),"daily_notes":all_rows("DailyNotes"),"weekly_notes":all_rows("WeeklyNotes"),"expenses":all_rows("Expenses")},ensure_ascii=False,indent=2).encode("utf-8")


def main():
    st.title("📅 My Personal Planner")
    st.caption("Your private planner. Notes and expenses are stored in your Google Sheets spreadsheet — no planner account or password required.")
    try:
        ensure_worksheets()
        # Verify read/write access before presenting the app.
        spreadsheet=get_spreadsheet()
    except Exception as exc:
        st.error("Could not connect to your Google Sheet. Check the setup steps and Streamlit Secrets.")
        st.code(str(exc)); st.stop()
    if "selected_date" not in st.session_state: st.session_state.selected_date=date.today()
    if "cal_year" not in st.session_state: st.session_state.cal_year=date.today().year
    if "cal_month" not in st.session_state: st.session_state.cal_month=date.today().month
    with st.sidebar:
        st.title("My Planner")
        st.caption(f"Connected spreadsheet: {spreadsheet.title}")
        st.download_button("⬇️ Download full data backup (JSON)",backup_json(),file_name="personal_planner_backup.json",mime="application/json",use_container_width=True)
        page=st.radio("Navigation",["Monthly Calendar","Expense Summary"])
        st.divider(); st.caption("Data is saved directly to your Google Sheets file.")
    year,month=st.session_state.cal_year,st.session_state.cal_month
    if page=="Monthly Calendar":
        show_calendar(); st.divider(); selected=st.session_state.selected_date
        st.subheader(f"Selected date: {selected:%A, %d %B %Y}")
        notes=get_daily_notes(selected); expenses=get_daily_expenses(selected); total=sum(float(str(r.get("amount",0)).replace(",","")) for r in expenses)
        a,b=st.columns(2); a.metric("Daily notes",len(notes)); b.metric("Daily expenditure",f"₹{total:,.2f}")
        tab1,tab2,tab3=st.tabs(["📝 Daily Notes","📌 Weekly Notes","💰 Expenditure"])
        with tab1: show_daily_notes(selected)
        with tab2: show_weekly_notes(selected)
        with tab3: show_expenses(selected)
        st.divider(); show_monthly_summary(year,month)
    else:
        m,o=st.tabs(["📅 Monthly expenditure","🌐 Overall expenditure"])
        with m: show_monthly_summary(year,month)
        with o: show_overall_summary()

if __name__=="__main__": main()
