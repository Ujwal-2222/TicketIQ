# TicketIQ

TicketIQ is a Flask and MySQL service desk for internal IT teams. Employees can check for a previous fix before submitting an issue. If they need help, TicketIQ suggests a department and priority, then routes the ticket to an available engineer based on workload.

## A ticket from start to finish

1. An employee reports that the office Wi-Fi drops during client calls. **Check similar tickets** searches their own recent reports. They can read a previous resolution or continue with a new issue.
2. **Suggest department and priority** fills two editable fields. The employee reviews both before submitting.
3. TicketIQ selects an active engineer in that department with the fewest active tickets. Open, assigned, in-progress and reopened tickets count toward workload. The lowest user ID breaks ties. If nobody qualifies, the ticket stays open for an administrator.
4. The assigned engineer starts work and records a resolution. The employee can rate it from 1 to 5, close the ticket or reopen it if the problem returns. The history preserves earlier resolutions and feedback.
5. Administrators can reassign work and filter analytics by department and ticket creation date. Resolution time and rating averages use the latest resolution for each currently resolved or closed ticket and skip missing values.

## Architecture

![The browser calls Flask, which checks access and routes requests to ticket, analytics and language processing functions. MySQL stores records and local files hold the models.](docs/architecture.png)

The HTML, CSS and JavaScript interface calls a JSON API using a Flask session cookie. Werkzeug hashes passwords. Authorization checks the current account and role, while ticket handlers check ownership or assignment. Flask-SQLAlchemy connects to MySQL through PyMySQL.

## Run locally on Windows

Use Git, Python 3.14, MySQL 8 and PowerShell. Run the commands from the project root after cloning.

~~~powershell
git clone https://github.com/Ujwal-2222/TicketIQ.git
Set-Location TicketIQ
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
~~~

### 1. Initialize MySQL

On a fresh local instance, open MySQL Workbench and run `database/schema.sql`. Select `ticketiq_db` and run `database/seed.sql` once. Confirm that the department list matches the model labels. Use a dedicated local application account with SELECT, INSERT, UPDATE and DELETE privileges on `ticketiq_db.*`.

### 2. Configure the application

Check the environment variable names in `config.py`. Create a private `.env` in the project root using this example as a starting point. Replace both placeholders and adjust the account name as needed.

~~~dotenv
DB_HOST=127.0.0.1
DB_PORT=3306
DB_USER=ticketiq_user
DB_PASSWORD=replace_with_local_database_password
DB_NAME=ticketiq_db
SECRET_KEY=replace_with_generated_key
~~~

Generate a session key locally and keep it stable across restarts.

~~~powershell
& $py -c "import secrets; print(secrets.token_hex(32))"
~~~

Keep credentials, the virtual environment and generated model files out of Git.

### 3. Train the classifiers

~~~powershell
& $py ml/train.py
& $py ml/improve_priority.py
~~~

The first command writes both baseline models to `ml/trained_models/`. The second previews a candidate. To install it, run the following commands.

~~~powershell
& $py ml/improve_priority.py --apply
& $py ml/predict.py "VPN disconnects during meetings. Our team is blocked and the deadline is today."
~~~

Applying the candidate backs up the existing priority model. Running `ml/train.py` again restores baseline predictions, so repeat the apply step if needed. Restart Flask after changing models.

### 4. Start the server

~~~powershell
& $py -m flask --app run run --no-reload --port 5003
~~~

