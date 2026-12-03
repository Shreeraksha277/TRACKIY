import csv

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    make_response
)

from flask_sqlalchemy import SQLAlchemy

from flask_login import (
    LoginManager,
    UserMixin,
    login_user,
    logout_user,
    login_required,
    current_user
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm, cm
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, KeepTogether
)
from reportlab.graphics.shapes import Drawing, Rect, String, Wedge, Circle
from reportlab.graphics import renderPDF
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.charts.barcharts import VerticalBarChart

from io import BytesIO
import datetime
import math


# =========================
# FLASK APP
# =========================

app = Flask(__name__)

app.config['SECRET_KEY'] = 'secret123'

app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///database.db'


db = SQLAlchemy(app)


# =========================
# LOGIN MANAGER
# =========================

login_manager = LoginManager()

login_manager.init_app(app)

login_manager.login_view = 'login'


@login_manager.user_loader
def load_user(user_id):

    return User.query.get(int(user_id))


# =========================
# DATABASE TABLES
# =========================

class User(UserMixin, db.Model):

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    name = db.Column(
        db.String(100)
    )

    email = db.Column(
        db.String(100),
        unique=True
    )

    password = db.Column(
        db.String(200)
    )


class Transaction(db.Model):

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    title = db.Column(
        db.String(100)
    )

    amount = db.Column(
        db.Float
    )

    category = db.Column(
        db.String(50)
    )

    type = db.Column(
        db.String(20)
    )

    date = db.Column(
        db.String(50)
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey('user.id')
    )


# =========================
# HOME PAGE
# =========================

@app.route('/')
def home():

    return render_template('home.html')


# =========================
# SIGNUP PAGE
# =========================

@app.route('/signup', methods=['GET', 'POST'])
def signup():

    if request.method == 'POST':

        name = request.form['name']

        email = request.form['email']

        password = generate_password_hash(
            request.form['password']
        )

        existing_user = User.query.filter_by(
            email=email
        ).first()

        if existing_user:

            flash(
                'Email already exists!',
                'danger'
            )

            return redirect(
                url_for('signup')
            )

        new_user = User(

            name=name,

            email=email,

            password=password

        )

        db.session.add(new_user)

        db.session.commit()

        flash(
            'Account created successfully!',
            'success'
        )

        return redirect(
            url_for('login')
        )

    return render_template('signup.html')


# =========================
# LOGIN PAGE
# =========================

@app.route('/login', methods=['GET', 'POST'])
def login():

    if request.method == 'POST':

        email = request.form['email']

        password = request.form['password']

        user = User.query.filter_by(
            email=email
        ).first()

        if user and check_password_hash(
            user.password,
            password
        ):

            login_user(user)

            flash(
                'Login successful!',
                'success'
            )

            return redirect(
                url_for('dashboard')
            )

        else:

            flash(
                'Invalid email or password!',
                'danger'
            )

    return render_template('login.html')


# =========================
# DASHBOARD
# =========================

