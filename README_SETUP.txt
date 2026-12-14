PERSONAL PLANNER - FIREBASE FIRESTORE VERSION

WHAT CHANGED
- The planner stores users, daily notes, weekly notes and expenses in Firebase Cloud Firestore.
- It no longer uses a local SQLite database on the Streamlit server.
- It keeps Sunday-to-Saturday weeks, weekly note text beside its calendar week, daily note markers, monthly expenses and all-time expenditure.
- A signed-in user can download a JSON backup of their notes and expenses from the sidebar.

FIREBASE SETUP (FREE SPARK PLAN)
1. Open https://console.firebase.google.com/ and create a Firebase project.
2. In the project, open Build > Firestore Database > Create database.
3. Choose production mode and a region. Create the database.
4. Open Project settings > Service accounts.
5. Select Generate new private key and download the JSON key. Keep it private; never commit it to GitHub.
6. Open Streamlit Community Cloud > your app > Settings > Secrets.
7. Add the following TOML, copying the matching values from the downloaded service-account JSON:

[firebase]
type = "service_account"
project_id = "YOUR_PROJECT_ID"
private_key_id = "YOUR_PRIVATE_KEY_ID"
private_key = """-----BEGIN PRIVATE KEY-----
PASTE_THE_PRIVATE_KEY_CONTENT_HERE
-----END PRIVATE KEY-----
"""
client_email = "YOUR_SERVICE_ACCOUNT_EMAIL"
client_id = "YOUR_CLIENT_ID"
token_uri = "https://oauth2.googleapis.com/token"
auth_uri = "https://accounts.google.com/o/oauth2/auth"
auth_provider_x509_cert_url = "https://www.googleapis.com/oauth2/v1/certs"
client_x509_cert_url = "YOUR_CLIENT_CERTIFICATE_URL"
universe_domain = "googleapis.com"

8. Replace app.py and requirements.txt in your GitHub repository with the files in this folder.
9. Commit and push, then reboot the Streamlit app.
10. Create a test account and add a test note. Restart/reboot the app and confirm the note is still present before relying on it.

IMPORTANT DATA MIGRATION
This new Firestore app does not automatically import the old SQLite database. If you can obtain the old planner.db file, use the included migrate_sqlite_to_firestore.py script (instructions are printed by that script) to copy old users, notes and expenses. Do not delete or overwrite the old database until you have verified the migrated data.
If the old SQLite file was stored only on an ephemeral Streamlit server and has already been discarded, the app cannot reconstruct those records. Check any local copy, backups, or Git history (only if the database was previously committed) before concluding it is unrecoverable.

BACKUPS
Use “Download full data backup” in the planner sidebar regularly and keep the downloaded JSON file somewhere separate from the hosting account. Firestore free-tier quotas are generous for a personal planner but not unlimited. Firestore does not automatically provide free point-in-time restore/backup features on the Spark plan.

SECURITY
- Never upload the service-account JSON or private key to GitHub.
- Store credentials only in Streamlit Secrets.
- Do not make the Firestore service-account key public.
- Use a strong unique password for each planner account.
