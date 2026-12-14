"""
EventHub - Student Event Management System
Tech: Python Flask (backend) + SQLite (database) + HTML/CSS/JS (frontend)
Run:  python app.py   ->  open http://127.0.0.1:5000
"""
import os
import sqlite3
import secrets
from datetime import datetime
from functools import wraps

import segno  # makes the QR code for tickets
from xml.sax.saxutils import escape
from flask import (Response, Flask, render_template, request, redirect,
                   url_for, session, flash, g, abort)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "eventhub.db")

CATEGORIES = ["Technical", "Cultural", "Sports", "Workshop", "Seminar", "Hackathon"]
ICONS = {"Technical": "🤖", "Cultural": "🎭", "Sports": "🏆",
         "Workshop": "🧠", "Seminar": "🎤", "Hackathon": "💻"}
ADMIN_CODE = os.environ.get("ADMIN_CODE", "EVENTHUB-ADMIN")  # secret code needed to create an admin account
DEPTS = ["CSE", "ISE", "ECE", "EEE", "ME", "CIVIL", "AIML"]
YEARS = ["1st Year", "2nd Year", "3rd Year", "4th Year"]

# ---------------------------------------------------------------- database
def db():
    """One database connection per request."""
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_):
    conn = g.pop("db", None)
    if conn:
        conn.close()


def q(sql, args=(), one=False):
    """Run an SQL query. one=True returns a single row (or None)."""
    cur = db().execute(sql, args)
    rows = cur.fetchall()
    db().commit()
    if one:
        return rows[0] if rows else None
    return rows


SEED_EVENTS = [
    ("Hands-on AI & Machine Learning Workshop", "Workshop", "Learn ML basics by building a small model.", "Seminar Hall 2", "2027-01-16 10:00", 100, 1),
    ("CodeStorm 24-Hour Hackathon", "Hackathon", "Build, test and pitch a project in 24 hours.", "Innovation Lab, Block A", "2027-01-23 09:00", 120, 1),
    ("Career Guidance Seminar", "Seminar", "Industry experts talk about careers and placements.", "Main Auditorium", "2027-01-30 11:00", 250, 0),
    ("Rhythm & Hues Cultural Fest", "Cultural", "Music, dance and drama performances by students.", "Open Air Theatre", "2027-02-06 16:00", 400, 0),
    ("Inter-Department Sports Tournament", "Sports", "Cricket, football and more between departments.", "College Sports Ground", "2027-02-20 08:00", 200, 0),
    ("Robotics & Electronics Expo", "Technical", "Showcase of student robots and electronics projects.", "ECE Block Atrium", "2027-03-06 10:00", 150, 0),
]


