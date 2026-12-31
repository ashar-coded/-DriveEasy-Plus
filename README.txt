DriveEasy Plus | Local setup

Use Python 3.11 or 3.12 and a running PostgreSQL server on localhost:5432.
From the extracted folder in a terminal run
    python -m pip install -r requirements.txt
    python app.py
Set DB_PASSWORD in your environment before starting app.py. Open http://127.0.0.1:5000/
Connection defaults are postgres and car_rental_system. DB_NAME and DB_PASSWORD
can be set in the environment. Do not publish credentials or real customer data.

Existing project
Back up your existing database before the first run. Do not run schema.sql on it.
Startup adds columns to car, rental and employee. Use the original login.
If no administrator exists, username admin is promoted, or the lowest employee ID
if that username is missing. Review Staff after startup. Existing employees keep
their passwords. The app needs permission to alter the existing tables.

Fresh demo only
Create an empty database named car_rental_system (or set DB_NAME to another empty
database). Execute schema.sql once in its pgAdmin Query Tool before running app.py.
First run of app.py seeds four vehicles and the admin account. For a fresh installation
only, use admin / admin123 and immediately change the password via the menu.
Use this app locally. Do not expose the demo server on the internet.

Controls
Cars > Add cars requires one unique registration per vehicle, separated by commas.
One optional JPG, PNG or WebP applies to the batch. Edit to replace individual
photos. Limit the entire request to under 8 MB and photos to 20 megapixels.
Remove/Restore changes fleet quantity. Maintenance/End service changes availability.
Edit > Delete permanently removes unused records. Linked rental records are protected.
Employees can see the dashboard, fleet and payments, edit customers and handle rentals.
Admins also manage cars, categories, staff and deletion. Both roles can change
their own passwords. Changing a password signs the user out.
Billing uses elapsed calendar days, minimum one day. Late returns add Rs 500
per overdue day. Adjust LATE_FEE_PER_DAY in features.py before running if needed.
Payments and History include PDFs. Previously completed rentals keep their paid
amounts without retroactive fees. Existing invoice names and plates are captured
on upgrade. New ones are captured on return. Use English or Roman Urdu for PDF
names because the built-in PDF font has limited character coverage.
Revenue charts show the six most recent months with payments and all paid years.

Recording with sample data
Stop any running copy of the app. Run python demo.py instead of python app.py.
This creates and reuses a separate local database named driveeasy_recording.
It needs the local postgres account and permission to create a database.
For a new demo sign in as admin with admin123. Change the password off camera.
The demo includes 9 cars, sample payments and an overdue rental. Changes persist.
Use only fictional data while recording. The customer list masks phone and CNIC,
but Edit displays values. Stop with Ctrl+C. Run python app.py for normal data.
No existing customer records are replaced by the new examples.

Cars
The four counts cover all active fleet entries. Removed vehicles remain searchable.
Enter unique registration numbers separated by commas. Quantity is automatic.
Uploaded photos take precedence over the ten local sample model photos.
For photo sources and licenses see static/models/credits.txt.

Reports
History uses return date. Payments uses payment date. Both ranges are inclusive.
CSV files open in Excel and include the selected date range and filters.
Admin > Staff can reset other users' passwords and disable or enable their access.
A reset or a change to account access signs out the affected user.
