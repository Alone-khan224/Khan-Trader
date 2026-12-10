"""Installment reminders by WhatsApp and SMS.

No paid service is needed: each reminder is a link that opens WhatsApp (wa.me) or the phone's
SMS app with the message already typed. The staff member presses Send. Every click is logged.
(Automatic sending would need a WhatsApp Business API or an SMS gateway account - not included.)
"""
import re
from datetime import date, timedelta
from urllib.parse import quote
from flask import request, jsonify
import finance as F

DEFAULT_TPL = {
    "en": {
        "upcoming": "Assalam o Alaikum {name}, a friendly reminder from {business}: your installment no. {inst_no} for {item} of Rs. {amount} is due on {due_date}. Please pay on time. Thank you.",
        "overdue": "Assalam o Alaikum {name}, your installment payment of Rs. {amount} for {item} ({count} overdue, oldest due {due_date}) is pending at {business}. Please pay as soon as possible. If you have already paid, please ignore this message.",
    },
    "ur": {
        "upcoming": "السلام علیکم {name}، {business} کی طرف سے یاد دہانی: آپ کی {item} کی قسط نمبر {inst_no} مبلغ {amount} روپے {due_date} کو واجب الادا ہے۔ براہ کرم بروقت ادائیگی کریں۔ شکریہ۔",
        "overdue": "السلام علیکم {name}، آپ کی {item} کی {count} قسط/اقساط مبلغ {amount} روپے واجب الادا ہیں (پرانی تاریخ {due_date})۔ براہ کرم جلد از جلد ادائیگی کریں۔ اگر آپ ادائیگی کر چکے ہیں تو اس پیغام کو نظر انداز کریں۔ شکریہ۔",
    },
}


def normalize_pk_mobile(raw):
    """Any common way of writing a Pakistani mobile number -> '923XXXXXXXXX', or None (landline / invalid)."""
    d = re.sub(r"\D", "", str(raw or ""))
    if d.startswith("0092"):
        d = d[4:]
    elif d.startswith("92") and len(d) == 12:
        d = d[2:]
    elif d.startswith("0") and len(d) == 11:
        d = d[1:]
    return "92" + d if re.fullmatch(r"3\d{9}", d) else None


def fill(tpl, vals):
    return re.sub(r"\{(\w+)\}", lambda m: str(vals.get(m.group(1), m.group(0))), tpl)


def build_rows(conn, today, window, lang, templates, business):
    horizon = (today + timedelta(days=window)).isoformat()
    paid = {(r["customer_id"], r["installment_no"]): r["a"] for r in
            conn.execute("SELECT customer_id, installment_no, SUM(amount_p) a FROM payments WHERE voided=0 GROUP BY 1,2")}
    last = {}
    for r in conn.execute("SELECT customer_id, sent_at, channel FROM reminders ORDER BY id"):
        last[r["customer_id"]] = f"{r['sent_at'][:10]} ({r['channel']})"
    per = {}
    for r in conn.execute("""SELECT i.customer_id, i.no, i.due_date, i.amount_p, c.name, c.sr_no, c.phone, s.item
                             FROM installments i JOIN customers c ON c.id=i.customer_id JOIN sales s ON s.customer_id=c.id
                             WHERE c.is_deleted=0 AND i.due_date<=? ORDER BY i.due_date, i.no""", (horizon,)):
        p = paid.get((r["customer_id"], r["no"]), 0)
        due = F.parse_date(r["due_date"])
        if F.installment_status(due, r["amount_p"], p, today) == "Paid":
            continue
        per.setdefault(r["customer_id"], {"r": r, "items": []})["items"].append((r["no"], r["due_date"], max(0, r["amount_p"] - p), due < today))
    out = []
    for cid, d in per.items():
        r, items = d["r"], d["items"]
        over = [x for x in items if x[3]]
        if over:
            kind, first = "overdue", over[0]
            amount, count = sum(x[2] for x in over), len(over)
        else:
            kind, first = "upcoming", items[0]
            amount, count = first[2], 1
        vals = {"name": r["name"].strip(), "business": business, "item": r["item"] or "item", "amount": F.fmt0(amount),
                "due_date": F.parse_date(first[1]).strftime("%d/%m/%Y"), "inst_no": first[0], "count": count}
        msg = fill(templates[lang][kind], vals)
        intl = normalize_pk_mobile(r["phone"])
        out.append({"customer_id": cid, "sr_no": r["sr_no"], "name": r["name"], "phone": r["phone"], "phone_intl": f"+{intl}" if intl else None,
                    "kind": kind, "inst_no": first[0], "due_date": first[1], "amount": F.to_rs(amount), "count": count, "message": msg,
                    "wa_url": f"https://wa.me/{intl}?text={quote(msg, safe='')}" if intl else None,
                    "sms_url": f"sms:+{intl}?&body={quote(msg, safe='')}" if intl else None,
                    "last_reminder": last.get(cid), "days": (F.parse_date(first[1]) - today).days})
    out.sort(key=lambda x: (x["kind"] != "overdue", x["days"]))
    return out


def register(app, ns):
    db, err, log, setting = ns["db"], ns["err"], ns["log"], ns["setting"]
    login_required = ns["login_required"]

    def templates():
        t = {lg: dict(v) for lg, v in DEFAULT_TPL.items()}
        for lg in t:
            for kind in t[lg]:
                r = db().execute("SELECT value FROM settings WHERE key=?", (f"tpl_{kind}_{lg}",)).fetchone()
                if r and r["value"].strip():
                    t[lg][kind] = r["value"]
        return t

    @app.get("/api/reminders")
    @login_required()
    def reminders_list():
        try:
            window = max(0, min(60, int(request.args.get("window", 3))))
        except ValueError:
            return err("Invalid window.")
        lang = request.args.get("lang", "en")
        if lang not in ("en", "ur"):
            return err("Language must be en or ur.")
        rows = build_rows(db(), date.today(), window, lang, templates(), setting("business_name"))
        return jsonify(rows=rows, total=len(rows), no_mobile=sum(1 for r in rows if not r["phone_intl"]))

    @app.post("/api/reminders/log")
    @login_required("admin", "staff")
    def reminders_log():
        d = request.get_json(silent=True) or {}
        ch = d.get("channel")
        if ch not in ("whatsapp", "sms"):
            return err("Channel must be whatsapp or sms.")
        c = db().execute("SELECT name FROM customers WHERE id=? AND is_deleted=0", (d.get("customer_id"),)).fetchone()
        if not c:
            return err("Customer not found.", 404)
        db().execute("INSERT INTO reminders(customer_id,installment_no,channel,sent_at,sent_by) VALUES(?,?,?,?,?)",
                     (d["customer_id"], d.get("installment_no"), ch, ns["now"](), ns["session"].get("username")))
        log("reminder_sent", "customer", d["customer_id"], f"{c['name']} via {ch}, installment {d.get('installment_no')}")
        db().commit()
        return jsonify(ok=True)

    @app.get("/api/reminders/templates")
    @login_required()
    def tpl_get():
        return jsonify(templates=templates(), defaults=DEFAULT_TPL)

    @app.put("/api/reminders/templates")
    @login_required("admin")
    def tpl_put():
        d = (request.get_json(silent=True) or {}).get("templates") or {}
        for lg in ("en", "ur"):
            for kind in ("upcoming", "overdue"):
                v = str((d.get(lg) or {}).get(kind, "")).strip()
                if len(v) > 600:
                    return err("Message is too long (600 characters maximum).")
                db().execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (f"tpl_{kind}_{lg}", v))
        log("reminder_templates_changed", "settings", "", "")
        db().commit()
        return jsonify(ok=True)