def init_db():
    con = sqlite3.connect(DB)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, usn TEXT UNIQUE,
        email TEXT UNIQUE, password TEXT, dept TEXT, year TEXT, role TEXT DEFAULT 'student');
    CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, title TEXT, category TEXT,
        description TEXT, venue TEXT, start TEXT, seats INTEGER, completed INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS registrations(id INTEGER PRIMARY KEY, user_id INTEGER, event_id INTEGER,
        ticket TEXT UNIQUE, attended INTEGER DEFAULT 0, UNIQUE(user_id, event_id));
    CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY, user_id INTEGER, event_id INTEGER,
        rating INTEGER, comment TEXT, UNIQUE(user_id, event_id));
    CREATE TABLE IF NOT EXISTS certificates(id INTEGER PRIMARY KEY, user_id INTEGER, event_id INTEGER,
        code TEXT UNIQUE, approved INTEGER DEFAULT 0, UNIQUE(user_id, event_id));
    CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, name TEXT, email TEXT, body TEXT);
    """)
    if not con.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
        con.execute("INSERT INTO users(name,usn,email,password,dept,year,role) VALUES(?,?,?,?,?,?,?)",
                    ("Event Admin", "ADMIN", "admin@eventhub.com",
                     generate_password_hash("admin123"), "Admin", "", "admin"))
    if not con.execute("SELECT 1 FROM events").fetchone():
        con.executemany("INSERT INTO events(title,category,description,venue,start,seats,completed) VALUES(?,?,?,?,?,?,?)", SEED_EVENTS)
    con.commit()
    con.close()


# Reusable query: an event plus seats left, registrations and average rating
EVENT_SQL = """SELECT e.*,
  e.seats - (SELECT COUNT(*) FROM registrations r WHERE r.event_id=e.id) AS seats_left,
  (SELECT COUNT(*) FROM registrations r WHERE r.event_id=e.id) AS reg_count,
  (SELECT ROUND(AVG(rating),1) FROM feedback f WHERE f.event_id=e.id) AS avg_rating,
  (SELECT COUNT(*) FROM feedback f WHERE f.event_id=e.id) AS fb_count
  FROM events e """

CERT_SQL = """SELECT c.*, u.name, u.usn, u.dept, e.title, e.start
  FROM certificates c JOIN users u ON u.id=c.user_id JOIN events e ON e.id=c.event_id """

# ---------------------------------------------------------------- helpers
@app.template_filter("dt")
def fmt_dt(s):
    """'2027-02-06 16:00' -> 'Sat, 6 Feb, 2027 · 4:00 PM'"""
    d = datetime.strptime(s, "%Y-%m-%d %H:%M")
    return f"{d.strftime('%a')}, {d.day} {d.strftime('%b')}, {d.year} · {d.strftime('%I:%M %p').lstrip('0')}"


@app.context_processor
def inject():
    return dict(CATEGORIES=CATEGORIES, ICONS=ICONS, DEPTS=DEPTS, YEARS=YEARS)


@app.before_request
def load_user():
    uid = session.get("uid")
    g.user = q("SELECT * FROM users WHERE id=?", (uid,), one=True) if uid else None


def login_required(f):
    @wraps(f)
    def wrap(*a, **k):
        if not g.user or g.user["role"] != "student":
            flash("Please sign in as a student first.", "error")
            return redirect(url_for("login"))
        return f(*a, **k)
    return wrap


def admin_required(f):
    @wraps(f)
    def wrap(*a, **k):
        if not g.user or g.user["role"] != "admin":
            flash("Admin sign in required.", "error")
            return redirect(url_for("login", role="admin"))
        return f(*a, **k)
    return wrap


# ---------------------------------------------------------------- public pages
@app.route("/")
def index():
    upcoming = q(EVENT_SQL + "WHERE e.completed=0 ORDER BY e.start")
    featured = max(upcoming, key=lambda e: e["seats"]) if upcoming else None
    return render_template("index.html", upcoming=upcoming, featured=featured)


@app.route("/events")
def events():
    text = request.args.get("q", "").strip()
    cat = request.args.get("cat", "All")
    sql, args = EVENT_SQL + "WHERE e.title LIKE ?", [f"%{text}%"]
    if cat in CATEGORIES:
        sql += " AND e.category=?"
        args.append(cat)
    return render_template("events.html", events=q(sql + " ORDER BY e.start", args), text=text, cat=cat)


@app.route("/event/<int:id>")
def event_detail(id):
    e = q(EVENT_SQL + "WHERE e.id=?", (id,), one=True) or abort(404)
    reg = None
    if g.user:
        reg = q("SELECT * FROM registrations WHERE user_id=? AND event_id=?", (g.user["id"], id), one=True)
    return render_template("event.html", e=e, reg=reg)


@app.post("/contact")
def contact():
    f = request.form
    q("INSERT INTO messages(name,email,body) VALUES(?,?,?)", (f["name"], f["email"], f["body"]))
    flash("Message sent. The event team will reply by email.", "ok")
    return redirect(url_for("index") + "#contact")


def cert_by_code(code):
    return q(CERT_SQL + "WHERE c.code=? AND c.approved=1", (code,), one=True)


@app.route("/verify", methods=["GET", "POST"])
def verify():
    code = (request.form.get("code") or request.args.get("code") or "").strip().upper()
    return render_template("verify.html", code=code, result=cert_by_code(code) if code else None)


@app.route("/certificate/<code>")
def certificate(code):
    return render_template("certificate.html", c=cert_by_code(code.upper()) or abort(404))


# ---------------------------------------------------------------- login / register
@app.route("/login", methods=["GET", "POST"])
def login():
    """One login page for both roles: ?role=student or ?role=admin"""
    admin = request.values.get("role") == "admin"
    if request.method == "POST":
        ident = request.form["ident"].strip()
        u = q("SELECT * FROM users WHERE (lower(email)=lower(?) OR upper(usn)=upper(?)) AND role=?",
              (ident, ident, "admin" if admin else "student"), one=True)
        if u and check_password_hash(u["password"], request.form["password"]):
            session["uid"] = u["id"]
            return redirect(url_for("admin_panel" if admin else "dashboard"))
        flash("Wrong USN/email or password. Check and try again.", "error")
    return render_template("login.html", admin=admin)


@app.route("/admin/login")
def admin_login():
    return redirect(url_for("login", role="admin"))


@app.route("/register", methods=["GET", "POST"])
def register():
    """Register page for both roles: ?role=student or ?role=admin"""
    admin = request.values.get("role") == "admin"
    if request.method == "POST":
        f = request.form
        email = f["email"].strip().lower()
        if len(f["password"]) < 6:
            flash("Password must have at least 6 characters.", "error")
        elif admin and f.get("code", "").strip() != ADMIN_CODE:
            flash("Wrong admin code. Ask the project owner for the code.", "error")
        elif q("SELECT 1 FROM users WHERE lower(email)=lower(?)", (email,), one=True) or \
                (not admin and q("SELECT 1 FROM users WHERE upper(usn)=upper(?)", (f["usn"],), one=True)):
            flash("An account with this USN or email already exists.", "error")
        elif admin:
            q("INSERT INTO users(name,usn,email,password,dept,year,role) VALUES(?,?,?,?,?,?,?)",
              (f["name"].strip(), "ADMIN-" + secrets.token_hex(3).upper(), email,
               generate_password_hash(f["password"]), "Admin", "", "admin"))
            flash("Admin account created. Please sign in on the Admin tab.", "ok")
            return redirect(url_for("login", role="admin"))
        else:
            q("INSERT INTO users(name,usn,email,password,dept,year) VALUES(?,?,?,?,?,?)",
              (f["name"].strip(), f["usn"].strip().upper(), email,
               generate_password_hash(f["password"]), f["dept"], f["year"]))
            flash("Account created. Please sign in.", "ok")
            return redirect(url_for("login"))
    return render_template("register.html", admin=admin)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


# ---------------------------------------------------------------- student side
@app.post("/event/<int:id>/register")
@login_required
def register_event(id):
    e = q(EVENT_SQL + "WHERE e.id=?", (id,), one=True) or abort(404)
    if e["completed"]:
        flash("This event is already completed.", "error")
    elif e["seats_left"] <= 0:
        flash("Sorry, no seats left.", "error")
    elif q("SELECT 1 FROM registrations WHERE user_id=? AND event_id=?", (g.user["id"], id), one=True):
        flash("You are already registered.", "error")
    else:
        q("INSERT INTO registrations(user_id,event_id,ticket) VALUES(?,?,?)",
          (g.user["id"], id, "EH-" + secrets.token_hex(4).upper()))
        flash("Registered! Your QR ticket is ready.", "ok")
        return redirect(url_for("dashboard", tab="tickets"))
    return redirect(url_for("event_detail", id=id))


@app.route("/dashboard")
@app.route("/dashboard/<tab>")
@login_required
def dashboard(tab="overview"):
    uid = g.user["id"]
    regs = q("""SELECT r.*, e.title, e.venue, e.start, e.category, e.completed,
        (SELECT 1 FROM feedback f WHERE f.user_id=r.user_id AND f.event_id=r.event_id) AS has_fb
        FROM registrations r JOIN events e ON e.id=r.event_id WHERE r.user_id=? ORDER BY e.start""", (uid,))
    certs = q(CERT_SQL + "WHERE c.user_id=? ORDER BY e.start", (uid,))
    recommended = q(EVENT_SQL + """WHERE e.completed=0 AND e.id NOT IN
        (SELECT event_id FROM registrations WHERE user_id=?) ORDER BY e.start""", (uid,))
    qrs = {}
    if tab == "tickets":  # QR code images drawn as SVG
        qrs = {r["id"]: segno.make(r["ticket"]).svg_inline(scale=5, dark="#111", light="#fff") for r in regs}
    stats = dict(total=len(regs), attended=sum(r["attended"] for r in regs),
                 certs=sum(c["approved"] for c in certs),
                 upcoming=sum(1 for r in regs if not r["completed"]))
    return render_template("student.html", tab=tab, regs=regs, certs=certs,
                           recommended=recommended, qrs=qrs, stats=stats)



def my_ticket(id):
    return q("""SELECT r.*, e.title, e.venue, e.start, e.category, u.name, u.usn
        FROM registrations r JOIN events e ON e.id=r.event_id JOIN users u ON u.id=r.user_id
        WHERE r.id=? AND r.user_id=?""", (id, g.user["id"]), one=True) or abort(404)


@app.route("/ticket/<int:id>")
@login_required
def ticket(id):
    t = my_ticket(id)
    qr = segno.make(t["ticket"]).svg_inline(scale=6, dark="#111", light="#fff")
    return render_template("ticket.html", t=t, qr=qr)


@app.route("/ticket/<int:id>/download")
@login_required
def ticket_download(id):
    """Downloads the ticket as an image file (SVG) that opens in any browser."""
    t = my_ticket(id)
    qr = segno.make(t["ticket"]).svg_data_uri(scale=6, dark="#111", light="#fff")
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="640" height="300" viewBox="0 0 640 300">
<rect width="640" height="300" rx="18" fill="#101634"/>
<text x="30" y="48" font-family="Arial" font-size="14" fill="#9b7bff">EventHub - Event Ticket</text>
<text x="30" y="92" font-family="Arial" font-size="22" font-weight="bold" fill="#ffffff">{escape(t['title'])}</text>
<text x="30" y="128" font-family="Arial" font-size="14" fill="#c9cff5">{escape(fmt_dt(t['start']))}</text>
<text x="30" y="154" font-family="Arial" font-size="14" fill="#c9cff5">Venue: {escape(t['venue'])}</text>
<text x="30" y="196" font-family="Arial" font-size="14" fill="#ffffff">{escape(t['name'])} ({escape(t['usn'])})</text>
<text x="30" y="240" font-family="Courier New" font-size="20" font-weight="bold" fill="#9b7bff">{t['ticket']}</text>
<rect x="400" y="40" width="210" height="210" rx="12" fill="#ffffff"/>
<image x="410" y="50" width="190" height="190" href="{qr}"/>
</svg>"""
    return Response(svg, mimetype="image/svg+xml",
                    headers={"Content-Disposition": f"attachment; filename=EventHub-ticket-{t['ticket']}.svg"})


