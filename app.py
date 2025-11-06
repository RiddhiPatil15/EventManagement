from flask import Flask, render_template, request, redirect, url_for, session, Response, send_file
import firebase_admin
from firebase_admin import credentials, firestore
import datetime
import re
import io
from reportlab.pdfgen import canvas
import csv

app = Flask(__name__)
app.secret_key = "your_secret_key"

# ---------------- Firebase Initialization ----------------
cred = credentials.Certificate("serviceAccountKey.json")
firebase_admin.initialize_app(cred)
db = firestore.client()

# ---------------- Utility Functions ----------------
def validate_password(password):
    """At least 8 chars, 1 uppercase, 1 number"""
    if len(password) < 8: return False
    if not re.search(r'[A-Z]', password): return False
    if not re.search(r'\d', password): return False
    return True

def get_today_and_next_year():
    today = datetime.date.today()
    next_year = today + datetime.timedelta(days=365)
    return today.isoformat(), next_year.isoformat()

# ---------------- Home ----------------
@app.route("/")
def home():
    return render_template("home.html")

# ---------------- Unified Login/Signup ----------------
@app.route("/login_signup", methods=["GET","POST"])
def login_signup():
    action = request.form.get("action") or request.args.get("action", "login")
    error = None
    success = None

    if request.method == "POST":
        role = request.form.get("role")
        username = request.form.get("username","").strip()
        password = request.form.get("password","").strip()

        # ---------------- Signup ----------------
        if action == "signup":
            # Optional: allow signup for all roles (or just user)
            if role not in ["user","organizer","admin"]:
                error = "Invalid role selected for signup."
            elif role=="user" and not validate_password(password):
                error = "Password must be 8+ chars, 1 uppercase, 1 number."
            else:
                # Check if username/email already exists
                collection_name = "users" if role=="user" else "admins"
                existing_user = db.collection(collection_name).where(
                    "email" if role=="user" else "username","==", username
                ).get()
                if existing_user:
                    error = f"{role.capitalize()} already exists! Please login."
                else:
                    data = {
                        "password": password,
                        "role": role
                    }
                    if role=="user":
                        data["email"] = username
                        data["name"] = ""
                        data["contact"] = ""
                        data["created_at"] = datetime.datetime.now()
                    else:
                        data["username"] = username
                        data["created_at"] = datetime.datetime.now()

                    db.collection(collection_name).add(data)
                    success = f"{role.capitalize()} signup successful! Please login."
                    action = "login"

        # ---------------- Login ----------------
        elif action == "login":
            if role == "user":
                users = db.collection("users").where("email","==",username).where("password","==",password).get()
                if users:
                    session["role"] = "user"
                    session["email"] = username
                    session["user_id"] = users[0].id
                    return redirect(url_for("user_dashboard"))
                else:
                    error = "Invalid user credentials! If new, please signup."
            elif role in ["admin","organizer"]:
                # Login admin/organizer from admins collection
                all_users = db.collection("admins").where("role","==",role).stream()
                matched_user = None
                for u in all_users:
                    u_dict = u.to_dict()
                    if u_dict.get("username","").strip().lower() == username.lower() and u_dict.get("password","") == password:
                        matched_user = u
                        break
                if matched_user:
                    session["role"] = role
                    session["email"] = username
                    session["user_id"] = matched_user.id
                    return redirect(url_for("admin_dashboard") if role=="admin" else url_for("organizer_dashboard"))
                else:
                    error = f"Invalid {role} credentials!"

    # GET request or after failed POST
    return render_template("home.html", action=action, error=error, success=success)

# ---------------- Logout ----------------
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

# ---------------- User Dashboard ----------------
@app.route("/user_dashboard")
def user_dashboard():
    if session.get("role") != "user":
        return redirect(url_for("home"))
    events_docs = db.collection("events").stream()
    user_regs = db.collection("registrations").where("email", "==", session["email"]).stream()
    registered_event_ids = [r.to_dict()["event_id"] for r in user_regs]
    events = []
    for e in events_docs:
        e_dict = e.to_dict()
        e_dict["id"] = e.id
        e_dict["registered"] = e.id in registered_event_ids
        events.append(e_dict)
    return render_template("register_event.html", events=events)

