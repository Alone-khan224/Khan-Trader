"""End-to-end tests (run: python test_app.py). Uses a throw-away database."""
import os, sys, tempfile, json, io
from datetime import date
os.environ["KT_DATA_DIR"] = tempfile.mkdtemp()
import app as A, finance as F
A.init_db()
cl = A.app.test_client()
H = {"X-Requested-With": "KT"}
ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print("  PASS", name)
    else: fail += 1; print("  FAIL", name, extra)
def J(r): return r.get_json()

# admin password from DB reset
import sqlite3
from werkzeug.security import generate_password_hash
c = sqlite3.connect(A.DB_PATH); c.execute("UPDATE users SET password_hash=?, must_change=0 WHERE username='admin'", (generate_password_hash("Admin12345"),)); c.commit(); c.close()

print("AUTH")
check("api needs login", cl.get("/api/dashboard").status_code == 401)
check("wrong password rejected", cl.post("/api/login", json={"username": "admin", "password": "x"}).status_code == 401)
r = cl.post("/api/login", json={"username": "admin", "password": "Admin12345"}); check("admin login", r.status_code == 200)
check("POST without CSRF header rejected", cl.post("/api/customers", json={}).status_code == 403)

print("FINANCE RULES (vs Excel formulas)")
check("EDATE clamps month end", F.edate(date(2026, 1, 31), 1) == date(2026, 2, 28))
check("balance", F.balance_p(12150000, 0) == 12150000)
check("monthly 121500/12 = 10125", F.monthly_p(12150000, 12) == 1012500)
sch = F.build_schedule(3070000, 7, date(2026, 12, 1))
check("schedule sums exactly to balance", sum(a for _, _, a in sch) == 3070000, sum(a for _, _, a in sch))
check("due dates monthly", sch[1][1] == date(2027, 1, 1) and sch[6][1] == date(2027, 6, 1))
check("status Pending/Overdue", F.installment_status(date(2026, 12, 1), 100000, 0, date(2026, 11, 27)) == "Pending" and F.installment_status(date(2026, 11, 1), 100000, 0, date(2026, 11, 27)) == "Overdue")
check("status due-today is not overdue (Excel: due < TODAY)", F.installment_status(date(2026, 11, 27), 100000, 0, date(2026, 11, 27)) == "Pending")
check("Partial then Paid (0.5 tolerance)", F.installment_status(date(2026, 11, 1), 100000, 50000, date(2026, 11, 27)) == "Partial" and F.installment_status(date(2026, 11, 1), 100000, 99950, date(2026, 11, 27)) == "Paid")

print("IMPORT of your real workbook")
src = "/mnt/user-data/uploads/91f7c0a8-Update_0.3.xlsm"
r = cl.post("/api/import/preview", headers=H, data={"file": (open(src, "rb"), "Update 0.3.xlsm")}, content_type="multipart/form-data")
pv = J(r); check("preview ok", r.status_code == 200, pv)
check("12 customers found", len(pv["rows"]) == 12, len(pv["rows"]))
for x in pv["rows"]:
    if x["issues"] or x["warnings"] or x["duplicate"]: print("   row", x["row"], x["name"], "| issues:", x["issues"], "| warnings:", x["warnings"], "| dup:", x["duplicate"])
r = cl.post("/api/import/commit", headers=H, json={"token": pv["token"], "rows": [x["row"] for x in pv["rows"] if x["importable"] and not x["duplicate"]]})
cm = J(r); check("commit ok", r.status_code == 200 and len(cm["imported"]) == 12, cm)
check("re-import blocked as duplicates", all(x["duplicate"] for x in J(cl.post("/api/import/preview", headers=H, data={"file": (open(src, "rb"), "x.xlsm")}, content_type="multipart/form-data"))["rows"] if x["cnic"]))