@app.route('/dashboard')
@login_required
def dashboard():

    search = request.args.get(
        'search',
        ''
    )

    selected_date = request.args.get(
        'date',
        ''
    )

    filter_type = request.args.get(
        'type',
        'All'
    )

    page = request.args.get(
        'page',
        1,
        type=int
    )

    # =========================
    # BASE QUERY
    # =========================

    transactions_query = Transaction.query.filter(
        Transaction.user_id == current_user.id,
        Transaction.title.contains(search)
    )

    # =========================
    # DATE FILTER
    # =========================

    if selected_date != '':

        transactions_query = transactions_query.filter(
            Transaction.date == selected_date
        )

    # =========================
    # TYPE FILTER
    # =========================

    if filter_type != 'All':

        transactions_query = transactions_query.filter(
            Transaction.type == filter_type
        )

    # =========================
    # ALL TRANSACTIONS
    # =========================

    all_transactions = transactions_query.order_by(
        Transaction.id.desc()
    ).all()

    # =========================
    # PAGINATION
    # =========================

    transactions = transactions_query.order_by(
        Transaction.id.desc()
    ).paginate(
        page=page,
        per_page=5
    )

    # =========================
    # TOTALS
    # =========================

    total_income = 0

    total_expense = 0

    for transaction in all_transactions:

        if transaction.type == 'Income':

            total_income += float(
                transaction.amount
            )

        else:

            total_expense += float(
                transaction.amount
            )

    total_balance = (
        total_income - total_expense
    )

    # =========================
    # EXTRA STATISTICS
    # =========================

    total_transactions = len(
        all_transactions
    )

    highest_expense = 0

    highest_income = 0

    for transaction in all_transactions:

        if transaction.type == 'Expense':

            if float(transaction.amount) > highest_expense:

                highest_expense = float(
                    transaction.amount
                )

        else:

            if float(transaction.amount) > highest_income:

                highest_income = float(
                    transaction.amount
                )

    # =========================
    # EXPENSE WARNING
    # =========================

    expense_limit = 10000

    warning_message = None

    if total_expense > expense_limit:

        warning_message = (
            f"Warning! Your expenses exceeded ₹{expense_limit}"
        )

    # =========================
    # MONTHLY GRAPH DATA
    # =========================

    monthly_labels = []

    monthly_amounts = []

    for transaction in all_transactions:

        month = transaction.date[:7]

        if month not in monthly_labels:

            monthly_labels.append(month)

            monthly_amounts.append(0)

        index = monthly_labels.index(month)

        if transaction.type == 'Expense':

            monthly_amounts[index] += float(
                transaction.amount
            )

    # =========================
    # CATEGORY GRAPH DATA
    # =========================

    category_data = {}

    for transaction in all_transactions:

        if transaction.type == 'Expense':

            category = transaction.category

            if category not in category_data:

                category_data[category] = 0

            category_data[category] += float(
                transaction.amount
            )

    category_labels = list(
        category_data.keys()
    )

    category_amounts = list(
        category_data.values()
    )

    return render_template(

        'dashboard.html',

        transactions=transactions,

        total_income=total_income,

        total_expense=total_expense,

        total_balance=total_balance,

        monthly_labels=monthly_labels,

        monthly_amounts=monthly_amounts,

        category_labels=category_labels,

        category_amounts=category_amounts,

        filter_type=filter_type,

        selected_date=selected_date,

        total_transactions=total_transactions,

        warning_message=warning_message,

        highest_expense=highest_expense,

        highest_income=highest_income

    )


# =========================
# ADD TRANSACTION
# =========================

@app.route(
    '/add_transaction',
    methods=['GET', 'POST']
)
@login_required
def add_transaction():

    if request.method == 'POST':

        transaction = Transaction(

            title=request.form['title'],

            amount=request.form['amount'],

            category=request.form['category'],

            type=request.form['type'],

            date=request.form['date'],

            user_id=current_user.id

        )

        db.session.add(transaction)

        db.session.commit()

        flash(
            'Transaction added successfully!',
            'success'
        )

        return redirect(
            url_for('dashboard')
        )

    return render_template(
        'add_transaction.html'
    )


# =========================
# DELETE TRANSACTION
# =========================

@app.route('/delete_transaction/<int:id>')
@login_required
def delete_transaction(id):

    transaction = Transaction.query.get_or_404(id)

    if transaction.user_id != current_user.id:

        return "Unauthorized Access"

    db.session.delete(transaction)

    db.session.commit()

    flash(
        'Transaction deleted successfully!',
        'danger'
    )

    return redirect(
        url_for('dashboard')
    )


# =========================
# EDIT TRANSACTION
# =========================

@app.route(
    '/edit_transaction/<int:id>',
    methods=['GET', 'POST']
)
@login_required
def edit_transaction(id):

    transaction = Transaction.query.get_or_404(id)

    if transaction.user_id != current_user.id:

        return "Unauthorized Access"

    if request.method == 'POST':

        transaction.title = request.form['title']

        transaction.amount = request.form['amount']

        transaction.category = request.form['category']

        transaction.type = request.form['type']

        transaction.date = request.form['date']

        db.session.commit()

        flash(
            'Transaction updated successfully!',
            'success'
        )

        return redirect(
            url_for('dashboard')
        )

    return render_template(

        'edit_transaction.html',

        transaction=transaction

    )


# =========================
# CSV DOWNLOAD
# =========================

