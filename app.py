import os
import secrets
import sqlite3
from datetime import datetime
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from flask import Flask, g, jsonify, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash


ROOT = Path(__file__).resolve().parent


def create_app(test_config=None):
    app = Flask(__name__, static_folder="static")
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        DATABASE=os.environ.get("DATABASE", str(ROOT / "instance" / "rally.sqlite3")),
        OLAMENT_ADMIN_NAME=os.environ.get("OLAMENT_ADMIN_NAME", "OlaMent Admin"),
        OLAMENT_ADMIN_EMAIL=os.environ.get("OLAMENT_ADMIN_EMAIL", "admin@olament.local"),
        OLAMENT_ADMIN_PASSWORD=os.environ.get("OLAMENT_ADMIN_PASSWORD", "Admin123!"),
        TOURNAMENT_LISTING_FEE=os.environ.get("OLAMENT_TOURNAMENT_FEE", "100.00"),
        TOURNAMENT_PAYMENT_URL=os.environ.get(
            "OLAMENT_TOURNAMENT_UPI_URL",
            "upi://pay?pa=7819050578-d20c@ybl&pn=princekumar&am=100&cu=INR",
        ),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if test_config:
        app.config.update(test_config)

    def tournament_payment_info():
        try:
            fee = Decimal(str(app.config["TOURNAMENT_LISTING_FEE"]))
        except InvalidOperation:
            raise RuntimeError("OLAMENT_TOURNAMENT_FEE must be a valid amount.") from None
        if not fee.is_finite() or fee <= 0:
            raise RuntimeError("OLAMENT_TOURNAMENT_FEE must be greater than zero.")
        fee_amount = f"{fee:.2f}"
        payment_url = str(app.config["TOURNAMENT_PAYMENT_URL"])
        parsed_url = urlsplit(payment_url)
        query = dict(parse_qsl(parsed_url.query, keep_blank_values=True))
        if (
            parsed_url.scheme.lower() != "upi"
            or parsed_url.netloc.lower() != "pay"
            or not query.get("pa")
        ):
            raise RuntimeError("OLAMENT_TOURNAMENT_UPI_URL must be a valid UPI payment URL.")
        query["am"] = fee_amount
        query["cu"] = "INR"
        payment_url = urlunsplit((
            parsed_url.scheme, parsed_url.netloc, parsed_url.path,
            urlencode(query), parsed_url.fragment,
        ))
        return {
            "amount": fee_amount,
            "currency": "INR",
            "method": "UPI",
            "payment_url": payment_url,
        }

    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)

    def get_db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        return g.db

    @app.teardown_appcontext
    def close_db(_error=None):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    def initialize_database():
        db = sqlite3.connect(app.config["DATABASE"])
        db.execute("PRAGMA foreign_keys = OFF")
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                display_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('player', 'organizer')),
                handle TEXT NOT NULL DEFAULT '',
                region TEXT NOT NULL DEFAULT '',
                organization TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS tournaments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                organizer_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                game TEXT NOT NULL,
                platform TEXT NOT NULL,
                play_mode TEXT NOT NULL CHECK (play_mode IN ('Online', 'In person')),
                location TEXT NOT NULL DEFAULT '',
                starts_at TEXT NOT NULL,
                capacity INTEGER NOT NULL CHECK (capacity BETWEEN 2 AND 256),
                skill_level TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                entry_fee TEXT NOT NULL DEFAULT '',
                payment_url TEXT NOT NULL DEFAULT '',
                payment_instructions TEXT NOT NULL DEFAULT '',
                stream_url TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'published'
                    CHECK (status IN ('published', 'pending_payment')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS registrations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
                player_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                note TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'accepted', 'rejected', 'withdrawn')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (tournament_id, player_id)
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tournament_id INTEGER REFERENCES tournaments(id) ON DELETE CASCADE,
                sender_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                kind TEXT NOT NULL CHECK (kind IN ('global', 'tournament', 'announcement')),
                body TEXT NOT NULL CHECK (length(body) BETWEEN 1 AND 1000),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS organizer_conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
                player_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (tournament_id, player_id)
            );
            CREATE TABLE IF NOT EXISTS direct_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL REFERENCES organizer_conversations(id) ON DELETE CASCADE,
                sender_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                body TEXT NOT NULL CHECK (length(body) BETWEEN 1 AND 1000),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS admins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                display_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS organizer_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                organizer_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                tournament_id INTEGER REFERENCES tournaments(id) ON DELETE CASCADE,
                amount TEXT NOT NULL,
                currency TEXT NOT NULL DEFAULT 'INR',
                method TEXT NOT NULL,
                transaction_reference TEXT NOT NULL DEFAULT '',
                proof_url TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'approved', 'rejected')),
                reviewer_id INTEGER REFERENCES admins(id) ON DELETE SET NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                reviewed_at TEXT
            );
            CREATE INDEX IF NOT EXISTS tournaments_starts_at ON tournaments(starts_at);
            CREATE INDEX IF NOT EXISTS registrations_tournament ON registrations(tournament_id);
            CREATE INDEX IF NOT EXISTS messages_tournament ON messages(tournament_id, kind, id);
            CREATE INDEX IF NOT EXISTS messages_global ON messages(kind, id);
            CREATE INDEX IF NOT EXISTS direct_messages_conversation ON direct_messages(conversation_id, id);
            """
        )
        tournament_columns = {
            row[1] for row in db.execute("PRAGMA table_info(tournaments)").fetchall()
        }
        for column in ("entry_fee", "payment_url", "payment_instructions", "stream_url"):
            if column not in tournament_columns:
                db.execute(
                    f"ALTER TABLE tournaments ADD COLUMN {column} TEXT NOT NULL DEFAULT ''"
                )
        if "status" not in tournament_columns:
            db.execute(
                "ALTER TABLE tournaments ADD COLUMN status TEXT NOT NULL DEFAULT 'published'"
            )
        payment_columns = {
            row[1] for row in db.execute("PRAGMA table_info(organizer_payments)").fetchall()
        }
        if "tournament_id" not in payment_columns:
            db.execute(
                "ALTER TABLE organizer_payments ADD COLUMN tournament_id "
                "INTEGER REFERENCES tournaments(id) ON DELETE CASCADE"
            )
        db.execute(
            "CREATE INDEX IF NOT EXISTS organizer_payments_tournament "
            "ON organizer_payments(tournament_id, id)"
        )
        if db.execute("SELECT COUNT(*) FROM admins").fetchone()[0] == 0:
            admin_email = app.config["OLAMENT_ADMIN_EMAIL"].strip().lower()
            admin_password = app.config["OLAMENT_ADMIN_PASSWORD"]
            admin_name = app.config["OLAMENT_ADMIN_NAME"].strip() or "OlaMent Admin"
            db.execute(
                "INSERT INTO admins (display_name, email, password_hash) VALUES (?, ?, ?)",
                (admin_name, admin_email, generate_password_hash(admin_password)),
            )
        db.commit()
        db.close()

    initialize_database()

    @app.before_request
    def load_user():
        admin_id = session.get("admin_id")
        if admin_id:
            row = get_db().execute(
                "SELECT id, display_name, email FROM admins WHERE id = ?",
                (admin_id,),
            ).fetchone()
            g.user = dict(row) if row else None
            if row:
                g.user["role"] = "admin"
                g.user["handle"] = ""
                g.user["region"] = ""
                g.user["organization"] = "OlaMent"
            else:
                session.clear()
            return
        user_id = session.get("user_id")
        if user_id:
            row = get_db().execute(
                "SELECT id, display_name, email, role, handle, region, organization "
                "FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            g.user = dict(row) if row else None
            if row is None:
                session.clear()
        else:
            g.user = None

    def user_payload(user):
        if not user:
            return None
        return {key: user[key] for key in (
            "id", "display_name", "email", "role", "handle", "region", "organization"
        )}

    def require_role(role):
        def decorate(view):
            @wraps(view)
            def wrapped(*args, **kwargs):
                if not g.user:
                    return jsonify(error="Sign in to continue."), 401
                if g.user["role"] != role:
                    return jsonify(error=f"A {role} account is required."), 403
                return view(*args, **kwargs)
            return wrapped
        return decorate

    def tournament_payload(row):
        item = dict(row)
        item["spots_left"] = max(0, item["capacity"] - item["active_players"])
        item["organizer"] = item.pop("organizer_name")
        return item

    def parse_tournament_data(data):
        fields = {
            "title": str(data.get("title", "")).strip(),
            "game": str(data.get("game", "")).strip(),
            "platform": str(data.get("platform", "")).strip(),
            "play_mode": str(data.get("play_mode", "")).strip(),
            "location": str(data.get("location", "")).strip(),
            "starts_at": str(data.get("starts_at", "")).strip(),
            "skill_level": str(data.get("skill_level", "Open")),
            "description": str(data.get("description", "")).strip(),
            "entry_fee": str(data.get("entry_fee", "")).strip(),
            "payment_url": str(data.get("payment_url", "")).strip(),
            "payment_instructions": str(data.get("payment_instructions", "")).strip(),
            "stream_url": str(data.get("stream_url", "")).strip(),
        }
        if any(not fields[key] for key in ("title", "game", "platform", "play_mode", "starts_at")):
            raise ValueError("Fill in the title, game, platform, format, and start time.")
        if fields["play_mode"] not in ("Online", "In person"):
            raise ValueError("Choose an available tournament format.")
        if len(fields["entry_fee"]) > 60 or len(fields["payment_url"]) > 500:
            raise ValueError("The entry fee or payment link is too long.")
        if len(fields["stream_url"]) > 500:
            raise ValueError("The livestream link must be 500 characters or fewer.")
        if len(fields["payment_instructions"]) > 1000:
            raise ValueError("Payment instructions must be 1000 characters or fewer.")
        if fields["payment_url"]:
            try:
                payment_url = urlsplit(fields["payment_url"])
            except ValueError:
                raise ValueError("Enter a valid http, https, or UPI payment link.") from None
            scheme = payment_url.scheme.lower()
            is_web_link = scheme in ("http", "https") and bool(payment_url.netloc)
            upi_parameters = dict(parse_qsl(payment_url.query, keep_blank_values=True))
            is_upi_link = (
                scheme == "upi"
                and payment_url.netloc.lower() == "pay"
                and bool(upi_parameters.get("pa"))
            )
            if not (is_web_link or is_upi_link):
                raise ValueError("Enter a valid http, https, or UPI payment link.")
        if fields["stream_url"]:
            try:
                stream_url = urlsplit(fields["stream_url"])
            except ValueError:
                raise ValueError("Enter a valid http or https livestream link.") from None
            if stream_url.scheme.lower() not in ("http", "https") or not stream_url.netloc:
                raise ValueError("Enter a valid http or https livestream link.")
        if fields["entry_fee"] and not (
            fields["payment_url"] or fields["payment_instructions"]
        ):
            raise ValueError("Add a payment link or instructions when charging an entry fee.")
        try:
            capacity = int(data.get("capacity", 16))
            datetime.fromisoformat(fields["starts_at"])
        except (TypeError, ValueError):
            raise ValueError("Enter a valid start time and player limit.") from None
        if not 2 <= capacity <= 256:
            raise ValueError("Player limit must be between 2 and 256.")
        return fields, capacity

    def parse_message(data):
        body = str(data.get("body", "")).strip()
        if not body:
            raise ValueError("Enter a message.")
        if len(body) > 1000:
            raise ValueError("Messages must be 1000 characters or fewer.")
        return body

    def parse_tournament_payment(data):
        reference = str(data.get("transaction_reference", "")).strip()
        proof_url = str(data.get("proof_url", "")).strip()
        if not reference or len(reference) > 120:
            raise ValueError("Enter a transaction reference up to 120 characters.")
        if len(proof_url) > 500:
            raise ValueError("The payment proof link must be 500 characters or fewer.")
        if proof_url:
            try:
                parsed_url = urlsplit(proof_url)
            except ValueError:
                raise ValueError("Proof link must be a valid http or https URL.") from None
            if parsed_url.scheme.lower() not in ("http", "https") or not parsed_url.netloc:
                raise ValueError("Proof link must be a valid http or https URL.")
        return reference, proof_url

    def tournament_chat_access_error(tournament_id, organizer_post_only=False):
        if not g.user:
            return jsonify(error="Sign in to access tournament chat."), 401
        db = get_db()
        tournament = db.execute(
            "SELECT organizer_id, status FROM tournaments WHERE id = ?", (tournament_id,)
        ).fetchone()
        if not tournament or tournament["status"] != "published":
            return jsonify(error="Tournament not found."), 404
        if g.user["role"] == "organizer" and tournament["organizer_id"] == g.user["id"]:
            return None
        registration = db.execute(
            "SELECT id FROM registrations WHERE tournament_id = ? AND player_id = ? AND status = 'accepted'",
            (tournament_id, g.user["id"]),
        ).fetchone()
        if registration:
            if organizer_post_only:
                return jsonify(error="Only the tournament organizer can post in this chat."), 403
            return None
        return jsonify(error="Tournament chat is available to the organizer and accepted players."), 403

    def direct_conversation_messages(conversation_id):
        rows = get_db().execute(
            """SELECT m.id, m.body, m.created_at, u.display_name, u.role
               FROM direct_messages m JOIN users u ON u.id = m.sender_id
               WHERE m.conversation_id = ? ORDER BY m.id DESC LIMIT 100""",
            (conversation_id,),
        ).fetchall()
        return [dict(row) for row in reversed(rows)]

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/api/me")
    def current_user():
        return jsonify(user=user_payload(g.user))

    @app.get("/api/tournament-payment-info")
    @require_role("organizer")
    def tournament_payment_options():
        return jsonify(payment=tournament_payment_info())

    @app.post("/api/auth/register")
    def register():
        data = request.get_json(silent=True) or {}
        display_name = str(data.get("display_name", "")).strip()
        email = str(data.get("email", "")).strip().lower()
        password = str(data.get("password", ""))
        role = str(data.get("role", "player"))
        if not display_name or len(display_name) > 80:
            return jsonify(error="Enter a name up to 80 characters."), 400
        if "@" not in email or len(email) > 254:
            return jsonify(error="Enter a valid email address."), 400
        if len(password) < 8:
            return jsonify(error="Use a password with at least 8 characters."), 400
        if role not in ("player", "organizer"):
            return jsonify(error="Choose player or organizer."), 400
        db = get_db()
        try:
            cursor = db.execute(
                "INSERT INTO users (display_name, email, password_hash, role, handle, region, organization) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    display_name, email, generate_password_hash(password), role,
                    str(data.get("handle", "")).strip()[:40],
                    str(data.get("region", "")).strip()[:80],
                    str(data.get("organization", "")).strip()[:100],
                ),
            )
            db.commit()
        except sqlite3.IntegrityError:
            return jsonify(error="An account with that email already exists."), 409
        session.clear()
        session["user_id"] = cursor.lastrowid
        user = db.execute(
            "SELECT id, display_name, email, role, handle, region, organization FROM users WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
        g.user = dict(user)
        return jsonify(user=user_payload(g.user)), 201

    @app.post("/api/auth/login")
    def login():
        data = request.get_json(silent=True) or {}
        admin = get_db().execute(
            "SELECT * FROM admins WHERE email = ?", (str(data.get("email", "")).strip().lower(),)
        ).fetchone()
        if admin and check_password_hash(admin["password_hash"], str(data.get("password", ""))):
            session.clear()
            session["admin_id"] = admin["id"]
            g.user = {
                "id": admin["id"],
                "display_name": admin["display_name"],
                "email": admin["email"],
                "role": "admin",
                "handle": "",
                "region": "",
                "organization": "OlaMent",
            }
            return jsonify(user=user_payload(g.user))
        user = get_db().execute(
            "SELECT * FROM users WHERE email = ?", (str(data.get("email", "")).strip().lower(),)
        ).fetchone()
        if not user or not check_password_hash(user["password_hash"], str(data.get("password", ""))):
            return jsonify(error="Email or password is incorrect."), 401
        session.clear()
        session["user_id"] = user["id"]
        g.user = dict(user)
        return jsonify(user=user_payload(g.user))

    @app.post("/api/auth/logout")
    def logout():
        session.clear()
        g.user = None
        return jsonify(ok=True)

    @app.get("/api/tournaments")
    def list_tournaments():
        query = """
            SELECT t.*, u.display_name AS organizer_name,
                (SELECT COUNT(*) FROM registrations r
                 WHERE r.tournament_id = t.id AND r.status IN ('pending', 'accepted')) AS active_players
            FROM tournaments t JOIN users u ON u.id = t.organizer_id
            WHERE t.status = 'published' AND t.starts_at >= ?
        """
        params = [datetime.now().isoformat(timespec="minutes")]
        search = request.args.get("q", "").strip()
        game = request.args.get("game", "").strip()
        play_mode = request.args.get("mode", "").strip()
        if search:
            query += " AND (t.title LIKE ? OR t.game LIKE ? OR t.location LIKE ? OR u.display_name LIKE ?)"
            params.extend([f"%{search}%"] * 4)
        if game:
            query += " AND t.game = ?"
            params.append(game)
        if play_mode in ("Online", "In person"):
            query += " AND t.play_mode = ?"
            params.append(play_mode)
        query += " ORDER BY t.starts_at ASC LIMIT 100"
        rows = get_db().execute(query, params).fetchall()
        return jsonify(tournaments=[tournament_payload(row) for row in rows])

    @app.get("/api/organizers")
    def list_organizers():
        rows = get_db().execute(
            """SELECT u.id, u.display_name, u.organization, COUNT(t.id) AS tournament_count
               FROM users u LEFT JOIN tournaments t ON t.organizer_id = u.id
                   AND t.status = 'published'
               WHERE u.role = 'organizer'
               GROUP BY u.id ORDER BY u.display_name COLLATE NOCASE"""
        ).fetchall()
        return jsonify(organizers=[dict(row) for row in rows])

    @app.get("/api/organizers/<int:organizer_id>")
    def organizer_profile(organizer_id):
        db = get_db()
        organizer = db.execute(
            "SELECT id, display_name, organization FROM users WHERE id = ? AND role = 'organizer'",
            (organizer_id,),
        ).fetchone()
        if not organizer:
            return jsonify(error="Organizer not found."), 404
        now = datetime.now().isoformat(timespec="minutes")
        tournaments = db.execute(
            """SELECT id, title, game, platform, play_mode, location, starts_at,
                      capacity, skill_level, description, entry_fee, payment_url,
                      payment_instructions, stream_url
               FROM tournaments WHERE organizer_id = ?
               AND status = 'published'
               ORDER BY CASE WHEN starts_at >= ? THEN 0 ELSE 1 END,
                        CASE WHEN starts_at >= ? THEN starts_at END ASC,
                        starts_at DESC""",
            (organizer_id, now, now),
        ).fetchall()
        return jsonify(organizer=dict(organizer), tournaments=[dict(row) for row in tournaments])

    @app.post("/api/tournaments")
    @require_role("organizer")
    def create_tournament():
        data = request.get_json(silent=True) or {}
        try:
            fields, capacity = parse_tournament_data(data)
            reference, proof_url = parse_tournament_payment(data)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        payment = tournament_payment_info()
        db = get_db()
        db.execute("BEGIN IMMEDIATE")
        cursor = db.execute(
            "INSERT INTO tournaments (organizer_id, title, game, platform, play_mode, location, starts_at, capacity, skill_level, description, entry_fee, payment_url, payment_instructions, stream_url, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_payment')",
            (g.user["id"], fields["title"][:100], fields["game"][:60], fields["platform"][:60],
             fields["play_mode"], fields["location"][:120], fields["starts_at"], capacity,
             fields["skill_level"][:40], fields["description"][:1200], fields["entry_fee"],
             fields["payment_url"], fields["payment_instructions"], fields["stream_url"]),
        )
        tournament_id = cursor.lastrowid
        db.execute(
            """INSERT INTO organizer_payments
               (organizer_id, tournament_id, amount, currency, method,
                transaction_reference, proof_url, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (g.user["id"], tournament_id, payment["amount"], payment["currency"],
             payment["method"], reference, proof_url, "Tournament listing fee"),
        )
        db.commit()
        return jsonify(id=tournament_id, status="pending_payment"), 201

    @app.patch("/api/tournaments/<int:tournament_id>")
    def update_tournament(tournament_id):
        if not g.user or g.user["role"] not in ("organizer", "admin"):
            return jsonify(error="Organizer or admin access is required."), 403
        try:
            fields, capacity = parse_tournament_data(request.get_json(silent=True) or {})
        except ValueError as error:
            return jsonify(error=str(error)), 400
        db = get_db()
        db.execute("BEGIN IMMEDIATE")
        tournament = db.execute(
            "SELECT organizer_id, starts_at FROM tournaments WHERE id = ?", (tournament_id,)
        ).fetchone()
        if not tournament or (g.user["role"] == "organizer" and tournament["organizer_id"] != g.user["id"]):
            db.rollback()
            return jsonify(error="Tournament not found."), 404
        if tournament["starts_at"] < datetime.now().isoformat(timespec="minutes"):
            db.rollback()
            return jsonify(error="Only upcoming tournaments can be edited."), 400
        if fields["starts_at"] < datetime.now().isoformat(timespec="minutes"):
            db.rollback()
            return jsonify(error="The tournament start time must be in the future."), 400
        parameters = (
            fields["title"][:100], fields["game"][:60], fields["platform"][:60],
            fields["play_mode"], fields["location"][:120], fields["starts_at"], capacity,
            fields["skill_level"][:40], fields["description"][:1200], fields["entry_fee"],
            fields["payment_url"], fields["payment_instructions"], fields["stream_url"],
        )
        if g.user["role"] == "admin":
            db.execute(
                "UPDATE tournaments SET title = ?, game = ?, platform = ?, play_mode = ?, location = ?, "
                "starts_at = ?, capacity = ?, skill_level = ?, description = ?, entry_fee = ?, "
                "payment_url = ?, payment_instructions = ?, stream_url = ? WHERE id = ?",
                parameters + (tournament_id,),
            )
        else:
            db.execute(
                "UPDATE tournaments SET title = ?, game = ?, platform = ?, play_mode = ?, location = ?, "
                "starts_at = ?, capacity = ?, skill_level = ?, description = ?, entry_fee = ?, "
                "payment_url = ?, payment_instructions = ?, stream_url = ? "
                "WHERE id = ? AND organizer_id = ?",
                parameters + (tournament_id, g.user["id"]),
            )
        db.commit()
        return jsonify(ok=True)

    @app.get("/api/tournaments/<int:tournament_id>")
    def tournament_detail(tournament_id):
        db = get_db()
        row = db.execute(
            """SELECT t.*, u.display_name AS organizer_name,
               (SELECT COUNT(*) FROM registrations r WHERE r.tournament_id = t.id
                AND r.status IN ('pending', 'accepted')) AS active_players
               FROM tournaments t JOIN users u ON u.id = t.organizer_id WHERE t.id = ?""",
            (tournament_id,),
        ).fetchone()
        if not row or (
            row["status"] != "published"
            and not (
                g.user and (
                    g.user["role"] == "admin"
                    or (g.user["role"] == "organizer" and row["organizer_id"] == g.user["id"])
                )
            )
        ):
            return jsonify(error="Tournament not found."), 404
        item = tournament_payload(row)
        item["my_registration"] = None
        item["can_chat"] = bool(
            g.user and g.user["role"] == "organizer" and row["organizer_id"] == g.user["id"]
        )
        item["can_message_organizer"] = False
        if g.user and g.user["role"] == "player":
            registration = db.execute(
                "SELECT id, status FROM registrations WHERE tournament_id = ? AND player_id = ?",
                (tournament_id, g.user["id"]),
            ).fetchone()
            item["my_registration"] = dict(registration) if registration else None
            item["can_chat"] = bool(registration and registration["status"] == "accepted")
            item["can_message_organizer"] = bool(
                registration and registration["status"] in ("pending", "accepted")
            )
        return jsonify(tournament=item)

    @app.post("/api/tournaments/<int:tournament_id>/join")
    @require_role("player")
    def join_tournament(tournament_id):
        db = get_db()
        db.execute("BEGIN IMMEDIATE")
        tournament = db.execute(
            "SELECT id, capacity, starts_at, status FROM tournaments WHERE id = ?", (tournament_id,)
        ).fetchone()
        if not tournament or tournament["status"] != "published":
            db.rollback()
            return jsonify(error="Tournament not found."), 404
        if tournament["starts_at"] < datetime.now().isoformat(timespec="minutes"):
            db.rollback()
            return jsonify(error="Registration is closed for this tournament."), 400
        active = db.execute(
            "SELECT COUNT(*) FROM registrations WHERE tournament_id = ? AND status IN ('pending', 'accepted')",
            (tournament_id,),
        ).fetchone()[0]
        existing = db.execute(
            "SELECT id, status FROM registrations WHERE tournament_id = ? AND player_id = ?",
            (tournament_id, g.user["id"]),
        ).fetchone()
        if existing and existing["status"] in ("pending", "accepted"):
            db.rollback()
            return jsonify(error="You already have an active request."), 409
        if active >= tournament["capacity"]:
            db.rollback()
            return jsonify(error="This tournament is full."), 409
        note = str((request.get_json(silent=True) or {}).get("note", "")).strip()[:500]
        if existing:
            db.execute(
                "UPDATE registrations SET status = 'pending', note = ?, created_at = CURRENT_TIMESTAMP WHERE id = ?",
                (note, existing["id"]),
            )
        else:
            db.execute(
                "INSERT INTO registrations (tournament_id, player_id, note) VALUES (?, ?, ?)",
                (tournament_id, g.user["id"], note),
            )
        db.commit()
        return jsonify(ok=True), 201

    @app.get("/api/chat/global")
    def global_chat_messages():
        rows = get_db().execute(
            """SELECT m.id, m.body, m.created_at, u.display_name, u.role,
                      CASE WHEN m.sender_id = ? THEN 1 ELSE 0 END AS is_mine
               FROM messages m JOIN users u ON u.id = m.sender_id
               WHERE m.kind = 'global' ORDER BY m.id DESC LIMIT 100""",
            (g.user["id"] if g.user else -1,),
        ).fetchall()
        return jsonify(messages=[dict(row) for row in reversed(rows)])

    @app.post("/api/chat/global")
    def post_global_chat_message():
        if not g.user:
            return jsonify(error="Sign in to post in global chat."), 401
        try:
            body = parse_message(request.get_json(silent=True) or {})
        except ValueError as error:
            return jsonify(error=str(error)), 400
        db = get_db()
        db.execute(
            "INSERT INTO messages (sender_id, kind, body) VALUES (?, 'global', ?)",
            (g.user["id"], body),
        )
        db.commit()
        return jsonify(ok=True), 201

    @app.patch("/api/chat/global/<int:message_id>")
    def edit_global_chat_message(message_id):
        if not g.user:
            return jsonify(error="Sign in to edit your messages."), 401
        try:
            body = parse_message(request.get_json(silent=True) or {})
        except ValueError as error:
            return jsonify(error=str(error)), 400
        db = get_db()
        cursor = db.execute(
            "UPDATE messages SET body = ? WHERE id = ? AND sender_id = ? AND kind = 'global'",
            (body, message_id, g.user["id"]),
        )
        if cursor.rowcount == 0:
            return jsonify(error="Community message not found."), 404
        db.commit()
        return jsonify(ok=True)

    @app.delete("/api/chat/global/<int:message_id>")
    def delete_global_chat_message(message_id):
        if not g.user:
            return jsonify(error="Sign in to delete your messages."), 401
        db = get_db()
        cursor = db.execute(
            "DELETE FROM messages WHERE id = ? AND sender_id = ? AND kind = 'global'",
            (message_id, g.user["id"]),
        )
        if cursor.rowcount == 0:
            return jsonify(error="Community message not found."), 404
        db.commit()
        return jsonify(ok=True)

    @app.get("/api/tournaments/<int:tournament_id>/chat")
    def tournament_chat_messages(tournament_id):
        error = tournament_chat_access_error(tournament_id)
        if error:
            return error
        rows = get_db().execute(
            """SELECT m.id, m.body, m.created_at, u.display_name, u.role
               FROM messages m JOIN users u ON u.id = m.sender_id
               WHERE m.kind = 'tournament' AND m.tournament_id = ?
               ORDER BY m.id DESC LIMIT 100""",
            (tournament_id,),
        ).fetchall()
        return jsonify(messages=[dict(row) for row in reversed(rows)])

    @app.post("/api/tournaments/<int:tournament_id>/chat")
    def post_tournament_chat_message(tournament_id):
        error = tournament_chat_access_error(tournament_id, organizer_post_only=True)
        if error:
            return error
        try:
            body = parse_message(request.get_json(silent=True) or {})
        except ValueError as error:
            return jsonify(error=str(error)), 400
        db = get_db()
        db.execute(
            "INSERT INTO messages (tournament_id, sender_id, kind, body) VALUES (?, ?, 'tournament', ?)",
            (tournament_id, g.user["id"], body),
        )
        db.commit()
        return jsonify(ok=True), 201

    @app.post("/api/tournaments/<int:tournament_id>/announcements")
    @require_role("organizer")
    def post_tournament_announcement(tournament_id):
        try:
            body = parse_message(request.get_json(silent=True) or {})
        except ValueError as error:
            return jsonify(error=str(error)), 400
        db = get_db()
        tournament = db.execute(
            "SELECT organizer_id, status FROM tournaments WHERE id = ?", (tournament_id,)
        ).fetchone()
        if (
            not tournament
            or tournament["organizer_id"] != g.user["id"]
            or tournament["status"] != "published"
        ):
            return jsonify(error="Tournament not found."), 404
        active_players = db.execute(
            "SELECT COUNT(*) FROM registrations WHERE tournament_id = ? AND status IN ('pending', 'accepted')",
            (tournament_id,),
        ).fetchone()[0]
        if not active_players:
            return jsonify(error="There are no active player registrations to notify."), 409
        db.execute(
            "INSERT INTO messages (tournament_id, sender_id, kind, body) VALUES (?, ?, 'announcement', ?)",
            (tournament_id, g.user["id"], body),
        )
        db.commit()
        return jsonify(ok=True), 201

    @app.get("/api/dashboard")
    def dashboard():
        if not g.user:
            return jsonify(error="Sign in to view your dashboard."), 401
        db = get_db()
        if g.user["role"] == "admin":
            users = [dict(row) for row in db.execute(
                """SELECT u.id, u.display_name, u.email, u.role, u.handle, u.region,
                          u.organization, u.created_at,
                          (SELECT COUNT(*) FROM tournaments t WHERE t.organizer_id = u.id) AS tournament_count
                   FROM users u ORDER BY u.created_at DESC"""
            ).fetchall()]
            tournaments = [dict(row) for row in db.execute(
                """SELECT t.*, u.display_name AS organizer_name,
                          (SELECT p.status FROM organizer_payments p
                           WHERE p.tournament_id = t.id ORDER BY p.id DESC LIMIT 1) AS payment_status
                   FROM tournaments t JOIN users u ON u.id = t.organizer_id
                   ORDER BY t.starts_at DESC"""
            ).fetchall()]
            payments = [dict(row) for row in db.execute(
                """SELECT p.*, u.display_name AS organizer_name, u.email AS organizer_email,
                          t.title AS tournament_title
                   FROM organizer_payments p JOIN users u ON u.id = p.organizer_id
                   LEFT JOIN tournaments t ON t.id = p.tournament_id
                   ORDER BY p.created_at DESC"""
            ).fetchall()]
            stats = {
                "users": len(users),
                "organizers": sum(1 for user in users if user["role"] == "organizer"),
                "players": sum(1 for user in users if user["role"] == "player"),
                "tournaments": sum(1 for tournament in tournaments if tournament["status"] == "published"),
                "pending_payments": sum(1 for payment in payments if payment["status"] == "pending"),
            }
            return jsonify(role="admin", users=users, tournaments=tournaments, payments=payments, stats=stats)
        if g.user["role"] == "organizer":
            tournaments = db.execute(
                """SELECT t.*,
                   (SELECT p.status FROM organizer_payments p
                    WHERE p.tournament_id = t.id ORDER BY p.id DESC LIMIT 1) AS payment_status,
                   (SELECT COUNT(*) FROM registrations r WHERE r.tournament_id = t.id
                    AND r.status IN ('pending', 'accepted')) AS active_players
                   FROM tournaments t WHERE t.organizer_id = ? ORDER BY t.starts_at""",
                (g.user["id"],),
            ).fetchall()
            result = []
            for tournament in tournaments:
                item = dict(tournament)
                item["registrations"] = [dict(row) for row in db.execute(
                    """SELECT r.id, r.status, r.note, r.created_at,
                       u.display_name, u.handle, u.region
                       FROM registrations r JOIN users u ON u.id = r.player_id
                       WHERE r.tournament_id = ? ORDER BY r.created_at DESC""",
                    (tournament["id"],),
                ).fetchall()]
                item["conversations"] = [dict(row) for row in db.execute(
                    """SELECT c.id, c.player_id, u.display_name,
                       (SELECT m.body FROM direct_messages m
                        WHERE m.conversation_id = c.id ORDER BY m.id DESC LIMIT 1) AS last_message,
                       (SELECT m.created_at FROM direct_messages m
                        WHERE m.conversation_id = c.id ORDER BY m.id DESC LIMIT 1) AS updated_at
                       FROM organizer_conversations c
                       JOIN registrations r ON r.tournament_id = c.tournament_id
                           AND r.player_id = c.player_id
                       JOIN users u ON u.id = c.player_id
                       WHERE c.tournament_id = ? AND r.status IN ('pending', 'accepted')
                       ORDER BY c.id DESC""",
                    (tournament["id"],),
                ).fetchall()]
                item["spots_left"] = max(0, item["capacity"] - item["active_players"])
                result.append(item)
            payments = [dict(row) for row in db.execute(
                "SELECT * FROM organizer_payments WHERE organizer_id = ? ORDER BY created_at DESC",
                (g.user["id"],),
            ).fetchall()]
            return jsonify(
                role="organizer", tournaments=result, payments=payments,
                payment_info=tournament_payment_info(),
            )
        registrations = db.execute(
            """SELECT r.id AS registration_id, r.status, r.note, t.*,
               u.display_name AS organizer_name
               FROM registrations r JOIN tournaments t ON t.id = r.tournament_id
               JOIN users u ON u.id = t.organizer_id
               WHERE r.player_id = ? ORDER BY t.starts_at""",
            (g.user["id"],),
        ).fetchall()
        result = []
        for registration in registrations:
            item = dict(registration)
            item["announcements"] = []
            if item["status"] in ("pending", "accepted"):
                announcements = db.execute(
                    """SELECT m.id, m.body, m.created_at, u.display_name
                       FROM messages m JOIN users u ON u.id = m.sender_id
                       WHERE m.tournament_id = ? AND m.kind = 'announcement'
                       AND m.created_at >= ?
                       ORDER BY m.id DESC LIMIT 20""",
                    (item["id"], item["created_at"]),
                ).fetchall()
                item["announcements"] = [dict(row) for row in reversed(announcements)]
            result.append(item)
        return jsonify(role="player", registrations=result)

    @app.get("/api/tournaments/<int:tournament_id>/organizer-conversation")
    @require_role("player")
    def player_organizer_conversation(tournament_id):
        db = get_db()
        tournament = db.execute(
            """SELECT t.id, t.title, u.display_name AS organizer_name
               FROM tournaments t JOIN users u ON u.id = t.organizer_id
               WHERE t.id = ? AND t.status = 'published'""",
            (tournament_id,),
        ).fetchone()
        if not tournament:
            return jsonify(error="Tournament not found."), 404
        registration = db.execute(
            "SELECT status FROM registrations WHERE tournament_id = ? AND player_id = ?",
            (tournament_id, g.user["id"]),
        ).fetchone()
        if not registration or registration["status"] not in ("pending", "accepted"):
            return jsonify(error="Request a spot before messaging this organizer."), 403
        conversation = db.execute(
            "SELECT id FROM organizer_conversations WHERE tournament_id = ? AND player_id = ?",
            (tournament_id, g.user["id"]),
        ).fetchone()
        return jsonify(
            conversation_id=conversation["id"] if conversation else None,
            tournament_title=tournament["title"],
            other_name=tournament["organizer_name"],
            messages=direct_conversation_messages(conversation["id"]) if conversation else [],
        )

    @app.post("/api/tournaments/<int:tournament_id>/organizer-conversation")
    @require_role("player")
    def send_organizer_conversation_message(tournament_id):
        try:
            body = parse_message(request.get_json(silent=True) or {})
        except ValueError as error:
            return jsonify(error=str(error)), 400
        db = get_db()
        db.execute("BEGIN IMMEDIATE")
        tournament = db.execute(
            "SELECT id FROM tournaments WHERE id = ? AND status = 'published'",
            (tournament_id,),
        ).fetchone()
        if not tournament:
            db.rollback()
            return jsonify(error="Tournament not found."), 404
        registration = db.execute(
            "SELECT status FROM registrations WHERE tournament_id = ? AND player_id = ?",
            (tournament_id, g.user["id"]),
        ).fetchone()
        if not registration or registration["status"] not in ("pending", "accepted"):
            db.rollback()
            return jsonify(error="Request a spot before messaging this organizer."), 403
        db.execute(
            "INSERT OR IGNORE INTO organizer_conversations (tournament_id, player_id) VALUES (?, ?)",
            (tournament_id, g.user["id"]),
        )
        conversation_id = db.execute(
            "SELECT id FROM organizer_conversations WHERE tournament_id = ? AND player_id = ?",
            (tournament_id, g.user["id"]),
        ).fetchone()["id"]
        db.execute(
            "INSERT INTO direct_messages (conversation_id, sender_id, body) VALUES (?, ?, ?)",
            (conversation_id, g.user["id"], body),
        )
        db.commit()
        return jsonify(ok=True, conversation_id=conversation_id), 201

    @app.get("/api/organizer/conversations/<int:conversation_id>")
    @require_role("organizer")
    def organizer_conversation(conversation_id):
        conversation = get_db().execute(
            """SELECT c.id, t.title AS tournament_title, u.display_name AS other_name
               FROM organizer_conversations c
               JOIN tournaments t ON t.id = c.tournament_id
               JOIN users u ON u.id = c.player_id
               JOIN registrations r ON r.tournament_id = c.tournament_id
                   AND r.player_id = c.player_id
               WHERE c.id = ? AND t.organizer_id = ?
               AND r.status IN ('pending', 'accepted')""",
            (conversation_id, g.user["id"]),
        ).fetchone()
        if not conversation:
            return jsonify(error="Conversation not found."), 404
        return jsonify(
            conversation_id=conversation["id"],
            tournament_title=conversation["tournament_title"],
            other_name=conversation["other_name"],
            messages=direct_conversation_messages(conversation["id"]),
        )

    @app.post("/api/organizer/conversations/<int:conversation_id>/messages")
    @require_role("organizer")
    def send_organizer_conversation_reply(conversation_id):
        try:
            body = parse_message(request.get_json(silent=True) or {})
        except ValueError as error:
            return jsonify(error=str(error)), 400
        db = get_db()
        db.execute("BEGIN IMMEDIATE")
        conversation = db.execute(
            """SELECT c.id
               FROM organizer_conversations c
               JOIN tournaments t ON t.id = c.tournament_id
               JOIN registrations r ON r.tournament_id = c.tournament_id
                   AND r.player_id = c.player_id
               WHERE c.id = ? AND t.organizer_id = ?
               AND r.status IN ('pending', 'accepted')""",
            (conversation_id, g.user["id"]),
        ).fetchone()
        if not conversation:
            db.rollback()
            return jsonify(error="Conversation not found."), 404
        db.execute(
            "INSERT INTO direct_messages (conversation_id, sender_id, body) VALUES (?, ?, ?)",
            (conversation_id, g.user["id"], body),
        )
        db.commit()
        return jsonify(ok=True)

    @app.get("/api/registrations/<int:registration_id>/player")
    @require_role("organizer")
    def registration_player_info(registration_id):
        player = get_db().execute(
            """SELECT u.display_name, u.email, u.handle, u.region, u.organization
               FROM registrations r
               JOIN tournaments t ON t.id = r.tournament_id
               JOIN users u ON u.id = r.player_id
               WHERE r.id = ? AND t.organizer_id = ?""",
            (registration_id, g.user["id"]),
        ).fetchone()
        if not player:
            return jsonify(error="Player registration not found."), 404
        return jsonify(player=dict(player))

    @app.patch("/api/registrations/<int:registration_id>")
    @require_role("organizer")
    def update_registration(registration_id):
        status = str((request.get_json(silent=True) or {}).get("status", ""))
        if status not in ("accepted", "rejected"):
            return jsonify(error="Choose accept or decline."), 400
        db = get_db()
        db.execute("BEGIN IMMEDIATE")
        registration = db.execute(
            """SELECT r.id, r.tournament_id, r.status, t.capacity, t.organizer_id
               FROM registrations r JOIN tournaments t ON t.id = r.tournament_id WHERE r.id = ?""",
            (registration_id,),
        ).fetchone()
        if not registration or registration["organizer_id"] != g.user["id"]:
            db.rollback()
            return jsonify(error="Request not found."), 404
        if status == "accepted" and registration["status"] != "accepted":
            active = db.execute(
                "SELECT COUNT(*) FROM registrations WHERE tournament_id = ? AND status IN ('pending', 'accepted')",
                (registration["tournament_id"],),
            ).fetchone()[0]
            is_already_active = registration["status"] == "pending"
            if not is_already_active and active >= registration["capacity"]:
                db.rollback()
                return jsonify(error="The tournament has reached its player limit."), 409
        db.execute("UPDATE registrations SET status = ? WHERE id = ?", (status, registration_id))
        db.commit()
        return jsonify(ok=True)

    @app.post("/api/registrations/<int:registration_id>/withdraw")
    @require_role("player")
    def withdraw_registration(registration_id):
        db = get_db()
        result = db.execute(
            "UPDATE registrations SET status = 'withdrawn' WHERE id = ? AND player_id = ? "
            "AND status IN ('pending', 'accepted')",
            (registration_id, g.user["id"]),
        )
        if result.rowcount == 0:
            return jsonify(error="Active registration not found."), 404
        db.commit()
        return jsonify(ok=True)

    @app.post("/api/organizer/payments")
    @require_role("organizer")
    def submit_organizer_payment():
        data = request.get_json(silent=True) or {}
        amount = str(data.get("amount", "")).strip()
        currency = str(data.get("currency", "INR")).strip().upper()[:10] or "INR"
        method = str(data.get("method", "")).strip()
        reference = str(data.get("transaction_reference", "")).strip()[:120]
        proof_url = str(data.get("proof_url", "")).strip()[:500]
        notes = str(data.get("notes", "")).strip()[:1000]
        if not amount or not method:
            return jsonify(error="Enter the payment amount and method."), 400
        try:
            amount_value = float(amount)
        except (TypeError, ValueError):
            return jsonify(error="Enter a valid payment amount."), 400
        if amount_value <= 0:
            return jsonify(error="Payment amount must be greater than zero."), 400
        if proof_url:
            parsed = urlsplit(proof_url)
            if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
                return jsonify(error="Proof link must be a valid http or https URL."), 400
        db = get_db()
        cursor = db.execute(
            """INSERT INTO organizer_payments
               (organizer_id, amount, currency, method, transaction_reference, proof_url, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (g.user["id"], f"{amount_value:.2f}", currency, method[:60],
             reference, proof_url, notes),
        )
        db.commit()
        return jsonify(id=cursor.lastrowid), 201

    @app.post("/api/organizer/tournaments/<int:tournament_id>/payment")
    @require_role("organizer")
    def resubmit_tournament_payment(tournament_id):
        data = request.get_json(silent=True) or {}
        try:
            reference, proof_url = parse_tournament_payment(data)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        payment = tournament_payment_info()
        db = get_db()
        db.execute("BEGIN IMMEDIATE")
        tournament = db.execute(
            """SELECT status FROM tournaments
               WHERE id = ? AND organizer_id = ?""",
            (tournament_id, g.user["id"]),
        ).fetchone()
        if not tournament or tournament["status"] != "pending_payment":
            db.rollback()
            return jsonify(error="Tournament payment cannot be resubmitted."), 404
        last_payment = db.execute(
            """SELECT status FROM organizer_payments
               WHERE tournament_id = ? ORDER BY id DESC LIMIT 1""",
            (tournament_id,),
        ).fetchone()
        if not last_payment or last_payment["status"] != "rejected":
            db.rollback()
            return jsonify(error="Only a rejected tournament payment can be resubmitted."), 409
        cursor = db.execute(
            """INSERT INTO organizer_payments
               (organizer_id, tournament_id, amount, currency, method,
                transaction_reference, proof_url, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (g.user["id"], tournament_id, payment["amount"], payment["currency"],
             payment["method"], reference, proof_url, "Tournament listing fee"),
        )
        db.commit()
        return jsonify(id=cursor.lastrowid, status="pending"), 201

    @app.get("/api/admin")
    @require_role("admin")
    def admin_data():
        db = get_db()
        users = [dict(row) for row in db.execute(
            """SELECT u.id, u.display_name, u.email, u.role, u.handle, u.region,
                      u.organization, u.created_at,
                      (SELECT COUNT(*) FROM tournaments t WHERE t.organizer_id = u.id) AS tournament_count
               FROM users u ORDER BY u.created_at DESC"""
        ).fetchall()]
        tournaments = [dict(row) for row in db.execute(
            """SELECT t.*, u.display_name AS organizer_name,
                      (SELECT p.status FROM organizer_payments p
                       WHERE p.tournament_id = t.id ORDER BY p.id DESC LIMIT 1) AS payment_status
               FROM tournaments t JOIN users u ON u.id = t.organizer_id
               ORDER BY t.starts_at DESC"""
        ).fetchall()]
        payments = [dict(row) for row in db.execute(
            """SELECT p.*, u.display_name AS organizer_name, u.email AS organizer_email,
                      t.title AS tournament_title
               FROM organizer_payments p JOIN users u ON u.id = p.organizer_id
               LEFT JOIN tournaments t ON t.id = p.tournament_id
               ORDER BY p.created_at DESC"""
        ).fetchall()]
        stats = {
            "users": len(users),
            "organizers": sum(1 for user in users if user["role"] == "organizer"),
            "players": sum(1 for user in users if user["role"] == "player"),
            "tournaments": sum(1 for tournament in tournaments if tournament["status"] == "published"),
            "pending_payments": sum(1 for payment in payments if payment["status"] == "pending"),
        }
        return jsonify(users=users, tournaments=tournaments, payments=payments, stats=stats)

    @app.patch("/api/admin/payments/<int:payment_id>")
    @require_role("admin")
    def review_organizer_payment(payment_id):
        status = str((request.get_json(silent=True) or {}).get("status", "")).strip()
        if status not in ("pending", "approved", "rejected"):
            return jsonify(error="Choose pending, approved, or rejected."), 400
        db = get_db()
        db.execute("BEGIN IMMEDIATE")
        payment = db.execute(
            "SELECT tournament_id, status FROM organizer_payments WHERE id = ?",
            (payment_id,),
        ).fetchone()
        if not payment:
            db.rollback()
            return jsonify(error="Payment not found."), 404
        if status == "pending":
            if payment["status"] != "rejected":
                db.rollback()
                return jsonify(error="Only rejected payments can be reopened for review."), 409
            db.execute(
                """UPDATE organizer_payments
                   SET status = 'pending', reviewer_id = NULL, reviewed_at = NULL
                   WHERE id = ? AND status = 'rejected'""",
                (payment_id,),
            )
            db.commit()
            return jsonify(ok=True, status="pending")
        if payment["status"] != "pending":
            db.rollback()
            return jsonify(error="Only pending payments can be reviewed."), 409
        result = db.execute(
            """UPDATE organizer_payments SET status = ?, reviewer_id = ?, reviewed_at = CURRENT_TIMESTAMP
               WHERE id = ? AND status = 'pending'""",
            (status, g.user["id"], payment_id),
        )
        if payment["tournament_id"] and status == "approved":
            db.execute(
                "UPDATE tournaments SET status = 'published' "
                "WHERE id = ? AND status = 'pending_payment'",
                (payment["tournament_id"],),
            )
        db.commit()
        return jsonify(ok=True)

    @app.patch("/api/admin/users/<int:user_id>/role")
    @require_role("admin")
    def update_user_role(user_id):
        role = str((request.get_json(silent=True) or {}).get("role", "")).strip()
        if role not in ("player", "organizer"):
            return jsonify(error="Choose player or organizer."), 400
        db = get_db()
        result = db.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
        if result.rowcount == 0:
            return jsonify(error="User not found."), 404
        db.commit()
        return jsonify(ok=True)

    @app.delete("/api/admin/users/<int:user_id>")
    @require_role("admin")
    def delete_user(user_id):
        db = get_db()
        result = db.execute("DELETE FROM users WHERE id = ?", (user_id,))
        if result.rowcount == 0:
            return jsonify(error="User not found."), 404
        db.commit()
        return jsonify(ok=True)

    @app.delete("/api/admin/tournaments/<int:tournament_id>")
    @require_role("admin")
    def delete_tournament(tournament_id):
        db = get_db()
        result = db.execute("DELETE FROM tournaments WHERE id = ?", (tournament_id,))
        if result.rowcount == 0:
            return jsonify(error="Tournament not found."), 404
        db.commit()
        return jsonify(ok=True)

    return app


app = create_app()


if __name__ == "__main__":
    debug_mode = os.environ.get("FLASK_DEBUG", "").lower() in {"1", "true", "yes"}
    app.run(
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "5000")),
        debug=debug_mode,
        use_reloader=False,
        use_debugger=debug_mode,
    )