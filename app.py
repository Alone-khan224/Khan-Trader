"""KHAN TRADE - Installment Management System (backend).
Run:  python app.py        (see README.md)
"""
import os, re, json, sqlite3, secrets, shutil, threading, time, sys, uuid
from datetime import date, datetime, timedelta
from functools import wraps
from flask import Flask, request, jsonify, session, g, send_from_directory, send_file, abort
from werkzeug.security import generate_password_hash, check_password_hash
import finance as F

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("KT_DATA_DIR", os.path.join(BASE, "data"))
DB_PATH = os.path.join(DATA, "khantrade.db")
BACKUP_DIR = os.path.join(DATA, "backups")
UPLOAD_DIR = os.path.join(DATA, "uploads")
TMP_DIR = os.path.join(DATA, "tmp")
for d in (DATA, BACKUP_DIR, UPLOAD_DIR, TMP_DIR):
    os.makedirs(d, exist_ok=True)

app = Flask(__name__, static_folder=os.path.join(BASE, "static"), static_url_path="/static")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("KT_SECURE_COOKIES") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),  # automatic logout after 30 min of inactivity
    MAX_CONTENT_LENGTH=12 * 1024 * 1024,
)
_key_file = os.path.join(DATA, "secret.key")
if not os.path.exists(_key_file):
    with open(_key_file, "w") as fh:
        fh.write(secrets.token_hex(32))
app.secret_key = open(_key_file).read().strip()

DOC_KEYS = [("cust_cnic", "Customer CNIC Copy"), ("g1_cnic", "Guarantor 1 CNIC Copy"),
            ("g2_cnic", "Guarantor 2 CNIC Copy"), ("signed_agreement", "Signed Agreement / Stamp Paper"),
            ("cust_photo", "Customer Photo"), ("guarantors_signed", "Guarantors Signed")]
ROLES = ("admin", "staff", "readonly")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, full_name TEXT,
  password_hash TEXT NOT NULL, role TEXT NOT NULL, active INTEGER DEFAULT 1, must_change INTEGER DEFAULT 0,
  created_at TEXT, last_login TEXT);
CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY, sr_no INTEGER UNIQUE, name TEXT NOT NULL, father_name TEXT,
  cnic TEXT, phone TEXT, address TEXT, registered_at TEXT, created_by TEXT, is_deleted INTEGER DEFAULT 0,
  deleted_at TEXT, deleted_by TEXT, delete_reason TEXT);
CREATE TABLE IF NOT EXISTS employment(customer_id INTEGER PRIMARY KEY REFERENCES customers(id), occupation TEXT, employer TEXT,
  employer_address TEXT, work_phone TEXT, years TEXT, salary_p INTEGER, other_income_p INTEGER, income_proof_seen TEXT, proof_type TEXT);
CREATE TABLE IF NOT EXISTS guarantors(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id), slot INTEGER NOT NULL,
  name TEXT, father_name TEXT, cnic TEXT, phone TEXT, address TEXT, relation TEXT, occupation TEXT, UNIQUE(customer_id,slot));
CREATE TABLE IF NOT EXISTS sales(customer_id INTEGER PRIMARY KEY REFERENCES customers(id), item TEXT, sale_date TEXT,
  cash_price_p INTEGER, total_price_p INTEGER NOT NULL, advance_p INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS plans(customer_id INTEGER PRIMARY KEY REFERENCES customers(id), months INTEGER NOT NULL,
  first_due TEXT NOT NULL, balance_p INTEGER NOT NULL, monthly_p INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS installments(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id), no INTEGER NOT NULL,
  due_date TEXT NOT NULL, amount_p INTEGER NOT NULL, remarks TEXT, UNIQUE(customer_id,no));
CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id), installment_no INTEGER NOT NULL,
  amount_p INTEGER NOT NULL CHECK(amount_p>0), paid_date TEXT NOT NULL, receipt_no TEXT UNIQUE NOT NULL, remarks TEXT, token TEXT UNIQUE,
  created_by TEXT, created_at TEXT, voided INTEGER DEFAULT 0, void_reason TEXT, voided_by TEXT, voided_at TEXT);
CREATE TABLE IF NOT EXISTS cheques(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id), taken_from TEXT,
  bank TEXT, cheque_no TEXT, amount_p INTEGER, cheque_date TEXT, received TEXT, remarks TEXT);
CREATE TABLE IF NOT EXISTS documents(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id), doc_key TEXT NOT NULL,
  status TEXT DEFAULT 'pending', file_name TEXT, stored_name TEXT, uploaded_at TEXT, UNIQUE(customer_id,doc_key));
CREATE TABLE IF NOT EXISTS agreements(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id), agreement_no TEXT UNIQUE,
  generated_at TEXT, generated_by TEXT, snapshot TEXT);