@app.route('/download_csv')
@login_required
def download_csv():

    transactions = Transaction.query.filter_by(
        user_id=current_user.id
    ).all()

    output = BytesIO()

    data = "Title,Category,Type,Amount,Date\n"

    for transaction in transactions:

        formatted_date = transaction.date.replace(
            '-',
            '/'
        )

        data += (

            f"{transaction.title},"
            f"{transaction.category},"
            f"{transaction.type},"
            f"{transaction.amount},"
            f"{formatted_date}\n"

        )

    output.write(
        data.encode('utf-8')
    )

    output.seek(0)

    response = make_response(
        output.getvalue()
    )

    response.headers[
        "Content-Disposition"
    ] = (
        "attachment; filename=transactions.csv"
    )

    response.headers[
        "Content-type"
    ] = "text/csv"

    return response


# =========================
# PDF DOWNLOAD — PREMIUM
# =========================

# ── Colour palette ──────────────────────────────
_C_BG       = colors.HexColor('#0a0a14')
_C_SURFACE  = colors.HexColor('#111122')
_C_ACCENT   = colors.HexColor('#6366f1')
_C_ACCENT2  = colors.HexColor('#8b5cf6')
_C_CYAN     = colors.HexColor('#06b6d4')
_C_GREEN    = colors.HexColor('#10d9a0')
_C_RED      = colors.HexColor('#f43f5e')
_C_AMBER    = colors.HexColor('#f59e0b')
_C_WHITE    = colors.HexColor('#f0f0ff')
_C_MUTED    = colors.HexColor('#6b7280')
_C_BORDER   = colors.HexColor('#1e1e38')
_C_ROW_ALT  = colors.HexColor('#0f0f22')


def _fmt(amount):
    """Format rupee amount."""
    return f"\u20b9 {amount:,.2f}"


def _build_header(c, width, height, user_name):
    """Draw premium header on each page."""
    # Dark header band
    c.setFillColor(_C_BG)
    c.rect(0, height - 72*mm, width, 72*mm, fill=1, stroke=0)

    # Accent gradient bar (simulated with two rects)
    c.setFillColor(_C_ACCENT)
    c.rect(0, height - 2.5*mm, width * 0.55, 2.5*mm, fill=1, stroke=0)
    c.setFillColor(_C_CYAN)
    c.rect(width * 0.55, height - 2.5*mm, width * 0.45, 2.5*mm, fill=1, stroke=0)

    # Logo mark — small square with T
    lx, ly = 15*mm, height - 50*mm
    c.setFillColor(_C_ACCENT)
    c.roundRect(lx, ly, 10*mm, 10*mm, 2*mm, fill=1, stroke=0)
    c.setFillColor(_C_WHITE)
    c.setFont("Helvetica-Bold", 9)
    c.drawCentredString(lx + 5*mm, ly + 3.2*mm, "T")

    # Brand name
    c.setFont("Helvetica-Bold", 18)
    c.setFillColor(_C_WHITE)
    c.drawString(lx + 13*mm, ly + 2.8*mm, "TRACKIFY")

    # Tagline
    c.setFont("Helvetica", 7)
    c.setFillColor(_C_MUTED)
    c.drawString(lx + 13*mm, ly - 3*mm, "Financial Intelligence Report")

    # Right: report meta
    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(_C_MUTED)
    date_str = datetime.date.today().strftime("%B %d, %Y")
    c.drawRightString(width - 15*mm, height - 22*mm, f"Generated: {date_str}")
    c.setFillColor(_C_WHITE)
    c.setFont("Helvetica", 9)
    c.drawRightString(width - 15*mm, height - 29*mm, f"Prepared for: {user_name}")

    # Separator line
    c.setStrokeColor(_C_BORDER)
    c.setLineWidth(0.5)
    c.line(15*mm, height - 73*mm, width - 15*mm, height - 73*mm)