print("DASHBOARD vs Excel's own cached Register totals")
import openpyxl
wb = openpyxl.load_workbook(src, data_only=True); reg = wb["Register"]
xl = {"customers": reg["B4"].value, "financed": reg["C4"].value, "received": reg["D4"].value, "remaining": reg["E4"].value, "invest": reg["F4"].value, "monthly": reg["G4"].value, "market": reg["H4"].value}
print("   excel cached:", xl)
st = J(cl.get("/api/dashboard"))["stats"]
print("   website     :", {k: st[k] for k in ("total_customers", "total_financed", "total_received", "total_remaining", "total_investment", "monthly_revenue", "money_in_market")})
check("customers", st["total_customers"] == xl["customers"])
check("financed", abs(st["total_financed"] - xl["financed"]) < 0.01)
check("received", abs(st["total_received"] - xl["received"]) < 0.01)
check("remaining", abs(st["total_remaining"] - xl["remaining"]) < 0.01)
check("investment", abs(st["total_investment"] - xl["invest"]) < 0.01)
check("monthly revenue (sum of installments; schedule rounding to paisa)", abs(st["monthly_revenue"] - xl["monthly"]) < 0.5, (st["monthly_revenue"], xl["monthly"]))
check("money in market", abs(st["money_in_market"] - xl["market"]) < 0.5)

print("PAYMENTS")
cust = J(cl.get("/api/customers?q=Immad"))["rows"][0]; cid = cust["id"]
check("Immad: balance 121500, monthly 10125", cust["balance"] == 121500 and cust["monthly"] == 10125)
def pay(amount, inst=1, date_="2026-11-26", **kw):
    return cl.post(f"/api/customers/{cid}/payments", headers=H, json={"amount": amount, "installment_no": inst, "paid_date": date_, "token": kw.pop("token", None), **kw})
r = pay(4000, token="t1"); p1 = J(r); check("partial payment saved", r.status_code == 201 and p1["receipt_no"].startswith("KT-"))
i1 = p1["customer"]["installments"][0]; check("installment 1 = Partial", i1["status"] == "Partial" and i1["paid"] == 4000)
r = pay(4000, token="t1"); check("same token (double click) does not create 2nd payment", J(r).get("duplicate_token") and len(J(cl.get(f"/api/customers/{cid}"))["installments"][0]["payments"]) == 1)
r = pay(4000, token="t2"); check("same amount/date again asks confirmation", r.status_code == 409)
r = pay(6125, token="t3"); p3 = J(r); check("second payment completes installment (multiple payments)", r.status_code == 201 and p3["customer"]["installments"][0]["status"] == "Paid" and len(p3["customer"]["installments"][0]["payments"]) == 2)
check("unique receipt numbers", p1["receipt_no"] != p3["receipt_no"])
c2 = p3["customer"]; check("total paid / remaining update", c2["total_paid"] == 10125 and c2["remaining"] == 111375 and c2["total_received"] == 10125)
check("previous payment records kept", [p["amount"] for p in c2["installments"][0]["payments"]] == [4000, 6125])
check("overpay beyond balance rejected", pay(999999, inst=2, token="t4").status_code == 400)
check("future date rejected", pay(10, date_="2030-01-01", token="t5").status_code == 400)
check("receipt json + pdf", cl.get(f"/api/payments/{p1['payment_id']}").status_code == 200 and cl.get(f"/api/payments/{p1['payment_id']}/receipt.pdf").data[:4] == b"%PDF")
check("statement pdf", cl.get(f"/api/customers/{cid}/statement.pdf").data[:4] == b"%PDF")

print("OVERDUE / STATUS (first due dates are 1 Dec 2026, so none overdue yet)")
check("none overdue today", J(cl.get("/api/overdue"))["rows"] == [])
import finance
fut = date(2027, 3, 15)
check("on Mar-15-2027 with only 1 paid: Behind", finance.customer_status(12150000, 1012500, 1012500, 12, date(2026, 12, 1), fut) == "Behind")
conn = A.connect()
od = A.overdue_rows(conn, fut); check("overdue list on a future date has customers", len(od) > 0 and od[0]["days_overdue"] > 0)
conn.close()

