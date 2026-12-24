# OlaMent Tournament Network

OlaMent is a tournament network for players and organizers. Discover events, request a spot, follow organizer updates, and manage tournaments from one place.

## Run locally

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000. The SQLite database is created automatically in the `instance` folder.
The local server does not use Flask's automatic reloader, so it will not start additional Python processes when files change.

## Admin and organizer payments

The local demo creates an OlaMent admin account on first startup:

- Email: `admin@olament.local`
- Password: `Admin123!`

Change these values before deployment with `OLAMENT_ADMIN_NAME`, `OLAMENT_ADMIN_EMAIL`, and `OLAMENT_ADMIN_PASSWORD`. The admin panel manages users, account roles, tournaments, and organizer payment submissions.

Organizer payments are recorded as manual submissions for admin review. This demo does not process cards, UPI, or bank transfers, and it does not verify payment proof automatically.

Publishing a tournament requires a ₹100 INR UPI listing-fee payment to the OlaMent admin. The organizer enters the UPI transaction reference (and may add a proof link) when submitting the tournament. The tournament stays private until an admin approves the payment; organizers can resubmit rejected payments, and admins can reopen a rejection for review if it was made by mistake. Configure the admin-owned fee and UPI link before deployment with `OLAMENT_TOURNAMENT_FEE` and `OLAMENT_TOURNAMENT_UPI_URL`. These are manual payments; OlaMent does not initiate or verify the transfer automatically.

## NEON ARENA interface

The responsive frontend uses the NEON ECLIPSE palette: midnight surfaces with electric violet and cyan accents, Space Grotesk headings, tournament artwork, responsive event cards, and player and organizer dashboards. The skill-level filter is applied to the tournament results returned by the existing discovery API; no backend routes or API contracts were changed for the redesign.

## Interface smoke-test checklist

- Check the landing page, navigation, popular-game shortcuts, tournament cards, and details dialog on desktop.
- Search by event, game, and location; combine game, format, and skill filters, then clear the filters.
- Register or sign in as a player and confirm tournament requests, withdrawal, status groups, and history in the dashboard.
- Register or sign in as an organizer and confirm tournament creation, registration counts, approvals, and tournament editing.
- Check dialogs, card actions, filters, and horizontal page overflow at tablet and phone widths.
- Test keyboard focus, password visibility, error messages, and reduced-motion behavior.

## Accounts and flow

- Create an organizer account, submit the admin listing fee, and wait for approval before a tournament is published; organizers can then accept or decline player requests.
- Organizers can edit all details for their own upcoming tournaments from the dashboard; past tournaments are read-only.
- Create a player account to search events, request a spot, and manage registrations from the dashboard.
- Organizers can optionally add an entry fee and payment link or instructions. Payments are arranged directly between players and organizers; OlaMent does not process or verify them.
- Tournament entry payment links may use an `http`/`https` URL or a valid UPI deep link (`upi://pay` with a payee address).
- Organizers can add an optional livestream URL; players can open it from the tournament card or details.
- Organizers can view full profiles, including email, for players registered in their own tournaments only.
- Organizers can send in-app updates to active tournament registrants; players see them on their dashboard.
- Registered players with pending or accepted requests can start private conversations with that tournament’s organizer; organizers can reply from their dashboard.
- Accepted players can read tournament chat, but only the organizer can post there. Global chat is public to read, signed-in users can post, and authors can edit or delete their own messages. Chats update when refreshed and can include links.
- The public organizer directory links to profiles listing all of each organizer’s tournaments, past and upcoming. Public profiles do not expose email addresses.
- Tournament discovery is public; player contact details are not exposed in the public listing.

For deployment, set a persistent, private `SECRET_KEY`, disable Flask debug mode, and serve the app behind a production WSGI server.

## Deploy a demo to Google Cloud Run

The included `Dockerfile` runs the Flask app with Gunicorn. This demo stores SQLite data at `/tmp/rally.sqlite3`; Cloud Run's local filesystem is temporary and each instance has its own database. Accounts and tournaments can be lost when an instance stops, so do not use this setup for production data.

Install the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install), sign in, select a project with billing enabled, and run these commands in PowerShell from the project folder. Replace `YOUR_PROJECT_ID` and change `us-central1` if needed:

```powershell
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com

$project = gcloud config get-value project
gcloud iam service-accounts create olament-runtime --project=$project
$runtime = "olament-runtime@$project.iam.gserviceaccount.com"
gcloud secrets create olament-secret --replication-policy=automatic --project=$project

$secretFile = Join-Path $env:TEMP "olament-secret.txt"
try {
    python -c "import secrets; print(secrets.token_urlsafe(48), end='')" | Set-Content -Path $secretFile -Encoding ascii -NoNewline
    gcloud secrets versions add olament-secret --data-file=$secretFile --project=$project
} finally {
    Remove-Item $secretFile -ErrorAction SilentlyContinue
}

gcloud secrets add-iam-policy-binding olament-secret --member="serviceAccount:$runtime" --role=roles/secretmanager.secretAccessor --project=$project
gcloud run deploy olament --source . --region us-central1 --allow-unauthenticated --max 1 --concurrency 8 --service-account=$runtime --set-secrets=SECRET_KEY=olament-secret:latest --set-env-vars=DATABASE=/tmp/rally.sqlite3 --project=$project
```

Cloud Run prints the public service URL when deployment succeeds. This deploy command creates billable Google Cloud resources; review your project's pricing and billing before running it. For durable production data, migrate SQLite to a managed database such as Cloud SQL before deployment.