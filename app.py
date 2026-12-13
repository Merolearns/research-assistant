"""Research Assistant: Flask web app."""

import os
import re
import secrets
from functools import wraps

from flask import (
    Flask,
    Response,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from markupsafe import Markup, escape

import engine
import sources
from store import Store

DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "demo1234"
DEMO_QUESTIONS = [
    "How does retrieval-augmented generation reduce hallucination in large language models?",
    "What causes overfitting in deep learning and how can it be prevented?",
]
EXAMPLE_QUESTIONS = DEMO_QUESTIONS + [
    "How do vector databases search embeddings?",
    "Why do recommender systems struggle with new users?",
    "What is TF-IDF used for in information retrieval?",
]
TYPE_LABELS = {"wikipedia": "Wikipedia", "arxiv": "arXiv", "corpus": "Offline corpus"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("RESEARCH_SECRET_KEY", "dev-only-change-me"),
        DB_PATH=os.environ.get("RESEARCH_DB", "research.db"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SOURCE_FETCH=sources.fetch_url,
    )
    app.config.update(config or {})
    store = Store(app.config["DB_PATH"])
    app.extensions["store"] = store
    seed_demo(store)

    @app.context_processor
    def helpers():
        return {
            "csrf_token": csrf_token,
            "type_label": lambda t: TYPE_LABELS.get(t, t),
            "cite": cite_chips,
            "user": g.get("user"),
        }

    @app.before_request
    def load_user_and_check_csrf():
        uid = session.get("user_id")
        g.user = store.get_user(uid) if uid else None
        if request.method == "POST":
            sent = request.form.get("csrf_token", "")
            if not sent or not secrets.compare_digest(
                sent, session.get("csrf_token", "")
            ):
                abort(400, "Invalid or missing CSRF token.")

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.route("/signup", methods=["GET", "POST"])
    def signup():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            if not EMAIL_RE.match(email):
                flash("Enter a valid email address.", "error")
            elif len(password) < 8:
                flash("Password must be at least 8 characters.", "error")
            else:
                uid = store.create_user(email, password)
                if uid:
                    return start_session(uid)
                flash("An account with that email already exists.", "error")
        return render_template("auth.html", mode="signup")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            uid = store.authenticate(
                request.form.get("email", "").strip(), request.form.get("password", "")
            )
            if uid:
                return start_session(uid)
            flash("Email or password is incorrect.", "error")
        return render_template("auth.html", mode="login")

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/")
    @login_required
    def dashboard():
        stats = store.stats(g.user["id"])
        return render_template(
            "dashboard.html",
            stats=stats,
            recent=store.list_reports(g.user["id"], limit=5),
            chart=source_mix_svg(stats["mix"]),
            examples=EXAMPLE_QUESTIONS,
        )

    @app.route("/research", methods=["GET", "POST"])
    @login_required
    def research():
        question = (request.values.get("q") or "").strip()
        if request.method == "POST":
            if not 5 <= len(question) <= 300:
                flash("Questions need to be between 5 and 300 characters.", "error")
            else:
                use_web = request.form.get("web") == "on"
                found, status = sources.gather(
                    question, use_web, app.config["SOURCE_FETCH"]
                )
                report = engine.synthesize(question, found)
                report["status"] = status
                rid = store.save_report(g.user["id"], report)
                return redirect(url_for("view_report", report_id=rid))
        return render_template(
            "research.html", question=question, examples=EXAMPLE_QUESTIONS
        )

    @app.get("/reports")
    @login_required
    def history():
        return render_template("history.html", reports=store.list_reports(g.user["id"]))

    @app.get("/reports/<int:report_id>")
    @login_required
    def view_report(report_id):
        return render_template("report.html", report=own_report(report_id))

    @app.get("/reports/<int:report_id>.md")
    @login_required
    def export_report(report_id):
        report = own_report(report_id)
        body = engine.to_markdown(report, report["created_at"])
        return Response(
            body,
            mimetype="text/markdown",
            headers={
                "Content-Disposition": f'attachment; filename="research-report-{report_id}.md"'
            },
        )

    @app.post("/reports/<int:report_id>/delete")
    @login_required
    def delete_report(report_id):
        if not store.delete_report(g.user["id"], report_id):
            abort(404)
        flash("Report deleted.", "info")
        return redirect(url_for("history"))

    def own_report(report_id):
        report = store.get_report(g.user["id"], report_id)
        if not report:
            abort(404)  # also covers other users' reports
        return report

    return app


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not g.user:
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapper


def start_session(uid):
    session.clear()
    session["user_id"] = uid
    return redirect(url_for("dashboard"))


def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


def cite_chips(numbers):
    return Markup("").join(
        Markup('<a class="cite" href="#src-{0}">{0}</a>').format(int(n))
        for n in numbers
    )


def source_mix_svg(mix):
    """Horizontal bar chart of source types, drawn server-side as inline SVG."""
    rows = [
        (TYPE_LABELS.get(t, t), n, t)
        for t, n in sorted(mix.items(), key=lambda kv: -kv[1])
    ]
    if not rows:
        return Markup(
            '<p class="muted">No sources yet. Run a research question to see the mix.</p>'
        )
    top = max(n for _, n, _ in rows)
    bar_h, gap, label_w, width = 22, 14, 120, 420
    height = len(rows) * (bar_h + gap)
    parts = [
        f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="Sources by type">'
    ]
    for i, (label, n, kind) in enumerate(rows):
        y = i * (bar_h + gap)
        w = max(4, round((width - label_w - 50) * n / top))
        parts.append(
            f'<text x="0" y="{y + 16}" class="chart-label">{escape(label)}</text>'
            f'<rect x="{label_w}" y="{y}" width="{w}" height="{bar_h}" rx="4" '
            f'class="bar bar-{escape(kind)}"/>'
            f'<text x="{label_w + w + 8}" y="{y + 16}" class="chart-value">{n}</text>'
        )
    parts.append("</svg>")
    return Markup("".join(parts))


def seed_demo(store):
    """Create the demo account with two offline reports, once."""
    if store.user_id_for(DEMO_EMAIL):
        return
    uid = store.create_user(DEMO_EMAIL, DEMO_PASSWORD)
    if not uid:
        return  # another worker seeded it first
    for q in DEMO_QUESTIONS:
        found, status = sources.gather(q, use_web=False)
        report = engine.synthesize(q, found)
        report["status"] = status
        store.save_report(uid, report)


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=int(os.environ.get("PORT", 5007)))