@app.post("/cancel/<int:id>")
@login_required
def cancel(id):
    q("DELETE FROM registrations WHERE id=? AND user_id=? AND attended=0", (id, g.user["id"]))
    flash("Registration cancelled.", "ok")
    return redirect(url_for("dashboard", tab="registrations"))


@app.post("/feedback/<int:event_id>")
@login_required
def feedback(event_id):
    uid = g.user["id"]
    reg = q("SELECT * FROM registrations WHERE user_id=? AND event_id=? AND attended=1", (uid, event_id), one=True)
    if not reg:
        flash("Feedback opens after your attendance is marked.", "error")
    else:
        q("INSERT OR IGNORE INTO feedback(user_id,event_id,rating,comment) VALUES(?,?,?,?)",
          (uid, event_id, int(request.form["rating"]), request.form.get("comment", "").strip()))
        # feedback done -> certificate request goes to admin for approval
        q("INSERT OR IGNORE INTO certificates(user_id,event_id,code) VALUES(?,?,?)",
          (uid, event_id, "CERT-" + secrets.token_hex(4).upper()))
        flash("Thanks! Your certificate is waiting for admin approval.", "ok")
    return redirect(url_for("dashboard", tab="feedback"))


@app.post("/profile")
@login_required
def profile():
    f = request.form
    q("UPDATE users SET name=?, dept=?, year=? WHERE id=?", (f["name"].strip(), f["dept"], f["year"], g.user["id"]))
    flash("Profile saved.", "ok")
    return redirect(url_for("dashboard", tab="profile"))