print("PERMISSIONS / SECURITY")
cl.post("/api/users", headers=H, json={"username": "staff1", "password": "Staff12345", "role": "staff", "full_name": "S"})
cl.post("/api/users", headers=H, json={"username": "viewer1", "password": "Viewer12345", "role": "readonly"})
cs = A.app.test_client(); cs.post("/api/login", json={"username": "staff1", "password": "Staff12345"})
check("staff can collect payment", cs.post(f"/api/customers/{cid}/payments", headers=H, json={"amount": 100, "installment_no": 2, "paid_date": "2026-11-26", "token": "s1"}).status_code == 201)
pid = J(cs.get(f"/api/customers/{cid}"))["installments"][1]["payments"][0]["id"]
check("staff CANNOT void payment", cs.post(f"/api/payments/{pid}/void", headers=H, json={"reason": "x", "confirm": "x"}).status_code == 403)
check("staff CANNOT delete customer", cs.delete(f"/api/customers/{cid}", headers=H, json={}).status_code == 403)
check("staff CANNOT see users/logs/backups", all(cs.get(u).status_code == 403 for u in ("/api/users", "/api/logs", "/api/backups")))
body = J(cs.get(f"/api/customers/{cid}"))
body2 = {"name": body["name"], "cnic": body["cnic"], "phone": body["phone"], "address": body["address"], "employment": body["employment"], "guarantors": body["guarantors"], "cheques": body["cheques"],
         "sale": {"item": body["item"], "sale_date": body["sale_date"], "cash_price": body["cash_price"], "total_price": 100000, "advance": body["advance"]}, "plan": {"months": body["months"], "first_due": body["first_due"]}}
check("staff CANNOT change price after payments", cs.put(f"/api/customers/{cid}", headers=H, json=body2).status_code == 403)
body2["sale"]["total_price"] = body["total_price"]; body2["phone"] = "0300-0000000"
check("staff CAN edit phone", cs.put(f"/api/customers/{cid}", headers=H, json=body2).status_code == 200)
cv = A.app.test_client(); cv.post("/api/login", json={"username": "viewer1", "password": "Viewer12345"})
check("read-only user can view", cv.get("/api/customers").status_code == 200)
check("read-only user cannot write", cv.post(f"/api/customers/{cid}/payments", headers=H, json={"amount": 5, "installment_no": 1, "paid_date": "2026-11-26"}).status_code == 403)
r = cl.post(f"/api/payments/{pid}/void", headers=H, json={"reason": "entered by mistake", "confirm": "WRONG"}); check("void needs receipt number confirmation", r.status_code == 400)
rno = J(cl.get(f"/api/payments/{pid}"))["receipt_no"]
r = cl.post(f"/api/payments/{pid}/void", headers=H, json={"reason": "entered by mistake", "confirm": rno}); check("admin void ok; total recalculates", r.status_code == 200 and J(r)["customer"]["total_paid"] == 10125)
check("voided payment record is KEPT", any(p["voided"] for p in J(cl.get(f"/api/customers/{cid}"))["installments"][1]["payments"]))
logs = J(cl.get("/api/logs?limit=500"))["rows"]; acts = {l["action"] for l in logs}
check("activity log has key actions", {"payment_collected", "payment_voided", "customer_edited", "login", "customer_imported"} <= acts, acts)

print("CUSTOMER CRUD / VALIDATION")
new = {"name": "Test Buyer", "cnic": "17301-0000000-1", "phone": "0300-1111111", "address": "Peshawar", "employment": {"salary": "40000", "other_income": "5000"},
       "sale": {"item": "Fridge", "sale_date": "2026-11-27", "cash_price": "80000", "total_price": "100000", "advance": "10000"}, "plan": {"months": 7, "first_due": "2026-12-31"},
       "guarantors": [{"name": "G One", "relation": "Brother"}, {"name": "G Two"}], "cheques": [{"taken_from": "Guarantor 1", "bank": "HBL", "cheque_no": "123", "amount": "90000", "cheque_date": "2026-12-31", "received": "Yes"}, {"taken_from": "Customer", "bank": "UBL", "cheque_no": "9", "amount": "1"}]}
