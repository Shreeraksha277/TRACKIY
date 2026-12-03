import csv
import io
import os
import secrets
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from flask import (Flask, abort, flash, make_response, redirect, render_template,
                   request, send_from_directory, url_for)
from flask_login import (LoginManager, UserMixin, current_user, login_required,
                         login_user, logout_user)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import UniqueConstraint
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get('SECRET_KEY') or secrets.token_hex(32),
    SQLALCHEMY_DATABASE_URI=os.environ.get('DATABASE_URL', 'sqlite:///' + str(BASE_DIR / 'instance' / 'database.db')),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
    UPLOAD_FOLDER=str(BASE_DIR / 'instance' / 'receipts'),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=os.environ.get('COOKIE_SECURE', '0') == '1',
)
Path(app.config['UPLOAD_FOLDER']).mkdir(parents=True, exist_ok=True)
db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))
    email = db.Column(db.String(100), unique=True)
    password = db.Column(db.String(200))


class Transaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100))
    amount = db.Column(db.Float)
    category = db.Column(db.String(50))
    type = db.Column(db.String(20))
    date = db.Column(db.String(50))
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), index=True)
    description = db.Column(db.Text)
    receipt_filename = db.Column(db.String(255))
    recurring_id = db.Column(db.Integer)


class Budget(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    month = db.Column(db.String(7), nullable=False)
    category = db.Column(db.String(50), nullable=False, default='Overall')
    limit_amount = db.Column(db.Float, nullable=False)
    __table_args__ = (UniqueConstraint('user_id', 'month', 'category', name='uq_budget_user_month_category'),)


class SavingsGoal(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    target_amount = db.Column(db.Float, nullable=False)
    saved_amount = db.Column(db.Float, nullable=False, default=0)
    target_date = db.Column(db.String(10))


class RecurringPayment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    title = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(50), nullable=False)
    type = db.Column(db.String(20), nullable=False, default='Expense')
    frequency = db.Column(db.String(20), nullable=False)
    next_date = db.Column(db.String(10), nullable=False)
    end_date = db.Column(db.String(10))
    active = db.Column(db.Boolean, nullable=False, default=True)


class Notice(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    message = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    read = db.Column(db.Boolean, default=False, nullable=False)
    fingerprint = db.Column(db.String(120), unique=True)


class Preference(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), unique=True, nullable=False)
    theme = db.Column(db.String(10), default='light', nullable=False)
    currency = db.Column(db.String(5), default='INR', nullable=False)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def ensure_schema():
    """Add only nullable metadata columns to legacy SQLite tables; existing rows remain intact."""
    db.create_all()
    if db.engine.dialect.name == 'sqlite':
        with db.engine.begin() as conn:
            existing = {row[1] for row in conn.exec_driver_sql('PRAGMA table_info(transaction)').fetchall()}
            for name, sql_type in [('description', 'TEXT'), ('receipt_filename', 'VARCHAR(255)'), ('recurring_id', 'INTEGER')]:
                if name not in existing:
                    conn.exec_driver_sql(f'ALTER TABLE "transaction" ADD COLUMN {name} {sql_type}')


@app.before_request
def initialize_schema():
    if not getattr(app, '_schema_ready', False):
        with app.app_context():
            ensure_schema()
        app._schema_ready = True


def tx_date(tx):
    try:
        return date.fromisoformat(tx.date[:10])
    except (ValueError, TypeError):
        return date.min


def owned_tx(tx_id):
    return Transaction.query.filter_by(id=tx_id, user_id=current_user.id).first_or_404()


def owned(model, item_id):
    return model.query.filter_by(id=item_id, user_id=current_user.id).first_or_404()


def notice(message, fingerprint):
    if not Notice.query.filter_by(fingerprint=fingerprint).first():
        db.session.add(Notice(user_id=current_user.id, message=message, fingerprint=fingerprint))


def current_month():
    return date.today().strftime('%Y-%m')


def month_totals(month, kind=None):
    q = Transaction.query.filter(Transaction.user_id == current_user.id, Transaction.date.startswith(month))
    if kind:
        q = q.filter_by(type=kind)
    return sum(float(t.amount or 0) for t in q.all())


def prepare_recurring():
    """Catch up due schedules once; recurring_id/date lookup makes retries idempotent."""
    today = date.today()
    payments = RecurringPayment.query.filter_by(user_id=current_user.id, active=True).all()
    changed = False
    for item in payments:
        try:
            due = date.fromisoformat(item.next_date)
        except ValueError:
            continue
        while due <= today and (not item.end_date or due.isoformat() <= item.end_date):
            exists = Transaction.query.filter_by(user_id=current_user.id, recurring_id=item.id, date=due.isoformat()).first()
            if not exists:
                db.session.add(Transaction(title=item.title, amount=item.amount, category=item.category,
                                           type=item.type, date=due.isoformat(), user_id=current_user.id,
                                           recurring_id=item.id))
            notice(f"Recurring payment '{item.title}' is due today.", f'recurring:{item.id}:{due.isoformat()}')
            if item.frequency == 'weekly':
                due += timedelta(days=7)
            elif item.frequency == 'monthly':
                year, month = due.year + (due.month == 12), (due.month % 12) + 1
                due = date(year, month, min(due.day, 28))
            else:
                try:
                    due = due.replace(year=due.year + 1)
                except ValueError:
                    due = due.replace(year=due.year + 1, day=28)
            changed = True
        if changed:
            item.next_date = due.isoformat()
    if changed:
        db.session.commit()


@app.context_processor
def shared_context():
    if current_user.is_authenticated:
        unread = Notice.query.filter_by(user_id=current_user.id, read=False).count()
        pref = Preference.query.filter_by(user_id=current_user.id).first()
        return {'unread_count': unread, 'user_theme': pref.theme if pref else 'light'}
    return {'unread_count': 0, 'user_theme': 'light'}


@app.route('/')
def home():
    return redirect(url_for('dashboard')) if current_user.is_authenticated else render_template('home.html')


@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        name, email, password = (request.form.get(k, '').strip() for k in ('name', 'email', 'password'))
        if len(name) < 2 or '@' not in email or len(password) < 8:
            flash('Enter a name, valid email, and password with at least 8 characters.', 'danger')
        elif User.query.filter_by(email=email.lower()).first():
            flash('An account with that email already exists.', 'danger')
        else:
            user = User(name=name[:100], email=email.lower(), password=generate_password_hash(password))
            db.session.add(user); db.session.flush()
            db.session.add(Preference(user_id=user.id)); db.session.commit()
            flash('Account created. You can now sign in.', 'success')
            return redirect(url_for('login'))
    return render_template('signup.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(email=request.form.get('email', '').strip().lower()).first()
        if user and check_password_hash(user.password, request.form.get('password', '')):
            login_user(user)
            return redirect(url_for('dashboard'))
        flash('Invalid email or password.', 'danger')
    return render_template('login.html')


@app.route('/logout', methods=['GET', 'POST'])
@login_required
def logout():
    logout_user()
    return redirect(url_for('home'))


@app.route('/dashboard')
@login_required
def dashboard():
    prepare_recurring()
    all_tx = Transaction.query.filter_by(user_id=current_user.id).all()
    today = date.today(); month = today.strftime('%Y-%m')
    income = sum(float(t.amount or 0) for t in all_tx if t.type == 'Income')
    expense = sum(float(t.amount or 0) for t in all_tx if t.type == 'Expense')
    mi = sum(float(t.amount or 0) for t in all_tx if t.type == 'Income' and t.date.startswith(month))
    me = sum(float(t.amount or 0) for t in all_tx if t.type == 'Expense' and t.date.startswith(month))
    categories = {}
    months = [(today.replace(day=1) - timedelta(days=30*i)).strftime('%Y-%m') for i in reversed(range(6))]
    income_series, expense_series = [], []
    for key in months:
        income_series.append(sum(float(t.amount or 0) for t in all_tx if t.type == 'Income' and t.date.startswith(key)))
        expense_series.append(sum(float(t.amount or 0) for t in all_tx if t.type == 'Expense' and t.date.startswith(key)))
    for t in all_tx:
        if t.type == 'Expense' and t.date.startswith(month): categories[t.category or 'Other'] = categories.get(t.category or 'Other', 0) + float(t.amount or 0)
    budgets = Budget.query.filter_by(user_id=current_user.id, month=month).all()
    for b in budgets:
        spent = sum(float(t.amount or 0) for t in all_tx if t.type == 'Expense' and t.date.startswith(month) and (b.category == 'Overall' or t.category == b.category))
        ratio = spent / b.limit_amount if b.limit_amount else 0
        if ratio >= .8: notice(f"{b.category} budget is at {ratio:.0%}.", f'budget:{b.id}:{month}:{int(ratio >= 1)}')
    db.session.commit()
    return render_template('dashboard.html', page_title='Overview', income=income, expense=expense,
        balance=income-expense, month_income=mi, month_expense=me, month_savings=mi-me,
        transactions=Transaction.query.filter_by(user_id=current_user.id).order_by(Transaction.date.desc(), Transaction.id.desc()).limit(8).all(),
        chart_months=months, income_series=income_series, expense_series=expense_series,
        category_labels=list(categories), category_values=list(categories.values()), budgets=budgets,
        goals=SavingsGoal.query.filter_by(user_id=current_user.id).order_by(SavingsGoal.id.desc()).limit(3).all(),
        upcoming=RecurringPayment.query.filter_by(user_id=current_user.id, active=True).order_by(RecurringPayment.next_date).limit(4).all())


@app.route('/transactions')
@login_required
def transactions():
    q = Transaction.query.filter_by(user_id=current_user.id)
    search = request.args.get('search', '').strip()
    kind = request.args.get('type', '')
    category = request.args.get('category', '')
    start, end = request.args.get('start', ''), request.args.get('end', '')
    if search: q = q.filter(Transaction.title.ilike(f'%{search}%'))
    if kind in ('Income', 'Expense'): q = q.filter_by(type=kind)
    if category: q = q.filter_by(category=category)
    if start: q = q.filter(Transaction.date >= start)
    if end: q = q.filter(Transaction.date <= end)
    sort = request.args.get('sort', 'date')
    q = q.order_by(Transaction.amount.asc() if sort == 'amount' else Transaction.date.desc())
    pagination = q.paginate(page=request.args.get('page', 1, type=int), per_page=20, error_out=False)
    categories = [r[0] for r in db.session.query(Transaction.category).filter_by(user_id=current_user.id).distinct().all() if r[0]]
    return render_template('transactions.html', page_title='Transactions', transactions=pagination, categories=categories)


def save_transaction(item=None):
    title = request.form.get('title', '').strip()
    category = request.form.get('category', '').strip()
    kind = request.form.get('type', '')
    try:
        amount = Decimal(request.form.get('amount', ''))
        txn_date = date.fromisoformat(request.form.get('date', ''))
    except (InvalidOperation, ValueError):
        flash('Enter a valid positive amount and date.', 'danger'); return False
    if not title or not category or amount <= 0 or kind not in ('Income', 'Expense'):
        flash('Complete all fields with a positive amount and valid type.', 'danger'); return False
    if item is None: item = Transaction(user_id=current_user.id)
    item.title, item.category, item.type = title[:100], category[:50], kind
    item.amount, item.date = float(amount), txn_date.isoformat()
    item.description = request.form.get('description', '').strip()[:2000]
    upload = request.files.get('receipt')
    if upload and upload.filename:
        ext = upload.filename.rsplit('.', 1)[-1].lower() if '.' in upload.filename else ''
        if ext not in {'jpg', 'jpeg', 'png'}:
            flash('Receipt must be a JPG or PNG image.', 'danger'); return False
        filename = secure_filename(f'{current_user.id}_{secrets.token_hex(12)}.{ext}')
        upload.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        if item.receipt_filename:
            try: os.remove(os.path.join(app.config['UPLOAD_FOLDER'], item.receipt_filename))
            except OSError: pass
        item.receipt_filename = filename
    db.session.add(item); db.session.commit(); return True


@app.route('/add_transaction', methods=['GET', 'POST'])
@login_required
def add_transaction():
    if request.method == 'POST' and save_transaction():
        flash('Transaction saved.', 'success'); return redirect(url_for('transactions'))
    return render_template('transaction_form.html', page_title='Add transaction', transaction=None)


@app.route('/edit_transaction/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_transaction(id):
    item = owned_tx(id)
    if request.method == 'POST' and save_transaction(item):
        flash('Transaction updated.', 'success'); return redirect(url_for('transactions'))
    return render_template('transaction_form.html', page_title='Edit transaction', transaction=item)


@app.route('/delete_transaction/<int:id>', methods=['POST'])
@login_required
def delete_transaction(id):
    item = owned_tx(id)
    if item.receipt_filename:
        try: os.remove(os.path.join(app.config['UPLOAD_FOLDER'], item.receipt_filename))
        except OSError: pass
    db.session.delete(item); db.session.commit(); flash('Transaction deleted.', 'success')
    return redirect(request.referrer or url_for('transactions'))


@app.route('/receipt/<int:id>')
@login_required
def receipt(id):
    item = owned_tx(id)
    if not item.receipt_filename: abort(404)
    return send_from_directory(app.config['UPLOAD_FOLDER'], item.receipt_filename, as_attachment=False)


@app.route('/budgets', methods=['GET', 'POST'])
@login_required
def budgets():
    month = request.values.get('month', current_month())
    if request.method == 'POST':
        category = request.form.get('category', 'Overall').strip() or 'Overall'
        try: limit = float(request.form.get('limit', ''))
        except ValueError: limit = 0
        if limit <= 0 or len(month) != 7:
            flash('Enter a valid month and budget amount.', 'danger')
        elif Budget.query.filter_by(user_id=current_user.id, month=month, category=category).first():
            flash('A budget already exists for that category and month.', 'warning')
        else:
            db.session.add(Budget(user_id=current_user.id, month=month, category=category, limit_amount=limit)); db.session.commit()
            flash('Budget created.', 'success')
        return redirect(url_for('budgets', month=month))
    rows = Budget.query.filter_by(user_id=current_user.id, month=month).all()
    details = []
    for b in rows:
        spent = sum(float(t.amount or 0) for t in Transaction.query.filter_by(user_id=current_user.id, type='Expense', category=b.category).filter(Transaction.date.startswith(month)).all())
        details.append({'budget': b, 'spent': spent, 'ratio': min(spent / b.limit_amount * 100, 100), 'over': max(spent-b.limit_amount, 0)})
    return render_template('feature.html', page_title='Budgets', feature='budgets', month=month, details=details)


@app.route('/budgets/<int:id>/delete', methods=['POST'])
@login_required
def delete_budget(id):
    db.session.delete(owned(Budget, id)); db.session.commit(); return redirect(url_for('budgets'))


@app.route('/goals', methods=['GET', 'POST'])
@login_required
def goals():
    if request.method == 'POST':
        try: target, saved = float(request.form.get('target', '')), float(request.form.get('saved', '0') or 0)
        except ValueError: target, saved = 0, -1
        name = request.form.get('name', '').strip()
        if not name or target <= 0 or saved < 0 or saved > target:
            flash('Enter a goal name and valid non-negative amounts.', 'danger')
        else:
            db.session.add(SavingsGoal(user_id=current_user.id, name=name[:100], target_amount=target, saved_amount=saved, target_date=request.form.get('target_date') or None)); db.session.commit(); flash('Savings goal created.', 'success')
        return redirect(url_for('goals'))
    return render_template('feature.html', page_title='Savings goals', feature='goals', goals= SavingsGoal.query.filter_by(user_id=current_user.id).all())


@app.route('/goals/<int:id>/contribute', methods=['POST'])
@login_required
def contribute_goal(id):
    goal = owned(SavingsGoal, id)
    try: amount = float(request.form.get('amount', ''))
    except ValueError: amount = 0
    if amount <= 0: flash('Contribution must be positive.', 'danger')
    else:
        goal.saved_amount = min(goal.target_amount, goal.saved_amount + amount)
        if goal.saved_amount >= goal.target_amount: notice(f"Savings goal '{goal.name}' completed!", f'goal:{goal.id}:complete')
        db.session.commit(); flash('Contribution added.', 'success')
    return redirect(url_for('goals'))


@app.route('/goals/<int:id>/delete', methods=['POST'])
@login_required
def delete_goal(id):
    db.session.delete(owned(SavingsGoal, id)); db.session.commit(); return redirect(url_for('goals'))


@app.route('/recurring', methods=['GET', 'POST'])
@login_required
def recurring():
    if request.method == 'POST':
        try: amount = float(request.form.get('amount', '')); due = date.fromisoformat(request.form.get('next_date', ''))
        except ValueError: amount, due = 0, None
        freq, kind = request.form.get('frequency'), request.form.get('type')
        if amount <= 0 or due is None or freq not in ('weekly', 'monthly', 'yearly') or kind not in ('Income', 'Expense'):
            flash('Check the recurring payment details.', 'danger')
        else:
            db.session.add(RecurringPayment(user_id=current_user.id, title=request.form.get('title','').strip()[:100], amount=amount, category=request.form.get('category','Other')[:50], type=kind, frequency=freq, next_date=due.isoformat(), end_date=request.form.get('end_date') or None)); db.session.commit(); flash('Recurring payment added.', 'success')
        return redirect(url_for('recurring'))
    return render_template('feature.html', page_title='Recurring payments', feature='recurring', payments=RecurringPayment.query.filter_by(user_id=current_user.id).order_by(RecurringPayment.next_date).all())


@app.route('/recurring/<int:id>/toggle', methods=['POST'])
@login_required
def toggle_recurring(id):
    item = owned(RecurringPayment, id); item.active = not item.active; db.session.commit(); return redirect(url_for('recurring'))


@app.route('/recurring/<int:id>/delete', methods=['POST'])
@login_required
def delete_recurring(id):
    db.session.delete(owned(RecurringPayment, id)); db.session.commit(); return redirect(url_for('recurring'))


@app.route('/notifications')
@login_required
def notifications():
    rows = Notice.query.filter_by(user_id=current_user.id).order_by(Notice.created_at.desc()).all()
    return render_template('feature.html', page_title='Notifications', feature='notifications', notices=rows)


@app.route('/notifications/read', methods=['POST'])
@login_required
def read_notifications():
    Notice.query.filter_by(user_id=current_user.id).update({'read': True}); db.session.commit(); return redirect(url_for('notifications'))


@app.route('/analytics')
@login_required
def analytics():
    rows = Transaction.query.filter_by(user_id=current_user.id).all()
    month = current_month(); this_exp = sum(float(t.amount) for t in rows if t.type == 'Expense' and t.date.startswith(month))
    this_inc = sum(float(t.amount) for t in rows if t.type == 'Income' and t.date.startswith(month))
    prior_date = date.today().replace(day=1) - timedelta(days=1); prior = prior_date.strftime('%Y-%m')
    prior_exp = sum(float(t.amount) for t in rows if t.type == 'Expense' and t.date.startswith(prior))
    cat = {}
    for t in rows:
        if t.type == 'Expense' and t.date.startswith(month): cat[t.category or 'Other'] = cat.get(t.category or 'Other', 0) + float(t.amount)
    insight = (f"Expenses are up {((this_exp-prior_exp)/prior_exp*100):.0f}% over last month." if prior_exp and this_exp > prior_exp else f"Expenses are down {((prior_exp-this_exp)/prior_exp*100):.0f}% compared with last month." if prior_exp and this_exp < prior_exp else 'Not enough prior-month expense data for a comparison.')
    if cat: insight += f" {max(cat, key=cat.get)} is your highest spending category this month."
    if this_inc: insight += f" You saved {(this_inc-this_exp)/this_inc*100:.0f}% of this month's income."
    return render_template('feature.html', page_title='Analytics & insights', feature='analytics', this_income=this_inc, this_expense=this_exp, prior_expense=prior_exp, insight=insight, category_labels=list(cat), category_values=list(cat.values()))


@app.route('/calendar')
@app.route('/calender')
@login_required
def calendar():
    month = request.args.get('month', current_month())
    rows = Transaction.query.filter_by(user_id=current_user.id).filter(Transaction.date.startswith(month)).order_by(Transaction.date).all()
    return render_template('feature.html', page_title='Calendar', feature='calendar', month=month, transactions=rows, payments=RecurringPayment.query.filter_by(user_id=current_user.id, active=True).all())


@app.route('/reports')
@login_required
def reports():
    return render_template('feature.html', page_title='Reports & exports', feature='reports')


@app.route('/download_csv')
@login_required
def download_csv():
    output = io.StringIO(); writer = csv.writer(output); writer.writerow(['Title','Category','Type','Amount','Date','Description'])
    for t in Transaction.query.filter_by(user_id=current_user.id).order_by(Transaction.date.desc()).all(): writer.writerow([t.title,t.category,t.type,t.amount,t.date,t.description or ''])
    response = make_response('\ufeff' + output.getvalue()); response.headers['Content-Type'] = 'text/csv; charset=utf-8'; response.headers['Content-Disposition'] = 'attachment; filename=trackiy-transactions.csv'; return response


@app.route('/download_report')
@login_required
def download_report():
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    rows = Transaction.query.filter_by(user_id=current_user.id).order_by(Transaction.date.desc()).all()
    buf = io.BytesIO(); doc = SimpleDocTemplate(buf, pagesize=A4); styles = getSampleStyleSheet()
    income = sum(float(t.amount) for t in rows if t.type == 'Income'); expenses = sum(float(t.amount) for t in rows if t.type == 'Expense')
    data = [['Date','Title','Category','Type','Amount']] + [[t.date,t.title,t.category,t.type,f'₹{t.amount:,.2f}'] for t in rows]
    table = Table(data, repeatRows=1, colWidths=[65,145,100,65,90]); table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#25345b')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('GRID',(0,0),(-1,-1),.3,colors.HexColor('#d9deea')),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f4f6fb')]),('FONTSIZE',(0,0),(-1,-1),8)]))
    doc.build([Paragraph('TRACKIY · Financial report', styles['Title']), Paragraph(f"Prepared for {current_user.name} · Generated {date.today().isoformat()}", styles['Normal']), Spacer(1,14), Paragraph(f'Income ₹{income:,.2f} · Expenses ₹{expenses:,.2f} · Net ₹{income-expenses:,.2f}', styles['Heading2']), Spacer(1,12),table])
    response=make_response(buf.getvalue()); response.headers['Content-Type']='application/pdf'; response.headers['Content-Disposition']='attachment; filename=trackiy-report.pdf'; return response


@app.route('/profile', methods=['GET','POST'])
@login_required
def profile():
    if request.method == 'POST':
        old, password = request.form.get('current_password',''), request.form.get('password','')
        if not check_password_hash(current_user.password, old): flash('Current password is incorrect.', 'danger')
        elif len(password) < 8: flash('New password must be at least 8 characters.', 'danger')
        else: current_user.password=generate_password_hash(password); db.session.commit(); flash('Password updated.', 'success')
    return render_template('profile.html', page_title='Profile')


@app.route('/settings', methods=['GET','POST'])
@login_required
def settings():
    pref=Preference.query.filter_by(user_id=current_user.id).first()
    if pref is None: pref=Preference(user_id=current_user.id); db.session.add(pref)
    if request.method == 'POST':
        pref.theme=request.form.get('theme') if request.form.get('theme') in ('light','dark') else 'light'
        pref.currency=request.form.get('currency') if request.form.get('currency') in ('INR','USD','EUR','GBP') else 'INR'
        db.session.commit(); flash('Preferences saved.', 'success'); return redirect(url_for('settings'))
    return render_template('feature.html', page_title='Settings', feature='settings', preference=pref)


@app.errorhandler(413)
def too_large(_error):
    flash('Receipt images must be smaller than 5 MB.', 'danger')
    return redirect(request.referrer or url_for('transactions'))


if __name__ == '__main__':
    with app.app_context(): ensure_schema()
    app.run(debug=os.environ.get('FLASK_DEBUG') == '1')