@app.post("/password")
@login_required
def password():
    f = request.form
    if not check_password_hash(g.user["password"], f["current"]):
        flash("Current password is wrong.", "error")
    elif f["new"] != f["confirm"] or len(f["new"]) < 6:
        flash("New passwords must match and have 6+ characters.", "error")
    else:
        q("UPDATE users SET password=? WHERE id=?", (generate_password_hash(f["new"]), g.user["id"]))
        flash("Password changed.", "ok")
    return redirect(url_for("dashboard", tab="profile"))


# ---------------------------------------------------------------- admin side
@app.route("/admin")
@app.route("/admin/<tab>")
@admin_required
def admin_panel(tab="overview"):
    edit_id = request.args.get("edit")
    stats = dict(
        students=q("SELECT COUNT(*) c FROM users WHERE role='student'", one=True)["c"],
        events=q("SELECT COUNT(*) c FROM events", one=True)["c"],
        regs=q("SELECT COUNT(*) c FROM registrations", one=True)["c"],
        attended=q("SELECT COUNT(*) c FROM registrations WHERE attended=1", one=True)["c"],
        pending=q("SELECT COUNT(*) c FROM certificates WHERE approved=0", one=True)["c"])
    return render_template(
        "admin.html", tab=tab, stats=stats,
        events=q(EVENT_SQL + "ORDER BY e.start"),
        edit=q("SELECT * FROM events WHERE id=?", (edit_id,), one=True) if edit_id else None,
        regs=q("""SELECT r.*, u.name, u.usn, e.title FROM registrations r
                  JOIN users u ON u.id=r.user_id JOIN events e ON e.id=r.event_id ORDER BY e.start, u.name"""),
        fbs=q("""SELECT f.*, u.name, e.title FROM feedback f
                 JOIN users u ON u.id=f.user_id JOIN events e ON e.id=f.event_id ORDER BY f.id DESC"""),
        certs=q(CERT_SQL + "ORDER BY c.approved, e.start"),
        msgs=q("SELECT * FROM messages ORDER BY id DESC"))