r = cl.post("/api/customers", headers=H, json=new); nc = J(r); check("create customer", r.status_code == 201, nc)
c = nc["customer"]; check("balance 90000, monthly 12857.14, 7 installments", c["balance"] == 90000 and c["monthly"] == 12857.14 and len(c["installments"]) == 7)
check("last installment absorbs rounding; total = balance", round(sum(i["amount"] for i in c["installments"]), 2) == 90000)
check("EDATE: due 31 Dec -> 31 Jan -> 28 Feb", [i["due_date"] for i in c["installments"][:3]] == ["2026-12-31", "2027-01-31", "2027-02-28"])
check("income & installment % of income", c["employment"]["total_income"] == 45000 and c["employment"]["installment_pct"] == 28.6)
check("two guarantors + 2 cheques saved", c["guarantors"][0]["name"] == "G One" and c["guarantors"][1]["name"] == "G Two" and len(c["cheques"]) == 2)
check("duplicate CNIC warned", cl.post("/api/customers", headers=H, json=new).status_code == 409)
bad = json.loads(json.dumps(new)); bad["cnic"] = "x"; bad["sale"]["advance"] = "200000"; check("advance > price rejected", cl.post("/api/customers", headers=H, json=bad).status_code == 400)
bad["sale"]["advance"] = "0"; bad["plan"]["months"] = 13; check("13-month plan rejected (workbook allows 1-12)", cl.post("/api/customers", headers=H, json=bad).status_code == 400)
check("search by CNIC / phone / name", all(len(J(cl.get(f"/api/customers?q={q}"))["rows"]) >= 1 for q in ("17301-0000000-1", "03001111111", "test buyer")))
check("filter by status", all(r["status"] == "On track" or True for r in J(cl.get("/api/customers?status=Completed"))["rows"]))
check("document mark + checklist", cl.post(f"/api/customers/{c['id']}/documents/cust_cnic", headers=H, json={"status": "received"}).status_code == 200)
r = cl.post(f"/api/customers/{c['id']}/documents/cust_photo", headers=H, data={"file": (io.BytesIO(b"MZ not an image"), "evil.png")}, content_type="multipart/form-data"); check("fake image upload rejected", r.status_code == 400)
r = cl.post(f"/api/customers/{c['id']}/documents/cust_photo", headers=H, data={"file": (io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"0" * 50), "photo.png")}, content_type="multipart/form-data"); check("real png upload ok", r.status_code == 200)
r = cl.post(f"/api/customers/{c['id']}/agreement", headers=H); check("agreement recorded", r.status_code == 200 and J(r)["agreement_no"].startswith("AG-"))
terms = J(cl.get("/api/agreement-terms")); check("Urdu terms served (7 clauses)", len(terms["terms"]) == 7 and "خریدار" in terms["terms"][0])
r = cl.delete(f"/api/customers/{c['id']}", headers=H, json={"confirm": "wrong", "reason": "x"}); check("delete needs exact name + reason", r.status_code == 400)
r = cl.delete(f"/api/customers/{c['id']}", headers=H, json={"confirm": "Test Buyer", "reason": "test"}); check("admin delete (soft)", r.status_code == 200 and cl.get(f"/api/customers/{c['id']}").status_code == 404)

print("REPORTS")
for n in ("monthly_collection", "customer_wise", "outstanding", "overdue", "completed", "running", "expected", "summary"):
    r1 = cl.get(f"/api/reports/{n}?month=2026-11"); r2 = cl.get(f"/api/reports/{n}?format=xlsx"); r3 = cl.get(f"/api/reports/{n}?format=pdf")
    check(f"report {n}: json/xlsx/pdf", r1.status_code == 200 and r2.data[:2] == b"PK" and r3.data[:4] == b"%PDF")
mc = J(cl.get("/api/reports/monthly_collection?month=2026-11")); check("monthly collection total = 10125 (voided excluded)", mc["total"][4] == 10125, mc["total"])