def _build_summary_cards(c, width, top_y, total_income, total_expense, balance, total_tx):
    """Draw 4 summary stat cards in a row."""
    cards = [
        ("Total Balance", _fmt(balance),       _C_ACCENT,  "Net Position"),
        ("Total Income",  _fmt(total_income),  _C_GREEN,   f"{total_tx} Transactions"),
        ("Total Expense", _fmt(total_expense), _C_RED,     "All categories"),
        ("Savings Rate",  f"{(balance/total_income*100):.1f}%" if total_income else "N/A",
                                               _C_CYAN,    "Of total income"),
    ]

    card_w  = (width - 30*mm - 3 * 4*mm) / 4
    card_h  = 28*mm
    gap     = 4*mm
    cx      = 15*mm

    for label, value, accent_col, sub in cards:
        cy = top_y - card_h

        # Card background
        c.setFillColor(_C_SURFACE)
        c.roundRect(cx, cy, card_w, card_h, 2*mm, fill=1, stroke=0)

        # Left accent bar
        c.setFillColor(accent_col)
        c.roundRect(cx, cy, 1.5*mm, card_h, 0.5*mm, fill=1, stroke=0)

        # Label
        c.setFont("Helvetica", 7)
        c.setFillColor(_C_MUTED)
        c.drawString(cx + 4*mm, cy + card_h - 7*mm, label.upper())

        # Value
        c.setFont("Helvetica-Bold", 12)
        c.setFillColor(_C_WHITE)
        c.drawString(cx + 4*mm, cy + card_h - 17*mm, value)

        # Sub
        c.setFont("Helvetica", 6.5)
        c.setFillColor(_C_MUTED)
        c.drawString(cx + 4*mm, cy + 4*mm, sub)

        cx += card_w + gap

    return top_y - card_h - 8*mm


def _build_pie_chart(total_income, total_expense):
    """Return a ReportLab Drawing with a styled pie chart."""
    d = Drawing(110*mm, 65*mm)

    # Background
    bg = Rect(0, 0, 110*mm, 65*mm, fillColor=_C_SURFACE, strokeColor=None)
    d.add(bg)

    pie = Pie()
    pie.x           = 10*mm
    pie.y           = 8*mm
    pie.width       = 45*mm
    pie.height      = 45*mm
    pie.data        = [max(total_income, 0.01), max(total_expense, 0.01)]
    pie.labels      = ['', '']
    pie.slices[0].fillColor    = _C_GREEN
    pie.slices[1].fillColor    = _C_RED
    pie.slices[0].strokeColor  = _C_SURFACE
    pie.slices[1].strokeColor  = _C_SURFACE
    pie.slices[0].strokeWidth  = 1.5
    pie.slices[1].strokeWidth  = 1.5
    pie.slices[0].popout       = 0
    pie.slices[1].popout       = 3
    d.add(pie)

    # Legend
    lx, ly = 68*mm, 48*mm
    d.add(Rect(lx, ly, 4*mm, 4*mm, fillColor=_C_GREEN, strokeColor=None))
    d.add(String(lx + 6*mm, ly + 0.5*mm, "Income",  fontName="Helvetica", fontSize=7, fillColor=_C_WHITE))
    d.add(Rect(lx, ly - 7*mm, 4*mm, 4*mm, fillColor=_C_RED, strokeColor=None))
    d.add(String(lx + 6*mm, ly - 6.5*mm, "Expense", fontName="Helvetica", fontSize=7, fillColor=_C_WHITE))

    # Chart title
    d.add(String(4*mm, 60*mm, "Income vs Expense", fontName="Helvetica-Bold", fontSize=8, fillColor=_C_WHITE))

    return d


def _build_bar_chart(category_data):
    """Return a Drawing with a bar chart of top categories."""
    d = Drawing(110*mm, 65*mm)
    bg = Rect(0, 0, 110*mm, 65*mm, fillColor=_C_SURFACE, strokeColor=None)
    d.add(bg)

    if not category_data:
        d.add(String(20*mm, 30*mm, "No expense data", fontName="Helvetica", fontSize=8, fillColor=_C_MUTED))
        return d

    top = sorted(category_data.items(), key=lambda x: x[1], reverse=True)[:5]
    labels = [k[:10] for k, _ in top]
    values = [v for _, v in top]

    bc = VerticalBarChart()
    bc.x            = 12*mm
    bc.y            = 12*mm
    bc.width        = 90*mm
    bc.height       = 42*mm
    bc.data         = [values]
    bc.categoryAxis.categoryNames = labels
    bc.categoryAxis.labels.fontSize  = 6
    bc.categoryAxis.labels.fillColor = _C_MUTED
    bc.categoryAxis.labels.angle     = 15
    bc.valueAxis.labels.fontSize     = 6
    bc.valueAxis.labels.fillColor    = _C_MUTED
    bc.valueAxis.strokeColor         = _C_BORDER
    bc.categoryAxis.strokeColor      = _C_BORDER
    bc.bars[0].fillColor             = _C_ACCENT
    bc.bars[0].strokeColor           = None
    bc.valueAxis.gridStrokeColor     = _C_BORDER
    bc.valueAxis.gridStrokeDashArray = [1, 2]

    d.add(bc)
    d.add(String(4*mm, 60*mm, "Top Expense Categories", fontName="Helvetica-Bold", fontSize=8, fillColor=_C_WHITE))
    return d