@app.post("/admin/event/save")
@admin_required
def save_event():
    f = request.form
    vals = (f["title"], f["category"], f["description"], f["venue"], f["start"].replace("T", " "), int(f["seats"]))
    if f.get("id"):
        q("UPDATE events SET title=?,category=?,description=?,venue=?,start=?,seats=? WHERE id=?", vals + (f["id"],))
        flash("Event updated.", "ok")
    else:
        q("INSERT INTO events(title,category,description,venue,start,seats) VALUES(?,?,?,?,?,?)", vals)
        flash("Event created.", "ok")
    return redirect(url_for("admin_panel", tab="events"))


@app.post("/admin/event/<int:id>/<action>")
@admin_required
def event_action(id, action):
    if action == "delete":
        q("DELETE FROM events WHERE id=?", (id,))
        q("DELETE FROM registrations WHERE event_id=?", (id,))
    elif action == "toggle":
        q("UPDATE events SET completed = 1 - completed WHERE id=?", (id,))
    flash("Done.", "ok")
    return redirect(url_for("admin_panel", tab="events"))


@app.post("/admin/attendance/<int:id>")
@admin_required
def attendance(id):
    q("UPDATE registrations SET attended = 1 - attended WHERE id=?", (id,))
    return redirect(url_for("admin_panel", tab="attendance"))


@app.post("/admin/checkin")
@admin_required
def checkin():
    code = request.form["ticket"].strip().upper()
    if q("SELECT 1 FROM registrations WHERE ticket=?", (code,), one=True):
        q("UPDATE registrations SET attended=1 WHERE ticket=?", (code,))
        flash(f"Ticket {code}: attendance marked.", "ok")
    else:
        flash("Ticket not found.", "error")
    return redirect(url_for("admin_panel", tab="attendance"))


@app.post("/admin/certificate/<int:id>/<action>")
@admin_required
def certificate_action(id, action):
    q("UPDATE certificates SET approved=? WHERE id=?", (1 if action == "approve" else 0, id))
    flash("Certificate approved and sent to student." if action == "approve" else "Approval removed.", "ok")
    return redirect(url_for("admin_panel", tab="certificates"))


init_db()

if __name__ == "__main__":
    app.run(debug=True)