# ---------------- Register Event ----------------
@app.route("/register_event", methods=["POST"])
def register_event():
    if session.get("role") != "user":
        return redirect(url_for("home"))
    name = request.form.get("name")
    email = request.form.get("email")
    contact = request.form.get("contact")
    event_id = request.form.get("event_id")
    existing = db.collection("registrations").where("email","==",email).where("event_id","==",event_id).get()
    if existing:
        return redirect(url_for("user_dashboard"))
    db.collection("registrations").add({
        "name": name,
        "email": email,
        "contact": contact,
        "event_id": event_id,
        "registered_at": datetime.datetime.now()
    })
    return redirect(url_for("user_dashboard"))
@app.route("/unregister_event/<event_id>")
def unregister_event(event_id):
    if session.get("role") != "user":
        return redirect(url_for("home"))
    regs = db.collection("registrations").where("email", "==", session["email"]).where("event_id", "==", event_id).stream()
    for r in regs:
        db.collection("registrations").document(r.id).delete()
    return redirect(url_for("user_dashboard"))

# ---------------- Organizer Dashboard ----------------
@app.route("/organizer_dashboard")
def organizer_dashboard():
    if session.get("role") != "organizer":
        return redirect(url_for("home"))

    organizer_id = session["user_id"]

    # Fetch events created by this organizer
    events_ref = db.collection("events").where("creator_id", "==", organizer_id).stream()
    events = []
    total_attendees = 0
    user_emails = set()  # To count unique users
    total_events = 0

    for e in events_ref:
        event = e.to_dict()
        event["id"] = e.id

        # Fetch registrations for this event
        regs = db.collection("registrations").where("event_id", "==", e.id).stream()
        regs_list = list(regs)
        attendee_count = len(regs_list)
        event["attendee_count"] = attendee_count
        total_attendees += attendee_count

        # Collect unique user emails
        for r in regs_list:
            user_emails.add(r.to_dict().get("email"))

        events.append(event)
        total_events += 1

    total_users = len(user_emails)  # Unique users who attended this organizer's events

    return render_template(
        "organizer_dashboard.html",
        events=events,
        total_users=total_users,
        total_events=total_events,
        total_attendees=total_attendees
    )

# ---------------- Admin Dashboard ----------------
@app.route("/admin_dashboard")
def admin_dashboard():
    if session.get("role") != "admin":
        return redirect(url_for("home"))
    events_docs = db.collection("events").stream()
    events = []
    for e in events_docs:
        e_dict = e.to_dict()
        creator_doc = db.collection("admins").document(e_dict.get("creator_id","")).get().to_dict() if e_dict.get("creator_id") else None
        creator_name = creator_doc["username"] if creator_doc else "Unknown"
        attendee_count = len(list(db.collection("registrations").where("event_id","==",e.id).stream()))
        events.append({**e_dict,"id":e.id,"attendee_count":attendee_count,"creator":creator_name})
    total_users = len(list(db.collection("users").stream()))
    total_events = len(events)
    total_attendees = len(list(db.collection("registrations").stream()))
    return render_template("admin_dashboard.html", events=events,
                           total_users=total_users, total_events=total_events,
                           total_attendees=total_attendees)

# ---------------- Add/Edit/Delete Events ----------------
@app.route("/add_event", methods=["GET","POST"])
def add_event():
    if session.get("role") not in ["admin","organizer"]:
        return redirect(url_for("home"))
    today, next_year = get_today_and_next_year()
    if request.method=="POST":
        name = request.form["name"]
        date = request.form["date"]
        venue = request.form["venue"]
        creator_id = session["user_id"]
        db.collection("events").add({
            "name":name,
            "date":date,
            "venue":venue,
            "creator_id":creator_id,
            "created_at":datetime.datetime.now()
        })
        if session.get("role")=="admin":
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("organizer_dashboard"))
    return render_template("add_event.html", today=today, next_year=next_year)