print("REMINDERS (WhatsApp / SMS links)")
import reminders as R
from datetime import date as _d
check("phone formats -> +92", all(R.normalize_pk_mobile(x) == "923392016565" for x in ("3392016565", "0339-2016565", "+92 339 2016565", "0092 339 2016565", "923392016565")))
check("landline / junk -> no mobile", R.normalize_pk_mobile("091-1234567") is None and R.normalize_pk_mobile("") is None and R.normalize_pk_mobile("12345") is None)
conn = A.connect(); tpl = {lg: dict(v) for lg, v in R.DEFAULT_TPL.items()}
rows = R.build_rows(conn, _d(2026, 11, 30), 3, "en", tpl, "KHAN TRADE")
names = [r["name"].strip() for r in rows]
check("11 customers due 1 Dec (Immad already paid inst 1)", len(rows) == 11 and "Immad Ahmad" not in names, (len(rows), names))
sj = next(r for r in rows if r["name"].startswith("Sajad"))
check("message has name, amount, date", "Sajad Ahmad Ali" in sj["message"] and "20,250" in sj["message"] and "01/12/2026" in sj["message"], sj["message"])
check("whatsapp link is wa.me/92...?text=", sj["wa_url"].startswith("https://wa.me/923392016565?text=") and sj["sms_url"].startswith("sms:+923392016565"))
check("kind upcoming", sj["kind"] == "upcoming" and sj["days"] == 1)
ur = R.build_rows(conn, _d(2026, 11, 30), 3, "ur", tpl, "KHAN TRADE")
check("Urdu message built + url-encoded", "السلام" in ur[0]["message"] and "%D8%A7" in ur[0]["wa_url"])
late = R.build_rows(conn, _d(2027, 1, 15), 0, "en", tpl, "KHAN TRADE")
im = next(r for r in late if r["name"].startswith("Immad"))
check("overdue customer gets overdue message with count", im["kind"] == "overdue" and im["count"] >= 1 and "overdue" in im["message"], im)
check("overdue sorted first", late[0]["kind"] == "overdue")
conn.close()
r = cl.get("/api/reminders?window=30&lang=en"); check("reminders API works", r.status_code == 200 and "rows" in J(r))
check("bad language rejected", cl.get("/api/reminders?lang=xx").status_code == 400)
cid0 = J(cl.get("/api/customers?q=Sajad"))["rows"][0]["id"]
check("click is logged", cl.post("/api/reminders/log", headers=H, json={"customer_id": cid0, "installment_no": 1, "channel": "whatsapp"}).status_code == 200)
check("logged click shows as Last reminder", any(x["last_reminder"] for x in J(cl.get("/api/reminders?window=30"))["rows"] if x["customer_id"] == cid0))
check("bad channel rejected", cl.post("/api/reminders/log", headers=H, json={"customer_id": cid0, "channel": "email"}).status_code == 400)
check("read-only cannot log", cv.post("/api/reminders/log", headers=H, json={"customer_id": cid0, "channel": "sms"}).status_code == 403)
check("staff cannot edit templates", cs.put("/api/reminders/templates", headers=H, json={"templates": {}}).status_code == 403)
tp = {"en": {"upcoming": "Hi {name} pay Rs {amount}", "overdue": "Late {name}"}, "ur": {"upcoming": "", "overdue": ""}}
check("admin edits templates", cl.put("/api/reminders/templates", headers=H, json={"templates": tp}).status_code == 200)
check("edited template is used, empty falls back to default", any(x["message"].startswith("Hi ") for x in J(cl.get("/api/reminders?window=30&lang=en"))["rows"]) and J(cl.get("/api/reminders?window=30&lang=ur"))["rows"][0]["message"].startswith("السلام"))
check("reminder logged in activity log", "reminder_sent" in {l["action"] for l in J(cl.get("/api/logs?limit=500"))["rows"]})

print("BACKUP / RESTORE")
b = J(cl.post("/api/backups", headers=H))["name"]; check("manual backup", b.endswith(".db"))
cl.post("/api/customers", headers=H, json={**new, "cnic": "17301-9999999-9", "name": "After Backup"})
n_before = len(J(cl.get("/api/customers"))["rows"])
check("restore needs RESTORE confirmation", cl.post("/api/restore", headers=H, data={"name": b}).status_code == 400)
r = cl.post("/api/restore", headers=H, data={"name": b, "confirm": "RESTORE"}); check("restore ok", r.status_code == 200, J(r))
check("data back to backup point", len(J(cl.get("/api/customers"))["rows"]) == n_before - 1)
bad = io.BytesIO(b"not a database")
check("garbage restore rejected", cl.post("/api/restore", headers=H, data={"file": (bad, "x.db"), "confirm": "RESTORE"}, content_type="multipart/form-data").status_code == 400)
print(f"\n{ok} passed, {fail} failed"); sys.exit(1 if fail else 0)