Open the [TicketIQ dashboard](http://127.0.0.1:5003/static/ticketiq-staff/index.html) and select **Create an account**. The root URL serves JSON. The [health endpoint](http://127.0.0.1:5003/health) checks whether Flask responds. Use the department list to check database access.

### 5. Try all three roles

Use three separate local demo accounts. Registration creates employees. Keep the first account as an employee. For the other two, register the example addresses below with separate passwords of 15–128 characters. On a private demo database, verify the two accounts belong to you before running these updates in Workbench.

~~~sql
UPDATE ticketiq_db.users
SET role = 'admin'
WHERE email = 'admin-demo@example.com' AND role = 'employee';

UPDATE ticketiq_db.users AS u
JOIN ticketiq_db.departments AS d ON d.department_name = 'Network Support'
SET u.role = 'support_engineer', u.department_id = d.department_id
WHERE u.email = 'network-demo@example.com' AND u.role = 'employee';
~~~

Confirm each update affected one row. Sign out between accounts. Submit a Network Support ticket as the employee, resolve it as the assigned engineer, then return as the employee to rate and close it. Check the admin dashboard for the updated counts.

## Model evaluation

Two scikit-learn logistic regression classifiers use TF-IDF word unigrams and bigrams from the title and description. The baseline uses 252 of 336 synthetic examples for training. The priority candidate adds 336 examples describing business impact, bringing its training set to 588.

| Prediction | Evaluation set | Accuracy | Macro F1 |
|---|---|---:|---:|
| Department, seven classes | 84 synthetic tickets | 94.0% | 0.939 |
| Priority, baseline | Same 84 tickets | 76.2% | 0.680 |
| Priority, candidate | Same 84 tickets | 96.4% | 0.964 |
| Priority, baseline | 24 additional synthetic checks | 70.8% | 0.704 |
| Priority, candidate | Same 24 checks | 91.7% | 0.916 |

The largest change was in low-priority recall. The candidate identified 18 of 21 low-priority tickets, up from 1 of 21. These small, templated datasets measure performance on synthetic examples. Real service desk accuracy remains unknown.

**Similarity search** uses character TF-IDF and cosine similarity across the signed-in user's latest 200 tickets. It returns up to three matches scoring at least 0.30. Active matches scoring at least 0.62 are flagged as possible duplicates. The score measures text overlap. A previous resolution comes from a stored ticket and may need review before reuse.

## Database

![Logical relationships between departments, users, tickets, history, resolutions and incidents](docs/entities.png)

The diagram shows selected fields. A fork marks the many side of a relationship. A ticket can have multiple resolutions after reopening. The incidents table is shown for schema context. See `database/schema.sql` for exact constraints and run [the read-only schema check](docs/verify_schema.sql) in Workbench to inspect the installed database.

Editable Graphviz sources are available for the [architecture](docs/architecture.dot) and [entity relationships](docs/entities.dot).

## API reference

Replace `<id>` with a numeric ticket ID. Use the same session cookie after login.

| Area | Method | Paths |
|---|---|---|
| Service | GET | `/`, `/health`, `/departments` |
| Account | POST | `/register`, `/login`, `/logout` |
| Profile | GET | `/profile` |
| Ticket queries | GET | `/tickets/mine`, `/tickets/<id>`, `/tickets/<id>/history` |
| Creation and suggestions | POST | `/tickets`, `/tickets/suggest`, `/tickets/similar` |
| Edits and transitions | PATCH | `/tickets/<id>`, `/tickets/<id>/status` |
| Workflow | POST | `/tickets/<id>/assign`, `/tickets/<id>/resolve`, `/tickets/<id>/feedback` |
| Engineer queue | GET | `/support/tickets` |
| Administration | GET | `/admin/summary`, `/admin/engineers`, `/admin/analytics` |

## Verification

Run from the project root in PowerShell.

~~~powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -W always::ResourceWarning -m unittest discover -v
~~~

The SQLite tests cover access rules, work allocation, ticket transitions, rollback, privacy, feedback, similarity and analytics. Repeat the three-role walkthrough against MySQL to check integration.

For a local 404 after a code change, run `python -m flask --app run routes` in the activated virtual environment. Restart the server and confirm the browser uses the same port. The launch command disables automatic reload.

This project uses Flask's local development server. Before deployment, review session and CSRF protections, login rate limits, HTTPS and production server configuration.