@app.route("/edit_event/<event_id>", methods=["GET","POST"])
def edit_event(event_id):
    # Only admin or organizer can access
    if session.get("role") not in ["admin", "organizer"]:
        return redirect(url_for("home"))

    # Fetch the event document
    event_doc = db.collection("events").document(event_id)
    event_snapshot = event_doc.get()

    if not event_snapshot.exists:
        return "Event not found!", 404

    event = event_snapshot.to_dict()
    event['id'] = event_doc.id  # ⚠ Add document ID for template

    # Organizers can edit only their own events
    if session.get("role") == "organizer" and event.get("creator_id") != session.get("user_id"):
        return redirect(url_for("organizer_dashboard"))

    # Dates for form validation
    today, next_year = get_today_and_next_year()

    # Handle POST (update)
    if request.method == "POST":
        updated_data = {
            "name": request.form["name"],
            "date": request.form["date"],
            "time": request.form["time"],  # ⚠ Include time
            "venue": request.form["venue"]
        }
        event_doc.update(updated_data)

        if session.get("role") == "admin":
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("organizer_dashboard"))

    # GET request – render form
    return render_template("edit_event.html", event=event, today=today, next_year=next_year)


@app.route("/profile", methods=["GET","POST"])
def profile():
    if session.get("role") != "user":
        return redirect(url_for("home"))

    user_doc = db.collection("users").document(session["user_id"])
    user_data = user_doc.get().to_dict()

    if request.method == "POST":
        user_doc.update({
            "name": request.form["name"],
            "email": request.form["email"],
            "contact": request.form["contact"]
        })
        success = "Profile updated successfully!"
    else:
        success = None

    # Get user's registered events
    regs = db.collection("registrations").where("email","==",user_data["email"]).stream()
    registrations = []
    for r in regs:
        reg = r.to_dict()
        event = db.collection("events").document(reg["event_id"]).get().to_dict()
        registrations.append({
            "event_id": reg["event_id"],
            "event_name": event["name"],
            "event_date": event["date"]
        })

    return render_template("profile.html", user=user_data, registrations=registrations, success=success)

# ---------------- Edit/Delete Events ----------------

@app.route("/delete_event/<event_id>")
def delete_event(event_id):
    if session.get("role") not in ["admin","organizer"]:
        return redirect(url_for("home"))
    event_doc = db.collection("events").document(event_id)
    event = event_doc.get().to_dict()
    if session.get("role")=="organizer" and event.get("creator_id") != session["user_id"]:
        return redirect(url_for("organizer_dashboard"))
    db.collection("events").document(event_id).delete()
    regs = db.collection("registrations").where("event_id","==",event_id).stream()
    for r in regs:
        db.collection("registrations").document(r.id).delete()
    if session.get("role")=="admin":
        return redirect(url_for("admin_dashboard"))
    return redirect(url_for("organizer_dashboard"))

# ---------------- Export CSV / PDF ----------------
@app.route("/export_event_csv/<event_id>")
def export_event_csv(event_id):
    if session.get("role") not in ["admin","organizer"]:
        return redirect(url_for("home"))
    regs = db.collection("registrations").where("event_id","==",event_id).stream()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Name","Email","Contact"])
    for r in regs:
        d = r.to_dict()
        writer.writerow([d["name"],d["email"],d["contact"]])
    return Response(output.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition":f"attachment;filename=event_{event_id}.csv"})


@app.route("/download_event_pdf/<event_id>")
def download_event_pdf(event_id):
    role = session.get("role")

    if not role:
        return redirect(url_for("home"))

    # --- Fetch registrations based on role ---
    if role == "user":
        regs = db.collection("registrations").where("event_id", "==", event_id)\
                                             .where("email", "==", session["email"]).stream()
    elif role in ["admin", "organizer"]:
        regs = db.collection("registrations").where("event_id", "==", event_id).stream()
    else:
        return redirect(url_for("home"))

    regs_list = list(regs)
    if not regs_list:
        return "No registrations found for this event."

    # --- Generate PDF ---
    buffer = io.BytesIO()
    p = canvas.Canvas(buffer)
    p.setFont("Helvetica-Bold", 16)
    p.drawString(50, 800, f"Event Report - {event_id}")
    p.setFont("Helvetica", 12)
    y = 760

    for r in regs_list:
        d = r.to_dict()
        name = d.get("name", "N/A")
        email = d.get("email", "N/A")
        contact = d.get("contact", "N/A")
        p.drawString(50, y, f"{name} | {email} | {contact}")
        y -= 20
        if y < 50:
            p.showPage()
            y = 800

    p.save()
    buffer.seek(0)

    return send_file(
        buffer,
        as_attachment=True,
        download_name=f"event_{event_id}.pdf",
        mimetype="application/pdf"
    )


# ---------------- Run App ----------------
if __name__=="__main__":
    app.run(debug=True)