@app.route('/download_report')
@login_required
def download_report():

    transactions = Transaction.query.filter_by(
        user_id=current_user.id
    ).order_by(Transaction.date.desc()).all()

    # Compute stats
    total_income  = 0.0
    total_expense = 0.0
    category_data = {}

    for tx in transactions:
        amt = float(tx.amount)
        if tx.type == "Income":
            total_income += amt
        else:
            total_expense += amt
            category_data[tx.category] = category_data.get(tx.category, 0) + amt

    balance  = total_income - total_expense
    total_tx = len(transactions)

    # ── Build PDF ──────────────────────────────────────
    buffer = BytesIO()
    page_w, page_h = A4

    c = canvas.Canvas(buffer, pagesize=A4)
    c.setTitle("TRACKIFY Financial Report")

    # ─ Page 1 ─────────────────────────────────────────
    c.setFillColor(_C_BG)
    c.rect(0, 0, page_w, page_h, fill=1, stroke=0)

    _build_header(c, page_w, page_h, current_user.name)

    # Section: Financial Summary
    y = page_h - 80*mm
    c.setFont("Helvetica-Bold", 10)
    c.setFillColor(_C_WHITE)
    c.drawString(15*mm, y, "FINANCIAL SUMMARY")
    c.setFillColor(_C_ACCENT)
    c.rect(15*mm, y - 1.5*mm, 30*mm, 0.5*mm, fill=1, stroke=0)
    y -= 8*mm

    y = _build_summary_cards(c, page_w, y, total_income, total_expense, balance, total_tx)

    # Section: Charts
    y -= 4*mm
    c.setFont("Helvetica-Bold", 10)
    c.setFillColor(_C_WHITE)
    c.drawString(15*mm, y, "ANALYTICS OVERVIEW")
    c.setFillColor(_C_ACCENT)
    c.rect(15*mm, y - 1.5*mm, 33*mm, 0.5*mm, fill=1, stroke=0)
    y -= 6*mm

    pie_d = _build_pie_chart(total_income, total_expense)
    bar_d = _build_bar_chart(category_data)
    chart_h = 65*mm
    renderPDF.draw(pie_d, c, 15*mm, y - chart_h)
    renderPDF.draw(bar_d, c, page_w/2 + 2*mm, y - chart_h)
    y -= chart_h + 10*mm

    # Section: Transaction Table header
    c.setFont("Helvetica-Bold", 10)
    c.setFillColor(_C_WHITE)
    c.drawString(15*mm, y, "TRANSACTION HISTORY")
    c.setFillColor(_C_ACCENT)
    c.rect(15*mm, y - 1.5*mm, 42*mm, 0.5*mm, fill=1, stroke=0)
    y -= 8*mm

    # Table header row
    cols     = [55*mm, 35*mm, 22*mm, 28*mm, 35*mm]
    headers  = ["Title", "Category", "Type", "Date", "Amount"]
    col_x    = 15*mm
    row_h    = 7*mm

    # Header bg
    c.setFillColor(_C_ACCENT)
    c.rect(15*mm, y - row_h, sum(cols), row_h, fill=1, stroke=0)
    c.setFillColor(_C_WHITE)
    c.setFont("Helvetica-Bold", 7.5)
    cx = col_x
    for i, h in enumerate(headers):
        c.drawString(cx + 2*mm, y - row_h + 2.2*mm, h)
        cx += cols[i]
    y -= row_h

    # Data rows
    for idx, tx in enumerate(transactions):
        if y < 20*mm:
            # Footer
            c.setFont("Helvetica", 7)
            c.setFillColor(_C_MUTED)
            c.drawCentredString(page_w/2, 10*mm, "TRACKIFY · Confidential Financial Report")
            c.showPage()
            # New page bg
            c.setFillColor(_C_BG)
            c.rect(0, 0, page_w, page_h, fill=1, stroke=0)
            _build_header(c, page_w, page_h, current_user.name)
            y = page_h - 80*mm
            # Reprint header row
            c.setFillColor(_C_ACCENT)
            c.rect(15*mm, y - row_h, sum(cols), row_h, fill=1, stroke=0)
            c.setFillColor(_C_WHITE)
            c.setFont("Helvetica-Bold", 7.5)
            cx = col_x
            for i, h in enumerate(headers):
                c.drawString(cx + 2*mm, y - row_h + 2.2*mm, h)
                cx += cols[i]
            y -= row_h

        # Alternating row bg
        row_bg = _C_ROW_ALT if idx % 2 == 0 else _C_SURFACE
        c.setFillColor(row_bg)
        c.rect(15*mm, y - row_h, sum(cols), row_h, fill=1, stroke=0)

        # Type colour pill
        type_col = _C_GREEN if tx.type == "Income" else _C_RED

        c.setFont("Helvetica", 7.2)
        c.setFillColor(_C_WHITE)

        values = [
            str(tx.title)[:30],
            str(tx.category)[:18],
            "",                   # type pill handled separately
            str(tx.date),
            f"{'+ ' if tx.type=='Income' else '- '}{_fmt(float(tx.amount))}",
        ]

        cx = col_x
        for i, val in enumerate(values):
            if i == 2:
                # Coloured pill for type
                pill_x  = cx + 1*mm
                pill_y  = y - row_h + 1.5*mm
                pill_w  = 18*mm
                pill_h  = 4*mm
                c.setFillColor(type_col)
                c.roundRect(pill_x, pill_y, pill_w, pill_h, 1*mm, fill=1, stroke=0)
                c.setFillColor(_C_WHITE)
                c.setFont("Helvetica-Bold", 6.5)
                c.drawCentredString(pill_x + pill_w/2, pill_y + 1.1*mm, tx.type)
                c.setFont("Helvetica", 7.2)
            else:
                # Amount colour
                if i == 4:
                    c.setFillColor(_C_GREEN if tx.type == "Income" else _C_RED)
                else:
                    c.setFillColor(_C_WHITE)
                c.drawString(cx + 2*mm, y - row_h + 2.3*mm, val)
            cx += cols[i]

        # Row bottom border
        c.setStrokeColor(_C_BORDER)
        c.setLineWidth(0.3)
        c.line(15*mm, y - row_h, 15*mm + sum(cols), y - row_h)

        y -= row_h

    # Page footer
    c.setFont("Helvetica", 7)
    c.setFillColor(_C_MUTED)
    c.drawCentredString(page_w/2, 10*mm, "TRACKIFY · Confidential Financial Report · " + datetime.date.today().strftime("%Y"))

    c.save()
    buffer.seek(0)

    response = make_response(buffer.getvalue())
    response.headers['Content-Type']        = 'application/pdf'
    response.headers['Content-Disposition'] = 'attachment; filename=trackify_report.pdf'
    return response


# =========================
# PROFILE PAGE
# =========================

@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():

    if request.method == 'POST':

        new_password = request.form['password']

        current_user.password = generate_password_hash(
            new_password
        )

        db.session.commit()

        flash(
            'Password updated successfully!',
            'success'
        )

        return redirect(
            url_for('profile')
        )

    return render_template(
        'profile.html'
    )


# =========================
# LOGOUT
# =========================

@app.route('/logout')
@login_required
def logout():

    logout_user()

    flash(
        'Logged out successfully!',
        'warning'
    )

    return redirect(
        url_for('home')
    )


# =========================
# RUN WEBSITE
# =========================

if __name__ == "__main__":

    with app.app_context():

        db.create_all()

    app.run(debug=True)