import secrets
from flask import Response, send_file
from datetime import date

import psycopg
from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from database import connect
from io import BytesIO
from PIL import Image, ImageOps
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4

LATE_FEE_PER_DAY = 500


def bill(row, today):
    days = max((today - row["start_date"]).days, 1)
    fine = max((today - row["due_date"]).days, 0) * LATE_FEE_PER_DAY
    return days, fine, days * row["daily_rate"] + fine


def read_photo(upload):
    if not upload:
        return None
    try:
        with Image.open(upload.stream, formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > 20000000:
                raise ValueError
            image.thumbnail((960, 640))
            out = BytesIO()
            ImageOps.exif_transpose(image).convert("RGB").save(out, "JPEG", quality=88)
            return out.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError(
            "Choose a valid JPG, PNG or WebP up to 20 megapixels."
        ) from exc


def invoice_pdf(r):
    stream = BytesIO()
    pdf = Canvas(stream, pagesize=A4)
    navy, teal = "#102441", "#076966"
    pdf.setTitle(f"DriveEasy invoice {r['rental_id']}")

    def line(x, y, value, size=12, bold=False, color=navy, right=False):
        font = "Helvetica-Bold" if bold else "Helvetica"
        value = " ".join(str(value).split())
        size = min(size, 340 * size / max(1, pdf.stringWidth(value, font, size)))
        pdf.setFont(font, size)
        pdf.setFillColor(color)
        (pdf.drawRightString if right else pdf.drawString)(x, y, value)

    pdf.setFillColor(navy)
    pdf.rect(0, 720, 596, 125, fill=1, stroke=0)
    line(42, 768, "DriveEasy", 26, True, "#61e3c2")
    line(553, 770, f"PAID   /   INVOICE #{r['rental_id']}", 14, True, "#ffffff", True)
    rows = [
        ("Customer", r["name"]),
        ("Vehicle", f"{r['model']}  /  {r['reg_no']}"),
        ("Pickup", r["start_date"]),
        ("Due", r["due_date"]),
        ("Returned", r["return_date"]),
        ("Paid via", r["method"]),
        ("Payment date", r["payment_date"]),
    ]
    for i, (label, value) in enumerate(rows):
        line(42, 668 - i * 33, label, color=teal)
        line(553, 668 - i * 33, value, bold=True, right=True)
    days = max(1, (r["return_date"] - r["start_date"]).days)
    late = max(0, (r["return_date"] - r["due_date"]).days)
    pdf.setStrokeColor("#cbd7df")
    pdf.line(42, 430, 553, 430)
    line(42, 392, f"Rental ({days} days at Rs {r['daily_rate']:,})")
    line(553, 392, f"Rs {r['amount'] - r['late_fee']:,}", right=True)
    line(42, 350, f"Late fee ({late} days overdue)")
    line(553, 350, f"Rs {r['late_fee']:,}", right=True)
    line(42, 281, "Total paid", 18, True, teal)
    line(553, 281, f"Rs {r['amount']:,}", 18, True, teal, True)
    line(42, 72, "Thank you for choosing DriveEasy.", 11)
    pdf.save()
    stream.seek(0)
    return stream


import csv
import re
from datetime import date
from io import StringIO
from pathlib import Path
from flask import request, Response, flash

PHOTOS = {
    p.stem.replace("_", " ").lower(): "models/" + p.name
    for p in (Path(__file__).parent / "static" / "models").glob("*.jpg")
}


def photo_for(model):
    model = " ".join(model.lower().split())
    for key, path in PHOTOS.items():
        if any(
            model == k or model.startswith(k + " ") for k in (key, key.split(" ", 1)[1])
        ):
            return path


def mobile(value):
    digits = re.sub(r"[\s()-]", "", value or "")
    if re.fullmatch(r"(?:\+?92|0)3[0-9]{9}", digits):
        return "0" + digits[-10:]
    return ""


def customer_data(form):
    name, phone, cnic, licence = [
        form[k].strip() for k in ("name", "phone", "cnic", "license_no")
    ]
    if not mobile(phone) or len(phone) > 13:
        raise ValueError("Enter a Pakistani mobile number such as 03XXXXXXXXX.")
    if not re.fullmatch("[0-9]{13}", cnic) or not name or not licence:
        raise ValueError("Enter a name, a 13-digit CNIC and a licence.")
    return name, mobile(phone), cnic, licence


def report(rows, date_key, columns):
    start, end = request.args.get("start", ""), request.args.get("end", "")
    try:
        low = date.fromisoformat(start) if start else date.min
        high = date.fromisoformat(end) if end else date.max
        if low > high:
            raise ValueError
    except ValueError:
        flash("Check the date range. From must be on or before To.", "error")
        return [], None
    rows = [row for row in rows if low <= row[date_key] <= high]
    if request.args.get("export") != "csv":
        return rows, None

    def cell(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    stream = StringIO()
    writer = csv.writer(stream)
    writer.writerow([key.replace("_", " ").title() for key in columns])
    writer.writerows([cell(row[key]) for key in columns] for row in rows)
    return rows, Response(
        stream.getvalue().encode("utf-8-sig"),
        mimetype="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{request.endpoint}.csv"'
        },
    )


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
app.secret_key = secrets.token_hex(16)


def get_db():
    if "db" not in g:
        g.db = connect()
    return g.db


@app.teardown_appcontext
def close_db(error):
    if "db" in g:
        g.db.close()


def query(sql, values=()):
    return get_db().execute(sql, values).fetchall()


@app.before_request
def protect():
    # Every form must send back our secret token
    if request.method == "POST" and (
        not session.get("token") or request.form.get("token") != session["token"]
    ):
        abort(400)
    session.setdefault("token", secrets.token_hex(16))
    # Only logged in employees can open other pages
    if request.endpoint in ("login", "static"):
        return
    if "employee_id" not in session:
        return redirect(url_for("login"))

    user = (
        get_db()
        .execute(
            "SELECT enabled,is_admin,auth_version FROM employee WHERE employee_id=%s",
            (session["employee_id"],),
        )
        .fetchone()
    )
    if (
        not user
        or not user["enabled"]
        or user["auth_version"] != session.get("auth_version")
    ):
        session.clear()
        return redirect(url_for("login"))
    g.admin = bool(user["is_admin"])
    admin_only = request.endpoint in ("staff", "categories", "change_fleet")
    if request.method == "POST":
        admin_only |= request.endpoint == "cars" or (
            request.endpoint == "manage"
            and (
                request.view_args["kind"] == "car"
                or request.form.get("action") == "delete"
            )
        )
    if admin_only and not g.admin:
        abort(403)


# ---------- Login ----------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        rows = query(
            "SELECT * FROM employee WHERE username = %s", (request.form["username"],)
        )
        if (
            rows
            and rows[0]["enabled"]
            and check_password_hash(rows[0]["password"], request.form["password"])
        ):
            session.clear()
            session["auth_version"] = rows[0]["auth_version"]
            session["employee_id"] = rows[0]["employee_id"]
            session["name"] = rows[0]["name"]
            return redirect(url_for("dashboard"))
        flash("Wrong username or password")
    return render_template("index.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------- Dashboard ----------
@app.route("/")
def dashboard():
    stats = query(
        """
        SELECT (SELECT COUNT(*) FROM rental WHERE return_date IS NULL) AS active,
               (SELECT COUNT(*) FROM rental WHERE return_date IS NULL AND due_date < %s) AS overdue,
               (SELECT COALESCE(SUM(amount), 0) FROM payment) AS revenue
    """,
        (date.today().isoformat(),),
    )[0]

    fleet = query("""SELECT model, reg_no, maintenance, status FROM car
                     WHERE in_fleet ORDER BY model, reg_no""")
    service = [car for car in fleet if car["maintenance"]]
    rented = sum(car["status"] == "Rented" and not car["maintenance"] for car in fleet)
    stats = dict(stats)
    stats["available"] = len(fleet) - len(service) - rented

    popular = query("""
        SELECT car.model, COUNT(*) AS times
        FROM rental JOIN car ON car.car_id = rental.car_id
        GROUP BY car.car_id ORDER BY times DESC LIMIT 5
    """)

    yearly = query("""
        SELECT to_char(payment_date, 'YYYY') AS year, SUM(amount) AS total
        FROM payment GROUP BY 1 ORDER BY 1 DESC
    """)
    monthly = query("""
        SELECT to_char(payment_date, 'YYYY-MM') AS month, SUM(amount) AS total
        FROM payment GROUP BY month ORDER BY month DESC LIMIT 6
    """)
    return render_template(
        "index.html",
        recent=active_rentals()[:5],
        today=date.today(),
        stats=stats,
        fleet_size=len(fleet),
        rented=rented,
        service=service,
        popular=popular,
        monthly=monthly,
        yearly=yearly,
    )


def fleet_redirect():
    filters = {
        k: request.form[k]
        for k in ("search", "status", "category")
        if request.form.get(k)
    }
    return redirect(url_for("cars", **filters))


def checked_customer(form, record_id=0):
    values = customer_data(form)
    if query(
        "SELECT 1 FROM customer WHERE replace(trim(cnic),'-','')=%s AND customer_id<>%s",
        (values[2], record_id),
    ):
        raise ValueError("A customer with this CNIC already exists.")
    return values


app.jinja_env.filters["mobile"] = mobile


# ---------- Cars ----------
@app.route("/cars", methods=["GET", "POST"])
def cars():
    if request.method == "POST":
        f = request.form
        registrations = [r.strip().upper() for r in f["reg_no"].split(",")]
        if (
            not all(registrations)
            or len(set(registrations)) != len(registrations)
            or not f["model"].strip()
        ):
            flash(
                "Enter one unique registration per car, separated by commas.", "error"
            )
            return fleet_redirect()
        try:
            photo = read_photo(request.files.get("photo"))
            db = get_db()
            with db.transaction():
                for reg in registrations:
                    db.execute(
                        "INSERT INTO car (category_id, reg_no, model, year, photo) VALUES (%s, %s, %s, %s, %s)",
                        (f["category_id"], reg, f["model"].strip(), f["year"], photo),
                    )
            flash(f"Added {len(registrations)} car(s)")
        except ValueError as error:
            flash(str(error), "error")
        except psycopg.errors.UniqueViolation:
            flash("A car with this registration number already exists", "error")
        return fleet_redirect()

    search = request.args.get("search", "")
    rows = query(
        """
        SELECT car.car_id, model, reg_no, year, status, in_fleet, maintenance, car.category_id, photo IS NOT NULL AS has_photo, category.category_name, category.daily_rate
        FROM car JOIN category ON category.category_id = car.category_id
        WHERE car.model ILIKE %s OR car.reg_no ILIKE %s ORDER BY car.reg_no, car.car_id
    """,
        (f"%{search}%", f"%{search}%"),
    )
    inventory = query("""
        SELECT count(*) AS total,
               count(*) FILTER (WHERE NOT maintenance AND status='Available') AS available,
               count(*) FILTER (WHERE NOT maintenance AND status='Rented') AS rented,
               count(*) FILTER (WHERE maintenance) AS service
        FROM car WHERE in_fleet
    """)[0]
    status = request.args.get("status", "")
    category = request.args.get("category", "")
    results = []
    for row in rows:
        state = (
            "Removed"
            if not row["in_fleet"]
            else "Maintenance" if row["maintenance"] else row["status"]
        )
        if (not status or status == state) and (
            not category or category == str(row["category_id"])
        ):
            results.append(dict(row, state=state, example=photo_for(row["model"])))
    categories = query("SELECT * FROM category")
    return render_template(
        "index.html",
        inventory=inventory,
        cars=results,
        state=status,
        category=category,
        categories=categories,
        search=search,
    )


@app.post("/cars/<int:car_id>/fleet")
def change_fleet(car_id):
    action = request.form.get("action")
    if action in ("service", "ready"):
        changed = (
            get_db()
            .execute(
                """
            UPDATE car SET maintenance = %s
            WHERE car_id = %s AND in_fleet AND status = 'Available'
        """,
                (action == "service", car_id),
            )
            .rowcount
        )
        flash(
            "Maintenance updated" if changed else "Return or restore this car first.",
            "success" if changed else "error",
        )
        return fleet_redirect()
    if action not in ("restore", "remove"):
        abort(400)
    enabled = action == "restore"
    changed = (
        get_db()
        .execute(
            """
        UPDATE car SET in_fleet = %s
        WHERE car_id = %s AND status = 'Available' AND NOT maintenance AND in_fleet <> %s
    """,
            (enabled, car_id, enabled),
        )
        .rowcount
    )
    flash(
        (
            "Fleet updated"
            if changed
            else "Car unavailable or already updated. Check its status."
        ),
        "success" if changed else "error",
    )
    return fleet_redirect()


# ---------- Customers ----------
@app.route("/customers", methods=["GET", "POST"])
def customers():
    if request.method == "POST":
        f = request.form
        try:
            db = get_db()
            with db.transaction():
                db.execute(
                    "INSERT INTO customer (name, phone, cnic, license_no) VALUES (%s, %s, %s, %s)",
                    checked_customer(f),
                )
            flash("Customer added")
        except ValueError as error:
            flash(str(error), "error")
        except psycopg.errors.UniqueViolation:
            flash("A customer with this CNIC already exists", "error")
        return redirect(url_for("customers"))
    search = request.args.get("search", "").strip()
    rows = query(
        "SELECT * FROM customer WHERE name ILIKE %s OR phone ILIKE %s ORDER BY customer_id DESC",
        (f"%{search}%", f"%{search}%"),
    )
    return render_template("index.html", customers=rows, search=search)


# Payments are recorded automatically when a car is returned.
@app.route("/payments")
def payments():
    method = request.args.get("method", "")
    rows = query(
        """
        SELECT payment.*, billed_name AS name, billed_model AS model, billed_plate AS reg_no
        FROM payment JOIN rental USING (rental_id)
        JOIN customer USING (customer_id)
        JOIN car USING (car_id)
        WHERE payment.method = %s OR %s = ''
        ORDER BY payment_id DESC
    """,
        (method, method),
    )
    rows, download = report(
        rows,
        "payment_date",
        "payment_id payment_date rental_id name model reg_no method amount".split(),
    )
    if download is not None:
        return download
    return render_template("index.html", payments=rows, method=method)


# Category prices apply to new rentals only.
@app.route("/categories", methods=["GET", "POST"])
def categories():
    if request.method == "POST":
        rate = request.form.get("daily_rate", type=int)
        category_id = request.form.get("category_id")
        name = request.form.get("category_name", "").strip()
        if not rate or not 1 <= rate <= 1000000:
            flash("Enter a daily rate between Rs 1 and Rs 1,000,000.", "error")
        elif category_id:
            get_db().execute(
                "UPDATE category SET daily_rate = %s WHERE category_id = %s",
                (rate, category_id),
            )
            flash("Daily rate updated for future rentals.")
        elif not name:
            flash("Enter a category name.", "error")
        elif query(
            "SELECT category_id FROM category WHERE lower(category_name) = lower(%s)",
            (name,),
        ):
            flash("This category already exists.", "error")
        else:
            get_db().execute(
                "INSERT INTO category (category_name, daily_rate) VALUES (%s, %s)",
                (name, rate),
            )
            flash("Category added.")
        return redirect(url_for("categories"))

    rows = query("""
        SELECT category.*, COUNT(car.car_id) AS cars
        FROM category LEFT JOIN car USING (category_id)
        GROUP BY category.category_id ORDER BY category.category_id
    """)
    return render_template("index.html", categories=rows)


# Active rentals appear on both the dashboard and the rentals page.
def active_rentals():
    return query("""
        SELECT rental.*, customer.name AS customer, car.model, car.reg_no
        FROM rental JOIN customer USING (customer_id) JOIN car USING (car_id)
        WHERE return_date IS NULL
        ORDER BY due_date, rental_id DESC
    """)


@app.route("/history")
def history():
    search = request.args.get("search", "").strip()
    pattern = f"%{search}%"
    rows = query(
        """
        SELECT rental.*, billed_name AS customer, billed_model AS model, billed_plate AS reg_no,
               payment.method, payment.amount, employee.name AS staff
        FROM rental JOIN customer USING (customer_id)
        JOIN car USING (car_id)
        JOIN employee USING (employee_id)
        JOIN payment USING (rental_id)
        WHERE return_date IS NOT NULL
          AND (billed_name ILIKE %s OR billed_model ILIKE %s OR billed_plate ILIKE %s)
        ORDER BY payment_id DESC
    """,
        (pattern, pattern, pattern),
    )
    rows, download = report(
        rows,
        "return_date",
        "rental_id customer model reg_no start_date due_date return_date staff method late_fee amount".split(),
    )
    if download is not None:
        return download
    return render_template("index.html", rentals=rows, search=search)


# ---------- Rentals ----------
@app.route("/rentals", methods=["GET", "POST"])
def rentals():
    today = date.today().isoformat()
    if request.method == "POST":
        f = request.form
        try:
            due = date.fromisoformat(f.get("due_date", ""))
            if (
                due < date.today()
                or not f.get("car_id", type=int)
                or not f.get("customer_id", type=int)
            ):
                raise ValueError
            if not query(
                "SELECT 1 FROM customer WHERE customer_id=%s", (f["customer_id"],)
            ):
                raise ValueError
        except ValueError:
            flash("Choose a customer, a car and a due date of today or later.", "error")
            return redirect(url_for("rentals"))
        db = get_db()
        with db.transaction():
            # Mark the car as rented only if it is still available
            changed = db.execute(
                "UPDATE car SET status = 'Rented' WHERE car_id = %s AND in_fleet AND NOT maintenance AND status = 'Available'",
                (f["car_id"],),
            ).rowcount
            if changed:
                rate = db.execute(
                    """SELECT daily_rate FROM category JOIN car USING (category_id)
                                     WHERE car_id = %s""",
                    (f["car_id"],),
                ).fetchone()["daily_rate"]
                db.execute(
                    """INSERT INTO rental
                              (customer_id, car_id, employee_id, start_date, due_date, daily_rate)
                              VALUES (%s, %s, %s, %s, %s, %s)""",
                    (
                        f["customer_id"],
                        f["car_id"],
                        session["employee_id"],
                        today,
                        f["due_date"],
                        rate,
                    ),
                )
                flash("Car rented")
            else:
                flash("This car is not available", "error")
        return redirect(url_for("rentals"))

    return render_template(
        "index.html",
        rentals=active_rentals(),
        current=date.today(),
        bill=bill,
        fee=LATE_FEE_PER_DAY,
        today=today,
        customers=query("SELECT * FROM customer"),
        cars=query(
            "SELECT car_id, model, reg_no, daily_rate FROM car JOIN category USING (category_id) WHERE in_fleet AND NOT maintenance AND status = 'Available'"
        ),
    )


@app.route("/return/<int:rental_id>", methods=["POST"])
def return_car(rental_id):
    today = date.today()
    db = get_db()
    with db.transaction():
        rental = db.execute(
            "SELECT * FROM rental WHERE rental_id = %s AND return_date IS NULL FOR UPDATE",
            (rental_id,),
        ).fetchone()
        if rental:
            days, fine, total = bill(rental, today)
            db.execute(
                """UPDATE rental SET return_date = %s, total_amount = %s, late_fee = %s,
                   billed_name = (SELECT name FROM customer WHERE customer.customer_id = rental.customer_id),
                   billed_model = (SELECT model FROM car WHERE car.car_id = rental.car_id),
                   billed_plate = (SELECT reg_no FROM car WHERE car.car_id = rental.car_id)
                   WHERE rental_id = %s""",
                (today.isoformat(), total, fine, rental_id),
            )
            db.execute(
                "UPDATE car SET status = 'Available' WHERE car_id = %s",
                (rental["car_id"],),
            )
            db.execute(
                "INSERT INTO payment (rental_id, amount, payment_date, method) VALUES (%s, %s, %s, %s)",
                (rental_id, total, today.isoformat(), request.form["method"]),
            )
            flash(
                f"Car returned. Bill: Rs {total} for {days} day(s), including Rs {fine} late fee. Invoice in Payments."
            )
    return redirect(url_for("rentals"))


@app.errorhandler(413)
def too_large(error):
    flash("Upload a smaller image. The request limit is 8 MB.", "error")
    return fleet_redirect()


@app.get("/cars/<int:car_id>/photo")
def car_photo(car_id):
    row = (
        get_db()
        .execute("SELECT photo FROM car WHERE car_id = %s", (car_id,))
        .fetchone()
    )
    if not row or not row["photo"]:
        abort(404)
    return Response(
        bytes(row["photo"]),
        mimetype="image/jpeg",
        headers={"Cache-Control": "private, no-store"},
    )


@app.get("/invoice/<int:rental_id>")
def invoice(rental_id):
    row = (
        get_db()
        .execute(
            """
        SELECT rental.*, payment.amount, payment.method, payment.payment_date,
               billed_name AS name, billed_model AS model, billed_plate AS reg_no
        FROM rental JOIN payment USING (rental_id)
        WHERE rental_id = %s AND return_date IS NOT NULL
    """,
            (rental_id,),
        )
        .fetchone()
    )
    if not row:
        abort(404)
    return send_file(
        invoice_pdf(row),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"DriveEasy-{rental_id}.pdf",
    )


@app.post("/manage/<kind>/<int:record_id>")
def manage(kind, record_id):
    if kind not in ("car", "customer"):
        abort(404)
    page = kind + "s"
    f = request.form
    db = get_db()
    try:
        with db.transaction():
            if f.get("action") == "delete":
                # Lock the parent before checking for linked rentals.
                exists = db.execute(
                    f"SELECT {kind}_id FROM {kind} WHERE {kind}_id = %s FOR UPDATE",
                    (record_id,),
                ).fetchone()
                if not exists:
                    raise ValueError("Record no longer exists.")
                if db.execute(
                    f"SELECT 1 FROM rental WHERE {kind}_id = %s LIMIT 1", (record_id,)
                ).fetchone():
                    raise ValueError("Cannot delete a record with rental history.")
                db.execute(f"DELETE FROM {kind} WHERE {kind}_id = %s", (record_id,))
                flash("Record deleted.")
            elif f.get("action") == "edit":
                if kind == "car":
                    year = f.get("year", type=int)
                    plate = f["reg_no"].strip().upper()
                    if (
                        not year
                        or not 1900 <= year <= 2099
                        or not plate
                        or "," in plate
                        or not f["model"].strip()
                    ):
                        raise ValueError("Check the year, model and registration.")
                    photo = read_photo(request.files.get("photo"))
                    changed = db.execute(
                        """
                        UPDATE car SET model=%s, reg_no=%s, year=%s, category_id=%s,
                        photo=CASE WHEN %s THEN NULL ELSE COALESCE(%s, photo) END
                        WHERE car_id=%s AND status='Available'
                    """,
                        (
                            f["model"].strip(),
                            plate,
                            year,
                            f["category_id"],
                            "clear_photo" in f,
                            photo,
                            record_id,
                        ),
                    ).rowcount
                else:
                    values = checked_customer(f, record_id)
                    changed = db.execute(
                        """
                        UPDATE customer SET name=%s, phone=%s, cnic=%s, license_no=%s
                        WHERE customer_id=%s
                    """,
                        (*values, record_id),
                    ).rowcount
                flash(
                    (
                        "Changes saved."
                        if changed
                        else "Cannot edit a missing or rented car."
                    ),
                    "success" if changed else "error",
                )
            else:
                abort(400)
    except ValueError as error:
        flash(str(error), "error")
    except (psycopg.IntegrityError, psycopg.DataError):
        flash("Check for duplicate, invalid or linked records.", "error")
    return fleet_redirect() if page == "cars" else redirect(url_for(page))


@app.route("/staff", methods=["GET", "POST"])
def staff():
    if request.method == "POST":
        f = request.form
        if f.get("action") in ("reset", "disable", "enable"):
            target = f.get("employee_id", type=int)
            if not target or target == session["employee_id"]:
                abort(403)
            if f["action"] == "reset":
                if f.get("temporary") != f.get("confirmation"):
                    flash("Passwords do not match.", "error")
                    return redirect(url_for("staff"))
                if len(f.get("temporary", "")) < 8:
                    flash("Use at least 8 characters.", "error")
                    return redirect(url_for("staff"))
                get_db().execute(
                    """UPDATE employee SET password=%s,auth_version=auth_version+1
                                  WHERE employee_id=%s""",
                    (generate_password_hash(f["temporary"]), target),
                )
                flash("Password reset. Ask the user to change it after signing in.")
            else:
                get_db().execute(
                    """UPDATE employee SET enabled=%s,auth_version=auth_version+1
                                  WHERE employee_id=%s""",
                    (f["action"] == "enable", target),
                )
                flash("Account access updated.")
        elif f.get("action") == "role":
            target = f.get("employee_id", type=int)
            if target and target != session["employee_id"]:
                get_db().execute(
                    "UPDATE employee SET is_admin=%s WHERE employee_id=%s",
                    (f.get("role") == "admin", target),
                )
                flash("Role updated.")
        else:
            name, username = f["name"].strip(), f["username"].strip()
            if not name or not username or len(f["password"]) < 8:
                flash(
                    "Enter a name, username and at least 8 password characters.",
                    "error",
                )
            elif query(
                "SELECT 1 FROM employee WHERE lower(username)=lower(%s)", (username,)
            ):
                flash("Username already taken.", "error")
            else:
                try:
                    get_db().execute(
                        """INSERT INTO employee (name,username,password,is_admin)
                        VALUES (%s,%s,%s,%s)""",
                        (
                            name,
                            username,
                            generate_password_hash(f["password"]),
                            f.get("role") == "admin",
                        ),
                    )
                    flash("Account created.")
                except (psycopg.IntegrityError, psycopg.DataError):
                    flash("Check the username and field lengths.", "error")
        return redirect(url_for("staff"))
    return render_template(
        "index.html",
        staff=query(
            "SELECT employee_id,name,username,is_admin,enabled FROM employee ORDER BY employee_id"
        ),
    )


@app.route("/password", methods=["GET", "POST"])
def password():
    if request.method == "POST":
        f = request.form
        user_id = session["employee_id"]
        old = query("SELECT password FROM employee WHERE employee_id=%s", (user_id,))[
            0
        ]["password"]
        if not check_password_hash(old, f["current"]):
            flash("Current password is incorrect.", "error")
        elif len(f["new"]) < 8 or f["new"] == f["current"]:
            flash("Choose a different password with at least 8 characters.", "error")
        elif f["new"] != f["confirm"]:
            flash("New passwords do not match.", "error")
        else:
            updated = (
                get_db()
                .execute(
                    """UPDATE employee SET password=%s,
                auth_version=auth_version+1 WHERE employee_id=%s AND password=%s""",
                    (generate_password_hash(f["new"]), user_id, old),
                )
                .rowcount
            )
            session.clear()
            flash(
                "Password changed. Sign in again."
                if updated
                else "Please sign in again."
            )
            return redirect(url_for("login"))
        return redirect(url_for("password"))
    return render_template("index.html")


if __name__ == "__main__":
    app.run()