CREATE TABLE IF NOT EXISTS activity_logs(id INTEGER PRIMARY KEY, ts TEXT, user_id INTEGER, username TEXT, action TEXT, entity TEXT, entity_id TEXT, details TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id), installment_no INTEGER, channel TEXT, sent_at TEXT, sent_by TEXT);
CREATE INDEX IF NOT EXISTS ix_pay_c ON payments(customer_id); CREATE INDEX IF NOT EXISTS ix_inst_due ON installments(due_date);
CREATE INDEX IF NOT EXISTS ix_cust_cnic ON customers(cnic); CREATE INDEX IF NOT EXISTS ix_log_ts ON activity_logs(ts);
"""
DEFAULT_SETTINGS = {"business_name": "KHAN TRADE", "business_address": "Peshawar, Khyber Pakhtunkhwa, Pakistan",
                    "business_phone": "", "grace_day": "5", "max_plan_months": "12", "receipt_seq": "0", "agreement_seq": "0"}


# ----------------------------------------------------------------- db helpers
def connect():
    c = sqlite3.connect(DB_PATH, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c


def db():
    if "db" not in g:
        g.db = connect()
    return g.db


@app.teardown_appcontext
def _close(_):
    c = g.pop("db", None)
    if c:
        c.close()


def init_db():
    c = connect()
    c.executescript(SCHEMA)
    for k, v in DEFAULT_SETTINGS.items():
        c.execute("INSERT OR IGNORE INTO settings VALUES(?,?)", (k, v))
    if c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        pw = secrets.token_urlsafe(9)
        c.execute("INSERT INTO users(username,full_name,password_hash,role,must_change,created_at) VALUES(?,?,?,?,1,?)",
                  ("admin", "Administrator", generate_password_hash(pw), "admin", now()))
        print("\n" + "=" * 60 + f"\n FIRST RUN - administrator login\n   username: admin\n   password: {pw}\n"
              " (you will be asked to change it at first login)\n" + "=" * 60 + "\n")
    c.commit()
    c.close()


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def setting(key):
    r = db().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else DEFAULT_SETTINGS.get(key)


def log(action, entity="", entity_id="", details="", conn=None):
    conn = conn or db()
    u = session.get("username") if request else None
    conn.execute("INSERT INTO activity_logs(ts,user_id,username,action,entity,entity_id,details) VALUES(?,?,?,?,?,?,?)",
                 (now(), session.get("uid"), u or "system", action, entity, str(entity_id), details))


# ----------------------------------------------------------------- auth
_fails = {}  # simple brute-force lock: key -> (count, first_ts)


def err(msg, code=400, **extra):
    return jsonify(error=msg, **extra), code


def login_required(*roles):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if "uid" not in session:
                return err("Please log in.", 401)
            u = db().execute("SELECT * FROM users WHERE id=? AND active=1", (session["uid"],)).fetchone()
            if not u:
                session.clear()
                return err("Session expired. Please log in again.", 401)
            session["role"] = u["role"]
            if request.method not in ("GET", "HEAD") and request.headers.get("X-Requested-With") != "KT":
                return err("Bad request origin.", 403)
            if roles and u["role"] not in roles:
                return err("You do not have permission for this action.", 403)
            if request.method not in ("GET", "HEAD") and u["role"] == "readonly":
                return err("Your account is read-only.", 403)
            g.user = u
            return fn(*a, **kw)
        return wrapper
    return deco


@app.after_request
def _headers(r):
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "same-origin"
    if request.path.startswith("/api/"):
        r.headers["Cache-Control"] = "no-store"
    return r


@app.post("/api/login")
def login():
    d = request.get_json(silent=True) or {}
    uname, pw = str(d.get("username", "")).strip().lower(), str(d.get("password", ""))
    key = (request.remote_addr, uname)
    cnt, t0 = _fails.get(key, (0, time.time()))
    if cnt >= 5 and time.time() - t0 < 600:
        return err("Too many failed attempts. Try again in 10 minutes.", 429)
    u = db().execute("SELECT * FROM users WHERE lower(username)=? AND active=1", (uname,)).fetchone()
    if not u or not check_password_hash(u["password_hash"], pw):
        _fails[key] = (cnt + 1 if time.time() - t0 < 600 else 1, t0 if cnt else time.time())
        log("login_failed", "user", uname)
        db().commit()
        return err("Wrong username or password.", 401)
    _fails.pop(key, None)
    session.clear()
    session.permanent = True
    session["uid"], session["username"], session["role"] = u["id"], u["username"], u["role"]
    db().execute("UPDATE users SET last_login=? WHERE id=?", (now(), u["id"]))
    log("login", "user", u["id"])
    db().commit()
    return me_payload(u)


def me_payload(u):
    return jsonify(id=u["id"], username=u["username"], full_name=u["full_name"], role=u["role"], must_change=bool(u["must_change"]),
                   business=setting("business_name"), today=date.today().isoformat())


@app.get("/api/me")
@login_required()
def me():
    return me_payload(g.user)


@app.post("/api/logout")
def logout():
    if "uid" in session:
        log("logout", "user", session["uid"])
        db().commit()
    session.clear()
    return jsonify(ok=True)


def valid_password(p):
    return isinstance(p, str) and len(p) >= 8 and re.search(r"[A-Za-z]", p) and re.search(r"\d", p)


@app.post("/api/me/password")
@login_required()
def change_password():
    d = request.get_json(silent=True) or {}
    if not check_password_hash(g.user["password_hash"], str(d.get("old", ""))):
        return err("Current password is wrong.")
    if not valid_password(d.get("new")):
        return err("New password must be at least 8 characters with letters and numbers.")
    db().execute("UPDATE users SET password_hash=?, must_change=0 WHERE id=?", (generate_password_hash(d["new"]), g.user["id"]))
    log("password_changed", "user", g.user["id"])
    db().commit()
    return jsonify(ok=True)


# ----------------------------------------------------------------- loading + deriving
def today_():
    return date.today()


def load_customers(conn, today=None, where="c.is_deleted=0", args=()):
    """Return list of dicts: customer + sale + plan + employment + guarantor names + derived finance."""
    today = today or today_()
    rows = conn.execute(f"""SELECT c.*, s.item, s.sale_date, s.cash_price_p, s.total_price_p, s.advance_p,
        p.months, p.first_due, p.monthly_p, e.occupation, e.employer, e.salary_p, e.other_income_p
        FROM customers c JOIN sales s ON s.customer_id=c.id JOIN plans p ON p.customer_id=c.id
        LEFT JOIN employment e ON e.customer_id=c.id WHERE {where} ORDER BY c.sr_no""", args).fetchall()
    pay = {}
    for r in conn.execute("SELECT customer_id, installment_no, SUM(amount_p) a, MAX(paid_date) d FROM payments WHERE voided=0 GROUP BY customer_id, installment_no"):
        pay.setdefault(r["customer_id"], {})[r["installment_no"]] = r["a"]
    gs = {}
    for r in conn.execute("SELECT customer_id, slot, name, phone FROM guarantors"):
        gs.setdefault(r["customer_id"], {})[r["slot"]] = r
    chq = {}
    for r in conn.execute("SELECT customer_id, bank, cheque_no, received FROM cheques ORDER BY id"):
        chq.setdefault(r["customer_id"], []).append(r)
    out = []
    for r in rows:
        c = dict(r)
        cq = chq.get(r["id"], [])
        c["cheque_text"] = "; ".join(f"{x['bank'] or ''} / {x['cheque_no'] or ''}" for x in cq)
        c["cheque_received"] = ", ".join(x["received"] or "" for x in cq)
        c["first_due_d"] = F.parse_date(r["first_due"])
        c["first_due_obj"] = c["first_due_d"]
        calc = F.derive({"total_price_p": r["total_price_p"], "advance_p": r["advance_p"], "cash_price_p": r["cash_price_p"],
                         "months": r["months"], "first_due": c["first_due_d"], "monthly_p": r["monthly_p"]}, pay.get(r["id"], {}), today)
        c.update(calc)
        c["paid_by_inst"] = pay.get(r["id"], {})
        c["g1"] = gs.get(r["id"], {}).get(1)
        c["g2"] = gs.get(r["id"], {}).get(2)
        income = None
        if r["salary_p"] is not None or r["other_income_p"] is not None:
            income = (r["salary_p"] or 0) + (r["other_income_p"] or 0)
        c["income_p"] = income
        out.append(c)
    return out


def customer_row_json(c):
    """Register-table row (Excel Register sheet columns)."""
    cnt = c["status"]
    return {
        "id": c["id"], "sr_no": c["sr_no"], "name": c["name"], "cnic": c["cnic"], "phone": c["phone"], "address": c["address"],
        "occupation": c["occupation"], "employer": c["employer"], "income": F.to_rs(c["income_p"]), "item": c["item"],
        "sale_date": c["sale_date"], "cash_price": F.to_rs(c["cash_price_p"]), "total_price": F.to_rs(c["total_price_p"]),
        "extra_over_cash": F.to_rs(c["extra_over_cash_p"]), "advance": F.to_rs(c["advance_p"]), "balance": F.to_rs(c["balance_p"]),
        "monthly": F.to_rs(c["monthly_p"]), "first_due": c["first_due"], "months": c["months"],
        "g1_name": c["g1"]["name"] if c["g1"] else None, "g1_phone": c["g1"]["phone"] if c["g1"] else None,
        "g2_name": c["g2"]["name"] if c["g2"] else None, "g2_phone": c["g2"]["phone"] if c["g2"] else None,
        "total_paid": F.to_rs(c["paid_p"]), "remaining": F.to_rs(c["remaining_p"]), "total_received": F.to_rs(c["received_total_p"]),
        "status": cnt, "registered_at": c["registered_at"], "cheque_text": c.get("cheque_text"), "cheque_received": c.get("cheque_received"),
        "monthly_paid": [F.to_rs(c["paid_by_inst"].get(i)) if c["paid_by_inst"].get(i) else None for i in range(1, (c["months"] or 0) + 1)],
        "month_received": F.to_rs(c["month_received_p"]), "month_due": F.to_rs(c["month_due_p"]), "month_still": F.to_rs(c["month_still_p"]),
    }


def installments_for(conn, cid, today=None):
    today = today or today_()
    insts = conn.execute("SELECT * FROM installments WHERE customer_id=? ORDER BY no", (cid,)).fetchall()
    pays = conn.execute("SELECT * FROM payments WHERE customer_id=? ORDER BY paid_date, id", (cid,)).fetchall()
    bal = conn.execute("SELECT balance_p FROM plans WHERE customer_id=?", (cid,)).fetchone()["balance_p"]
    out, cum = [], 0
    for i in insts:
        ps = [p for p in pays if p["installment_no"] == i["no"]]
        live = [p for p in ps if not p["voided"]]
        paid = sum(p["amount_p"] for p in live)
        cum += paid
        due = F.parse_date(i["due_date"])
        out.append({"no": i["no"], "due_date": i["due_date"], "amount": F.to_rs(i["amount_p"]), "paid": F.to_rs(paid),
                    "date_paid": max([p["paid_date"] for p in live], default=None),
                    "receipts": [p["receipt_no"] for p in live],
                    "balance_after": F.to_rs(bal - cum) if live else None,
                    "due_left": F.to_rs(max(0, i["amount_p"] - paid)),
                    "status": F.installment_status(due, i["amount_p"], paid, today), "remarks": i["remarks"],
                    "payments": [{"id": p["id"], "amount": F.to_rs(p["amount_p"]), "paid_date": p["paid_date"], "receipt_no": p["receipt_no"],
                                  "remarks": p["remarks"], "voided": bool(p["voided"]), "void_reason": p["void_reason"],
                                  "created_by": p["created_by"]} for p in ps]})
    return out


def full_customer(conn, cid):
    c = conn.execute("SELECT * FROM customers WHERE id=?", (cid,)).fetchone()
    if not c:
        return None
    ld = load_customers(conn, where="c.id=?", args=(cid,))
    if not ld:
        return None
    d = ld[0]
    emp = conn.execute("SELECT * FROM employment WHERE customer_id=?", (cid,)).fetchone()
    gs = {r["slot"]: dict(r) for r in conn.execute("SELECT * FROM guarantors WHERE customer_id=?", (cid,))}
    chq = [dict(r, amount=F.to_rs(r["amount_p"])) for r in conn.execute("SELECT * FROM cheques WHERE customer_id=? ORDER BY id", (cid,))]
    docs = {r["doc_key"]: dict(r) for r in conn.execute("SELECT * FROM documents WHERE customer_id=?", (cid,))}
    agr = [dict(r) for r in conn.execute("SELECT id,agreement_no,generated_at,generated_by FROM agreements WHERE customer_id=? ORDER BY id DESC", (cid,))]
    e = dict(emp) if emp else {}
    prof = customer_row_json(d)
    prof.update({"father_name": c["father_name"], "is_deleted": bool(c["is_deleted"]),
                 "sale": {"item": prof["item"], "sale_date": prof["sale_date"], "cash_price": prof["cash_price"],
                          "total_price": prof["total_price"], "advance": prof["advance"]},
                 "plan": {"months": prof["months"], "first_due": prof["first_due"]},
                 "employment": {"occupation": e.get("occupation"), "employer": e.get("employer"), "employer_address": e.get("employer_address"),
                                "work_phone": e.get("work_phone"), "years": e.get("years"), "salary": F.to_rs(e.get("salary_p")),
                                "other_income": F.to_rs(e.get("other_income_p")), "income_proof_seen": e.get("income_proof_seen"),
                                "proof_type": e.get("proof_type"),
                                "total_income": F.to_rs(d["income_p"]),
                                "installment_pct": round(d["monthly_p"] / d["income_p"] * 100, 1) if d["income_p"] and d["monthly_p"] else None},
                 "guarantors": [gs.get(1, {}), gs.get(2, {})], "cheques": chq,
                 "documents": [{"key": k, "label": lbl, "status": docs.get(k, {}).get("status", "pending"),
                                "file_name": docs.get(k, {}).get("file_name")} for k, lbl in DOC_KEYS],
                 "installments": installments_for(conn, cid), "agreements": agr,
                 "installments_paid_count": sum(1 for i in installments_for(conn, cid) if i["status"] == "Paid")})
    return prof


# ----------------------------------------------------------------- validation + save
def num(v, field, required=False, minimum=0):
    if v is None or str(v).strip() == "":
        if required:
            raise ValueError(f"{field} is required.")
        return None
    try:
        p = F.to_p(v)
    except Exception:
        raise ValueError(f"{field} must be a number.")
    if p < minimum * 100:
        raise ValueError(f"{field} cannot be negative.")
    return p


def txt(v, maxlen=300):
    v = "" if v is None else str(v).strip()
    return v[:maxlen] or None


def dt(v, field, required=False):
    if v in (None, ""):
        if required:
            raise ValueError(f"{field} is required.")
        return None
    try:
        return F.parse_date(v).isoformat()
    except Exception:
        raise ValueError(f"{field} is not a valid date.")


def clean_customer(d):
    name = txt(d.get("name"), 120)
    if not name:
        raise ValueError("Customer name is required.")
    sale, plan, emp = d.get("sale") or {}, d.get("plan") or {}, d.get("employment") or {}
    total = num(sale.get("total_price"), "Total price on installment", True)
    cash = num(sale.get("cash_price"), "Cash price")
    adv = num(sale.get("advance"), "Advance paid") or 0
    if total <= 0:
        raise ValueError("Total price on installment must be more than zero.")
    if adv > total:
        raise ValueError("Advance cannot be more than the total price.")
    if cash and cash > total:
        raise ValueError("Cash price cannot be more than the installment price.")
    try:
        months = int(plan.get("months"))
    except Exception:
        raise ValueError("Plan duration must be a whole number of months.")
    mx = int(setting("max_plan_months") or 12)
    if months < 1 or months > mx:
        raise ValueError(f"Plan duration must be a whole number from 1 to {mx}.")
    first_due = dt(plan.get("first_due"), "First installment due date", True)
    cn = txt(d.get("cnic"), 40)
    out = {
        "c": {"name": name, "father_name": txt(d.get("father_name"), 120), "cnic": cn, "phone": txt(d.get("phone"), 30), "address": txt(d.get("address"), 300)},
        "emp": {"occupation": txt(emp.get("occupation"), 120), "employer": txt(emp.get("employer"), 150), "employer_address": txt(emp.get("employer_address"), 300),
                "work_phone": txt(emp.get("work_phone"), 30), "years": txt(emp.get("years"), 20), "salary_p": num(emp.get("salary"), "Salary / business income"),
                "other_income_p": num(emp.get("other_income"), "Other monthly income"), "income_proof_seen": txt(emp.get("income_proof_seen"), 10),
                "proof_type": txt(emp.get("proof_type"), 100)},
        "sale": {"item": txt(sale.get("item"), 250), "sale_date": dt(sale.get("sale_date"), "Date of sale"), "cash_price_p": cash, "total_price_p": total, "advance_p": adv},
        "plan": {"months": months, "first_due": first_due},
        "g": [], "cheques": [], "docs": {}
    }
    if not out["sale"]["item"]:
        raise ValueError("Item purchased is required.")
    for i, gd in enumerate((d.get("guarantors") or [])[:2]):
        gd = gd or {}
        out["g"].append({"slot": i + 1, **{k: txt(gd.get(k), 300) for k in ("name", "father_name", "cnic", "phone", "address", "relation", "occupation")}})
    for ch in d.get("cheques") or []:
        if not any(str((ch or {}).get(k) or "").strip() for k in ("bank", "cheque_no", "amount")):
            continue
        tf = (ch.get("taken_from") or "Customer")
        if tf not in ("Customer", "Guarantor 1", "Guarantor 2"):
            raise ValueError("Cheque 'taken from' must be Customer, Guarantor 1 or Guarantor 2.")
        out["cheques"].append({"taken_from": tf, "bank": txt(ch.get("bank"), 80), "cheque_no": txt(ch.get("cheque_no"), 40),
                               "amount_p": num(ch.get("amount"), "Cheque amount"), "cheque_date": dt(ch.get("cheque_date"), "Cheque date"),
                               "received": "Yes" if str(ch.get("received", "")).lower() in ("yes", "true", "1") else "No", "remarks": txt(ch.get("remarks"), 200)})
    for k, _ in DOC_KEYS:
        v = (d.get("documents") or {}).get(k)
        if v in ("received", "pending"):
            out["docs"][k] = v
    return out


def write_children(conn, cid, v, is_new, today=None):
    e = v["emp"]
    conn.execute("INSERT OR REPLACE INTO employment VALUES(?,?,?,?,?,?,?,?,?,?)",
                 (cid, e["occupation"], e["employer"], e["employer_address"], e["work_phone"], e["years"], e["salary_p"], e["other_income_p"], e["income_proof_seen"], e["proof_type"]))
    for slot in (1, 2):
        gd = next((x for x in v["g"] if x["slot"] == slot), {"slot": slot})
        conn.execute("INSERT OR REPLACE INTO guarantors(id,customer_id,slot,name,father_name,cnic,phone,address,relation,occupation) VALUES("
                     "(SELECT id FROM guarantors WHERE customer_id=? AND slot=?),?,?,?,?,?,?,?,?,?)",
                     (cid, slot, cid, slot, gd.get("name"), gd.get("father_name"), gd.get("cnic"), gd.get("phone"), gd.get("address"), gd.get("relation"), gd.get("occupation")))
    conn.execute("DELETE FROM cheques WHERE customer_id=?", (cid,))
    for ch in v["cheques"]:
        conn.execute("INSERT INTO cheques(customer_id,taken_from,bank,cheque_no,amount_p,cheque_date,received,remarks) VALUES(?,?,?,?,?,?,?,?)",
                     (cid, ch["taken_from"], ch["bank"], ch["cheque_no"], ch["amount_p"], ch["cheque_date"], ch["received"], ch["remarks"]))
    for k, _ in DOC_KEYS:
        if is_new or k in v["docs"]:
            conn.execute("INSERT INTO documents(customer_id,doc_key,status) VALUES(?,?,?) ON CONFLICT(customer_id,doc_key) DO UPDATE SET status=excluded.status",
                         (cid, k, v["docs"].get(k, "pending")))


def write_sale_plan(conn, cid, v):
    """Writes sale+plan and (re)builds the installment schedule. Payments are never touched."""
    s, p = v["sale"], v["plan"]
    bal = F.balance_p(s["total_price_p"], s["advance_p"])
    monthly = F.monthly_p(bal, p["months"])
    conn.execute("INSERT OR REPLACE INTO sales VALUES(?,?,?,?,?,?)", (cid, s["item"], s["sale_date"], s["cash_price_p"], s["total_price_p"], s["advance_p"]))
    conn.execute("INSERT OR REPLACE INTO plans VALUES(?,?,?,?,?)", (cid, p["months"], p["first_due"], bal, monthly))
    sched = F.build_schedule(bal, p["months"], F.parse_date(p["first_due"]))
    conn.execute("DELETE FROM installments WHERE customer_id=? AND no>?", (cid, p["months"]))
    for no, due, amt in sched:
        conn.execute("INSERT INTO installments(customer_id,no,due_date,amount_p) VALUES(?,?,?,?) ON CONFLICT(customer_id,no) DO UPDATE SET due_date=excluded.due_date, amount_p=excluded.amount_p",
                     (cid, no, due.isoformat(), amt))
    paid = conn.execute("SELECT COALESCE(SUM(amount_p),0) FROM payments WHERE customer_id=? AND voided=0", (cid,)).fetchone()[0]
    if paid > bal:
        raise ValueError("Payments already received are more than the new balance. Correct the price/advance or void the payment first.")


def next_sr(conn):
    return (conn.execute("SELECT COALESCE(MAX(sr_no),0) FROM customers").fetchone()[0]) + 1


def cnic_clash(conn, cnic, exclude=None):
    if not cnic:
        return None
    r = conn.execute("SELECT id, sr_no, name FROM customers WHERE cnic=? AND is_deleted=0 AND id<>?", (cnic, exclude or 0)).fetchone()
    return r


@app.post("/api/customers")
@login_required("admin", "staff")
def create_customer():
    d = request.get_json(silent=True) or {}
    try:
        v = clean_customer(d)
    except ValueError as ex:
        return err(str(ex))
    conn = db()
    clash = cnic_clash(conn, v["c"]["cnic"])
    if clash and not d.get("confirm_duplicate"):
        return err(f"A customer with this CNIC already exists (Sr. {clash['sr_no']}, {clash['name']}).", 409, duplicate=True)
    try:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute("INSERT INTO customers(sr_no,name,father_name,cnic,phone,address,registered_at,created_by) VALUES(?,?,?,?,?,?,?,?)",
                           (next_sr(conn), v["c"]["name"], v["c"]["father_name"], v["c"]["cnic"], v["c"]["phone"], v["c"]["address"], now(), g.user["username"]))
        cid = cur.lastrowid
        write_sale_plan(conn, cid, v)
        write_children(conn, cid, v, True)
        log("customer_created", "customer", cid, v["c"]["name"])
        conn.commit()
    except ValueError as ex:
        conn.rollback()
        return err(str(ex))
    return jsonify(id=cid, customer=full_customer(conn, cid)), 201


@app.put("/api/customers/<int:cid>")
@login_required("admin", "staff")
def update_customer(cid):
    conn = db()
    old = full_customer(conn, cid)
    if not old or old["is_deleted"]:
        return err("Customer not found.", 404)
    d = request.get_json(silent=True) or {}
    try:
        v = clean_customer(d)
    except ValueError as ex:
        return err(str(ex))
    clash = cnic_clash(conn, v["c"]["cnic"], cid)
    if clash and not d.get("confirm_duplicate"):
        return err(f"Another customer already has this CNIC (Sr. {clash['sr_no']}, {clash['name']}).", 409, duplicate=True)
    has_pay = conn.execute("SELECT COUNT(*) FROM payments WHERE customer_id=? AND voided=0", (cid,)).fetchone()[0] > 0
    fin_changed = (F.to_p(old["total_price"]) != v["sale"]["total_price_p"] or F.to_p(old["advance"]) != v["sale"]["advance_p"] or
                   old["months"] != v["plan"]["months"] or old["first_due"] != v["plan"]["first_due"])
    if has_pay and fin_changed and g.user["role"] != "admin":
        return err("Only an administrator can change price, advance, plan duration or first due date after payments have been received.", 403)
    if has_pay:
        mx = conn.execute("SELECT MAX(installment_no) FROM payments WHERE customer_id=? AND voided=0", (cid,)).fetchone()[0]
        if mx and v["plan"]["months"] < mx:
            return err(f"Plan cannot be shorter than {mx} months because payments exist for installment {mx}.")
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("UPDATE customers SET name=?,father_name=?,cnic=?,phone=?,address=? WHERE id=?",
                     (v["c"]["name"], v["c"]["father_name"], v["c"]["cnic"], v["c"]["phone"], v["c"]["address"], cid))
        write_sale_plan(conn, cid, v)
        write_children(conn, cid, v, False)
        changes = [k for k in ("name", "cnic", "phone", "address") if (old.get(k) or None) != v["c"][k]]
        log("customer_edited", "customer", cid, f"{v['c']['name']}; changed: {', '.join(changes) or 'details'}{'; FINANCIAL TERMS CHANGED' if fin_changed else ''}")
        conn.commit()
    except ValueError as ex:
        conn.rollback()
        return err(str(ex))
    return jsonify(customer=full_customer(conn, cid))


@app.delete("/api/customers/<int:cid>")
@login_required("admin")
def delete_customer(cid):
    d = request.get_json(silent=True) or {}
    conn = db()
    c = conn.execute("SELECT * FROM customers WHERE id=? AND is_deleted=0", (cid,)).fetchone()
    if not c:
        return err("Customer not found.", 404)
    if str(d.get("confirm", "")).strip() != c["name"] or not str(d.get("reason", "")).strip():
        return err("Type the customer's exact name and give a reason to confirm deletion.")
    conn.execute("UPDATE customers SET is_deleted=1, deleted_at=?, deleted_by=?, delete_reason=? WHERE id=?", (now(), g.user["username"], d["reason"][:300], cid))
    log("customer_deleted", "customer", cid, f"{c['name']} - reason: {d['reason'][:300]} (records kept, hidden)")
    conn.commit()
    return jsonify(ok=True)


@app.get("/api/customers")
@login_required()
def list_customers():
    q = (request.args.get("q") or "").strip().lower()
    status = request.args.get("status") or ""
    dfrom, dto = request.args.get("from"), request.args.get("to")
    rows = [customer_row_json(c) for c in load_customers(db())]
    if q:
        qd = re.sub(r"\D", "", q)
        rows = [r for r in rows if q in (r["name"] or "").lower() or q in (r["cnic"] or "").lower() or q in (r["item"] or "").lower()
                or (qd and qd in re.sub(r"\D", "", f"{r['phone'] or ''}{r['cnic'] or ''}"))]
    if status:
        rows = [r for r in rows if r["status"].lower() == status.lower()]
    if dfrom:
        rows = [r for r in rows if (r["registered_at"] or "")[:10] >= dfrom]
    if dto:
        rows = [r for r in rows if (r["registered_at"] or "")[:10] <= dto]
    sort = request.args.get("sort") or "sr_no"
    rev = request.args.get("dir") == "desc"
    if rows and sort in rows[0]:
        rows.sort(key=lambda r: (r[sort] is None, (r[sort].lower() if isinstance(r[sort], str) else r[sort]) if r[sort] is not None else 0), reverse=rev)
    total = len(rows)
    page, per = max(1, int(request.args.get("page", 1))), min(500, max(1, int(request.args.get("per", 50))))
    return jsonify(total=total, page=page, per=per, rows=rows[(page - 1) * per: page * per])


@app.get("/api/customers/<int:cid>")
@login_required()
def get_customer(cid):
    c = full_customer(db(), cid)
    if not c or c["is_deleted"]:
        return err("Customer not found.", 404)
    return jsonify(c)


# ----------------------------------------------------------------- payments
def next_receipt(conn):
    n = int(conn.execute("SELECT value FROM settings WHERE key='receipt_seq'").fetchone()[0]) + 1
    conn.execute("UPDATE settings SET value=? WHERE key='receipt_seq'", (str(n),))
    return f"KT-{date.today().year}-{n:05d}"


@app.post("/api/customers/<int:cid>/payments")
@login_required("admin", "staff")
def add_payment(cid):
    d = request.get_json(silent=True) or {}
    conn = db()
    try:
        amt = num(d.get("amount"), "Amount received", True)
        pdate = dt(d.get("paid_date"), "Payment date", True)
        no = int(d.get("installment_no"))
    except (ValueError, TypeError) as ex:
        return err(str(ex) if isinstance(ex, ValueError) else "Select the installment being paid.")
    if amt <= 0:
        return err("Amount must be more than zero.")
    if F.parse_date(pdate) > date.today():
        return err("Payment date cannot be in the future.")
    token = txt(d.get("token"), 60)
    conn.execute("BEGIN IMMEDIATE")
    try:
        c = conn.execute("SELECT * FROM customers WHERE id=? AND is_deleted=0", (cid,)).fetchone()
        inst = conn.execute("SELECT * FROM installments WHERE customer_id=? AND no=?", (cid, no)).fetchone()
        if not c or not inst:
            conn.rollback()
            return err("Customer or installment not found.", 404)
        if token:
            dup = conn.execute("SELECT * FROM payments WHERE token=?", (token,)).fetchone()
            if dup:
                conn.rollback()
                return jsonify(payment_id=dup["id"], receipt_no=dup["receipt_no"], duplicate_token=True), 200
        same = conn.execute("SELECT receipt_no FROM payments WHERE customer_id=? AND installment_no=? AND amount_p=? AND paid_date=? AND voided=0 AND created_at>=?",
                            (cid, no, amt, pdate, (datetime.now() - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S"))).fetchone()
        if same and not d.get("confirm_duplicate"):
            conn.rollback()
            return err(f"The same amount was already saved for this installment today (receipt {same['receipt_no']}). Confirm if this is a second payment.", 409, duplicate=True)
        plan = conn.execute("SELECT balance_p FROM plans WHERE customer_id=?", (cid,)).fetchone()
        paid = conn.execute("SELECT COALESCE(SUM(amount_p),0) FROM payments WHERE customer_id=? AND voided=0", (cid,)).fetchone()[0]
        if amt > plan["balance_p"] - paid:
            conn.rollback()
            return err(f"Amount is more than the remaining balance (Rs. {(plan['balance_p'] - paid) / 100:,.2f}).")
        rno = next_receipt(conn)
        cur = conn.execute("INSERT INTO payments(customer_id,installment_no,amount_p,paid_date,receipt_no,remarks,token,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                           (cid, no, amt, pdate, rno, txt(d.get("remarks"), 200), token, g.user["username"], now()))
        log("payment_collected", "payment", cur.lastrowid, f"{c['name']} - installment {no} - Rs {amt / 100:,.2f} - {rno}")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return jsonify(payment_id=cur.lastrowid, receipt_no=rno, customer=full_customer(conn, cid)), 201


@app.post("/api/payments/<int:pid>/void")
@login_required("admin")
def void_payment(pid):
    d = request.get_json(silent=True) or {}
    conn = db()
    p = conn.execute("SELECT * FROM payments WHERE id=? AND voided=0", (pid,)).fetchone()
    if not p:
        return err("Payment not found or already cancelled.", 404)
    reason = txt(d.get("reason"), 300)
    if not reason or str(d.get("confirm", "")).strip() != p["receipt_no"]:
        return err("Enter the receipt number to confirm and give a reason.")
    conn.execute("UPDATE payments SET voided=1, void_reason=?, voided_by=?, voided_at=? WHERE id=?", (reason, g.user["username"], now(), pid))
    log("payment_voided", "payment", pid, f"{p['receipt_no']} Rs {p['amount_p'] / 100:,.2f} - reason: {reason} (record kept)")
    conn.commit()
    return jsonify(ok=True, customer=full_customer(conn, p["customer_id"]))


def receipt_data(conn, pid):
    p = conn.execute("SELECT p.*, c.name, c.cnic, c.phone, c.sr_no, s.item FROM payments p JOIN customers c ON c.id=p.customer_id JOIN sales s ON s.customer_id=c.id WHERE p.id=?", (pid,)).fetchone()
    if not p:
        return None
    bal = conn.execute("SELECT balance_p, months FROM plans WHERE customer_id=?", (p["customer_id"],)).fetchone()
    paid_upto = conn.execute("SELECT COALESCE(SUM(amount_p),0) FROM payments WHERE customer_id=? AND voided=0 AND id<=?", (p["customer_id"], pid)).fetchone()[0]
    return {"id": p["id"], "receipt_no": p["receipt_no"], "paid_date": p["paid_date"], "amount": F.to_rs(p["amount_p"]), "installment_no": p["installment_no"],
            "months": bal["months"], "customer": p["name"], "cnic": p["cnic"], "phone": p["phone"], "sr_no": p["sr_no"], "item": p["item"],
            "remaining_after": F.to_rs(bal["balance_p"] - paid_upto), "remarks": p["remarks"], "voided": bool(p["voided"]), "received_by": p["created_by"],
            "business": setting("business_name"), "address": setting("business_address"), "business_phone": setting("business_phone")}


@app.get("/api/payments/<int:pid>")
@login_required()
def get_receipt(pid):
    r = receipt_data(db(), pid)
    return jsonify(r) if r else err("Receipt not found.", 404)


# ----------------------------------------------------------------- installments / overdue
@app.get("/api/installments")
@login_required()
def all_installments():
    today = today_()
    status, month, q = request.args.get("status") or "", request.args.get("month") or "", (request.args.get("q") or "").strip().lower()
    pay = {}
    for r in db().execute("SELECT customer_id, installment_no, SUM(amount_p) a, MAX(paid_date) d FROM payments WHERE voided=0 GROUP BY 1,2"):
        pay[(r["customer_id"], r["installment_no"])] = (r["a"], r["d"])
    out = []
    for r in db().execute("SELECT i.*, c.name, c.sr_no, c.phone FROM installments i JOIN customers c ON c.id=i.customer_id WHERE c.is_deleted=0 ORDER BY i.due_date, c.sr_no"):
        if month and not r["due_date"].startswith(month):
            continue
        if q and q not in (r["name"] or "").lower() and q not in str(r["phone"] or ""):
            continue
        paid, dpaid = pay.get((r["customer_id"], r["no"]), (0, None))
        st = F.installment_status(F.parse_date(r["due_date"]), r["amount_p"], paid, today)
        if status and st.lower() != status.lower():
            continue
        out.append({"customer_id": r["customer_id"], "sr_no": r["sr_no"], "name": r["name"], "phone": r["phone"], "no": r["no"], "due_date": r["due_date"],
                    "amount": F.to_rs(r["amount_p"]), "paid": F.to_rs(paid), "left": F.to_rs(max(0, r["amount_p"] - paid)), "date_paid": dpaid, "status": st})
    return jsonify(total=len(out), rows=out[:1500], truncated=len(out) > 1500)


def overdue_rows(conn, today=None):
    today = today or today_()
    pay = {}
    for r in conn.execute("SELECT customer_id, installment_no, SUM(amount_p) a FROM payments WHERE voided=0 GROUP BY 1,2"):
        pay[(r["customer_id"], r["installment_no"])] = r["a"]
    agg = {}
    for r in conn.execute("SELECT i.*, c.name, c.sr_no, c.phone FROM installments i JOIN customers c ON c.id=i.customer_id WHERE c.is_deleted=0 AND i.due_date<? ORDER BY i.due_date", (today.isoformat(),)):
        paid = pay.get((r["customer_id"], r["no"]), 0)
        if F.installment_status(F.parse_date(r["due_date"]), r["amount_p"], paid, today) == "Paid":
            continue
        a = agg.setdefault(r["customer_id"], {"customer_id": r["customer_id"], "sr_no": r["sr_no"], "name": r["name"], "phone": r["phone"], "count": 0, "amount_p": 0, "oldest": r["due_date"]})
        a["count"] += 1
        a["amount_p"] += max(0, r["amount_p"] - paid)
    out = []
    for a in agg.values():
        a["amount"] = F.to_rs(a.pop("amount_p"))
        a["days_overdue"] = (today - F.parse_date(a["oldest"])).days
        out.append(a)
    return sorted(out, key=lambda x: -x["days_overdue"])


@app.get("/api/overdue")
@login_required()
def overdue():
    rows = overdue_rows(db())
    return jsonify(rows=rows, total_amount=round(sum(r["amount"] for r in rows), 2))


# ----------------------------------------------------------------- dashboard
def dashboard_data(conn, today=None):
    today = today or today_()
    cs = load_customers(conn, today)
    S = lambda k: sum((c[k] or 0) for c in cs)
    invest = S("cash_price_p")
    received = S("received_total_p")
    grace = int(setting("grace_day") or 5)
    still = S("month_still_p")
    status = "ALL RECEIVED" if still <= 0 else (f"PENDING - until day {grace}" if today.day <= grace else f"OVERDUE - after day {grace}")
    stats = {"total_customers": len(cs), "total_financed": F.to_rs(S("balance_p")), "total_received": F.to_rs(received),
             "total_remaining": F.to_rs(S("remaining_p")), "total_investment": F.to_rs(invest), "monthly_revenue": F.to_rs(S("monthly_p")),
             "money_in_market": F.to_rs(invest - received), "due_this_month": F.to_rs(S("month_due_p")), "received_this_month": F.to_rs(S("month_received_p")),
             "still_to_receive": F.to_rs(still), "month_status": status, "grace_day": grace}
    mo = today.strftime("%Y-%m")
    exp = conn.execute("SELECT COALESCE(SUM(i.amount_p),0) FROM installments i JOIN customers c ON c.id=i.customer_id WHERE c.is_deleted=0 AND substr(i.due_date,1,7)=?", (mo,)).fetchone()[0]
    stats["expected_this_month"] = F.to_rs(exp)
    # charts
    months = [F.edate(date(today.year, today.month, 1), k) for k in range(-11, 1)]
    coll = {m.strftime("%Y-%m"): 0 for m in months}
    for r in conn.execute("SELECT substr(paid_date,1,7) m, SUM(amount_p) a FROM payments p JOIN customers c ON c.id=p.customer_id WHERE voided=0 AND c.is_deleted=0 GROUP BY 1"):
        if r["m"] in coll:
            coll[r["m"]] = r["a"]
    fut = [F.edate(date(today.year, today.month, 1), k) for k in range(0, 12)]
    expm = {m.strftime("%Y-%m"): 0 for m in fut}
    for r in conn.execute("SELECT substr(i.due_date,1,7) m, SUM(i.amount_p) a FROM installments i JOIN customers c ON c.id=i.customer_id WHERE c.is_deleted=0 GROUP BY 1"):
        if r["m"] in expm:
            expm[r["m"]] = r["a"]
    top = sorted([c for c in cs if c["remaining_p"] > 0], key=lambda c: -c["remaining_p"])[:10]
    perf = {}
    for c in cs:
        perf[c["status"]] = perf.get(c["status"], 0) + 1
    charts = {"collections": [{"label": k, "value": F.to_rs(v)} for k, v in coll.items()],
              "expected": [{"label": k, "value": F.to_rs(v)} for k, v in expm.items()],
              "outstanding": [{"label": c["name"], "value": F.to_rs(c["remaining_p"])} for c in top],
              "performance": [{"label": k, "value": v} for k, v in perf.items()],
              "plans": [{"label": "Completed", "value": perf.get("Completed", 0)}, {"label": "Running", "value": len(cs) - perf.get("Completed", 0)}]}
    return {"today": today.isoformat(), "stats": stats, "charts": charts, "overdue_count": len(overdue_rows(conn, today))}


@app.get("/api/dashboard")
@login_required()
def dashboard():
    return jsonify(dashboard_data(db()))


# ----------------------------------------------------------------- agreements
@app.get("/api/agreement-terms")
@login_required()
def agreement_terms():
    with open(os.path.join(BASE, "agreement_terms.json"), encoding="utf-8") as fh:
        return jsonify(json.load(fh))


@app.post("/api/customers/<int:cid>/agreement")
@login_required("admin", "staff")
def make_agreement(cid):
    """Records that an agreement was generated and freezes the data it was generated from."""
    conn = db()
    c = full_customer(conn, cid)
    if not c or c["is_deleted"]:
        return err("Customer not found.", 404)
    n = int(setting("agreement_seq")) + 1
    conn.execute("UPDATE settings SET value=? WHERE key='agreement_seq'", (str(n),))
    no = f"AG-{date.today().year}-{n:05d}"
    snap = {k: c[k] for k in ("name", "father_name", "cnic", "phone", "address", "total_price", "advance", "balance", "months", "monthly", "first_due", "item", "sale_date")}
    conn.execute("INSERT INTO agreements(customer_id,agreement_no,generated_at,generated_by,snapshot) VALUES(?,?,?,?,?)", (cid, no, now(), g.user["username"], json.dumps(snap)))
    log("agreement_generated", "customer", cid, no)
    conn.commit()
    return jsonify(agreement_no=no)


# ----------------------------------------------------------------- documents (upload / mark)
ALLOWED_EXT = {".pdf", ".jpg", ".jpeg", ".png"}


@app.post("/api/customers/<int:cid>/documents/<key>")
@login_required("admin", "staff")
def set_document(cid, key):
    if key not in dict(DOC_KEYS):
        return err("Unknown document.", 404)
    conn = db()
    if not conn.execute("SELECT 1 FROM customers WHERE id=? AND is_deleted=0", (cid,)).fetchone():
        return err("Customer not found.", 404)
    status = request.form.get("status") or (request.get_json(silent=True) or {}).get("status")
    f = request.files.get("file")
    if f:
        ext = os.path.splitext(f.filename or "")[1].lower()
        head = f.stream.read(8)
        f.stream.seek(0)
        ok_sig = head.startswith(b"%PDF") or head.startswith(b"\xff\xd8\xff") or head.startswith(b"\x89PNG")
        if ext not in ALLOWED_EXT or not ok_sig:
            return err("Only PDF, JPG or PNG files are allowed.")
        stored = f"{cid}_{key}_{uuid.uuid4().hex}{ext}"
        f.save(os.path.join(UPLOAD_DIR, stored))
        conn.execute("INSERT INTO documents(customer_id,doc_key,status,file_name,stored_name,uploaded_at) VALUES(?,?, 'received',?,?,?) ON CONFLICT(customer_id,doc_key) DO UPDATE SET status='received', file_name=excluded.file_name, stored_name=excluded.stored_name, uploaded_at=excluded.uploaded_at",
                     (cid, key, os.path.basename(f.filename)[:120], stored, now()))
        log("document_uploaded", "customer", cid, key)
    elif status in ("received", "pending"):
        conn.execute("INSERT INTO documents(customer_id,doc_key,status) VALUES(?,?,?) ON CONFLICT(customer_id,doc_key) DO UPDATE SET status=excluded.status", (cid, key, status))
        log("document_marked", "customer", cid, f"{key}={status}")
    else:
        return err("Nothing to save.")
    conn.commit()
    return jsonify(customer=full_customer(conn, cid))


@app.get("/api/customers/<int:cid>/documents/<key>/file")
@login_required()
def get_document(cid, key):
    r = db().execute("SELECT * FROM documents WHERE customer_id=? AND doc_key=? AND stored_name IS NOT NULL", (cid, key)).fetchone()
    if not r:
        abort(404)
    return send_file(os.path.join(UPLOAD_DIR, os.path.basename(r["stored_name"])), download_name=r["file_name"])


# ----------------------------------------------------------------- users / settings / logs
@app.get("/api/users")
@login_required("admin")
def users_list():
    return jsonify(rows=[dict(r) for r in db().execute("SELECT id,username,full_name,role,active,last_login,created_at FROM users ORDER BY id")])


@app.post("/api/users")
@login_required("admin")
def users_create():
    d = request.get_json(silent=True) or {}
    u = str(d.get("username", "")).strip().lower()
    if not re.fullmatch(r"[a-z0-9_.]{3,30}", u):
        return err("Username: 3-30 letters, numbers, dot or underscore.")
    if d.get("role") not in ROLES:
        return err("Invalid role.")
    if not valid_password(d.get("password")):
        return err("Password must be at least 8 characters with letters and numbers.")
    try:
        db().execute("INSERT INTO users(username,full_name,password_hash,role,must_change,created_at) VALUES(?,?,?,?,1,?)",
                     (u, txt(d.get("full_name"), 80), generate_password_hash(d["password"]), d["role"], now()))
    except sqlite3.IntegrityError:
        return err("That username already exists.")
    log("user_created", "user", u, d["role"])
    db().commit()
    return jsonify(ok=True), 201


@app.put("/api/users/<int:uid>")
@login_required("admin")
def users_update(uid):
    d = request.get_json(silent=True) or {}
    conn = db()
    u = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not u:
        return err("User not found.", 404)
    role = d.get("role", u["role"])
    active = int(bool(d.get("active", u["active"])))
    if role not in ROLES:
        return err("Invalid role.")
    if uid == g.user["id"] and (role != "admin" or not active):
        return err("You cannot remove your own administrator access.")
    conn.execute("UPDATE users SET role=?, active=?, full_name=? WHERE id=?", (role, active, txt(d.get("full_name"), 80) or u["full_name"], uid))
    if d.get("password"):
        if not valid_password(d["password"]):
            return err("Password must be at least 8 characters with letters and numbers.")
        conn.execute("UPDATE users SET password_hash=?, must_change=1 WHERE id=?", (generate_password_hash(d["password"]), uid))
    log("user_updated", "user", u["username"], f"role={role} active={active}{' password reset' if d.get('password') else ''}")
    conn.commit()
    return jsonify(ok=True)


@app.get("/api/settings")
@login_required()
def get_settings():
    return jsonify({k: setting(k) for k in ("business_name", "business_address", "business_phone", "grace_day", "max_plan_months")})


@app.put("/api/settings")
@login_required("admin")
def put_settings():
    d = request.get_json(silent=True) or {}
    for k in ("business_name", "business_address", "business_phone", "grace_day", "max_plan_months"):
        if k in d:
            v = str(d[k]).strip()
            if k == "grace_day" and not (v.isdigit() and 1 <= int(v) <= 28):
                return err("Grace day must be 1 to 28.")
            if k == "max_plan_months" and not (v.isdigit() and 1 <= int(v) <= 60):
                return err("Maximum plan months must be 1 to 60.")
            db().execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (k, v[:200]))
    log("settings_changed", "settings", "", json.dumps({k: d[k] for k in d if k in DEFAULT_SETTINGS}))
    db().commit()
    return jsonify(ok=True)


@app.get("/api/logs")
@login_required("admin")
def get_logs():
    lim = min(1000, int(request.args.get("limit", 200)))
    q = (request.args.get("q") or "").strip()
    sql, args = "SELECT * FROM activity_logs", []
    if q:
        sql += " WHERE action LIKE ? OR username LIKE ? OR details LIKE ?"
        args = [f"%{q}%"] * 3
    return jsonify(rows=[dict(r) for r in db().execute(sql + " ORDER BY id DESC LIMIT ?", args + [lim])])


# ----------------------------------------------------------------- backup / restore
_backup_lock = threading.Lock()


def make_backup(kind="manual"):
    with _backup_lock:
        name = f"khantrade_{kind}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
        path = os.path.join(BACKUP_DIR, name)
        src, dst = sqlite3.connect(DB_PATH), sqlite3.connect(path)
        src.backup(dst)
        dst.close()
        src.close()
        autos = sorted(f for f in os.listdir(BACKUP_DIR) if "_auto_" in f)
        for old in autos[:-30]:  # keep the latest 30 automatic backups
            os.remove(os.path.join(BACKUP_DIR, old))
        return name


def auto_backup_loop():
    while True:
        try:
            latest = max([os.path.getmtime(os.path.join(BACKUP_DIR, f)) for f in os.listdir(BACKUP_DIR) if "_auto_" in f] or [0])
            if time.time() - latest > 24 * 3600:
                make_backup("auto")
        except Exception as ex:  # never crash the app because of a backup problem
            print("auto-backup problem:", ex)
        time.sleep(3600)


@app.get("/api/backups")
@login_required("admin")
def backups_list():
    rows = [{"name": f, "size": os.path.getsize(os.path.join(BACKUP_DIR, f)), "modified": datetime.fromtimestamp(os.path.getmtime(os.path.join(BACKUP_DIR, f))).strftime("%Y-%m-%d %H:%M")}
            for f in sorted(os.listdir(BACKUP_DIR), reverse=True) if f.endswith(".db")]
    return jsonify(rows=rows)


@app.post("/api/backups")
@login_required("admin")
def backups_make():
    name = make_backup("manual")
    log("backup_created", "backup", name)
    db().commit()
    return jsonify(name=name), 201


@app.get("/api/backups/<name>")
@login_required("admin")
def backups_get(name):
    p = os.path.join(BACKUP_DIR, os.path.basename(name))
    if not os.path.isfile(p):
        abort(404)
    return send_file(p, as_attachment=True)


def restore_from(path):
    t = sqlite3.connect(path)
    try:
        try:
            ok = t.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        except sqlite3.DatabaseError:
            raise ValueError("This is not a valid KHAN TRADE backup.")
        tables = {r[0] for r in t.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        need = {"customers", "payments", "installments", "users", "plans", "sales"}
        if not ok or not need <= tables:
            raise ValueError("This is not a valid KHAN TRADE backup.")
        if t.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND active=1").fetchone()[0] == 0:
            raise ValueError("Backup has no active administrator; refusing to restore.")
    finally:
        t.close()
    safety = make_backup("before_restore")
    src, dst = sqlite3.connect(path), sqlite3.connect(DB_PATH)
    src.backup(dst)
    src.close()
    dst.close()
    return safety


@app.post("/api/restore")
@login_required("admin")
def restore():
    name = request.form.get("name")
    f = request.files.get("file")
    if str(request.form.get("confirm", "")).strip().upper() != "RESTORE":
        return err("Type RESTORE to confirm. This replaces ALL current data with the backup.")
    if f:
        tmp = os.path.join(TMP_DIR, f"restore_{uuid.uuid4().hex}.db")
        f.save(tmp)
    elif name:
        tmp = os.path.join(BACKUP_DIR, os.path.basename(name))
        if not os.path.isfile(tmp):
            return err("Backup not found.", 404)
    else:
        return err("Choose a backup.")
    try:
        safety = restore_from(tmp)
    except ValueError as ex:
        return err(str(ex))
    finally:
        if f and os.path.exists(tmp):
            os.remove(tmp)
    c = connect()
    c.execute("INSERT INTO activity_logs(ts,user_id,username,action,entity,entity_id,details) VALUES(?,?,?,?,?,?,?)",
              (now(), session.get("uid"), session.get("username"), "database_restored", "backup", name or "uploaded file", f"safety copy: {safety}"))
    c.commit()
    c.close()
    return jsonify(ok=True, safety_backup=safety)


# ----------------------------------------------------------------- pages
@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


import reports  # noqa: E402  (registers report / export / receipt-pdf / import routes)
reports.register(app, globals())
import reminders  # noqa: E402
reminders.register(app, globals())

if __name__ == "__main__":
    init_db()
    if len(sys.argv) > 1 and sys.argv[1] == "reset-admin":
        pw = secrets.token_urlsafe(9)
        c = connect()
        c.execute("UPDATE users SET password_hash=?, must_change=1, active=1 WHERE username='admin'", (generate_password_hash(pw),))
        c.commit()
        print("admin password reset ->", pw)
        sys.exit(0)
    threading.Thread(target=auto_backup_loop, daemon=True).start()
    host = os.environ.get("KT_HOST", "127.0.0.1")
    print(f"KHAN TRADE running on http://{host}:{os.environ.get('KT_PORT', 5000)}")
    app.run(host=host, port=int(os.environ.get("KT_PORT", 5000)), debug=False)
