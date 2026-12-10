"""Reports, PDF/Excel export, receipts/statement PDFs and the Excel (Update 0.3.xlsm) importer."""
import io, os, json, uuid
from datetime import date, datetime
from flask import request, jsonify, send_file, session, g
import finance as F


def register(app, ns):
    db, err, log, now, setting = ns["db"], ns["err"], ns["log"], ns["now"], ns["setting"]
    login_required, load_customers, full_customer = ns["login_required"], ns["load_customers"], ns["full_customer"]
    overdue_rows, dashboard_data, receipt_data = ns["overdue_rows"], ns["dashboard_data"], ns["receipt_data"]
    clean_customer, write_sale_plan, write_children = ns["clean_customer"], ns["write_sale_plan"], ns["write_children"]
    next_sr, next_receipt, cnic_clash, TMP_DIR, DOC_KEYS = ns["next_sr"], ns["next_receipt"], ns["cnic_clash"], ns["TMP_DIR"], ns["DOC_KEYS"]
    rs = F.to_rs

    # ------------------------------------------------------------ report builders
    def period(args):
        m, y = args.get("month") or "", args.get("year") or ""
        if m:
            return m, f"Month: {m}"
        if y:
            return y, f"Year: {y}"
        cur = date.today().strftime("%Y-%m")
        return cur, f"Month: {cur}"

    def build(conn, name, args):
        today = date.today()
        cid = args.get("customer_id")
        cs = load_customers(conn)
        if cid:
            cs = [c for c in cs if str(c["id"]) == str(cid)]
        pre, plabel = period(args)
        B = {"title": "", "sub": "", "cols": [], "rows": [], "money": []}
        if name == "monthly_collection":
            B.update(title="Monthly Collection Report", sub=plabel, cols=["Date", "Receipt No.", "Customer", "Installment #", "Amount (Rs.)", "Received by"], money=[4])
            q = ("SELECT p.*, c.name FROM payments p JOIN customers c ON c.id=p.customer_id WHERE p.voided=0 AND c.is_deleted=0 AND p.paid_date LIKE ?"
                 + (" AND p.customer_id=?" if cid else "") + " ORDER BY p.paid_date, p.id")
            for r in conn.execute(q, (pre + "%",) + ((cid,) if cid else ())):
                B["rows"].append([r["paid_date"], r["receipt_no"], r["name"], r["installment_no"], rs(r["amount_p"]), r["created_by"]])
            B["total"] = ["TOTAL", "", "", "", round(sum(r[4] for r in B["rows"]), 2), ""]
        elif name == "customer_wise":
            B.update(title="Customer-wise Payment Report", sub=plabel, cols=["Sr.", "Customer", "Paid in period (Rs.)", "Total paid (Rs.)", "Advance (Rs.)", "Remaining (Rs.)", "Status"], money=[2, 3, 4, 5])
            per = {r["customer_id"]: r["a"] for r in conn.execute("SELECT customer_id, SUM(amount_p) a FROM payments WHERE voided=0 AND paid_date LIKE ? GROUP BY 1", (pre + "%",))}
            for c in cs:
                B["rows"].append([c["sr_no"], c["name"], rs(per.get(c["id"], 0)), rs(c["paid_p"]), rs(c["advance_p"]), rs(c["remaining_p"]), c["status"]])
            B["total"] = ["TOTAL", "", *[round(sum(r[i] for r in B["rows"]), 2) for i in (2, 3, 4, 5)], ""]
        elif name == "outstanding":
            B.update(title="Outstanding Balance Report", sub=f"As of {today}", cols=["Sr.", "Customer", "Phone", "Financed (Rs.)", "Paid (Rs.)", "Remaining (Rs.)", "Status"], money=[3, 4, 5])
            for c in sorted([c for c in cs if c["remaining_p"] > 0], key=lambda c: -c["remaining_p"]):
                B["rows"].append([c["sr_no"], c["name"], c["phone"], rs(c["balance_p"]), rs(c["paid_p"]), rs(c["remaining_p"]), c["status"]])
            B["total"] = ["TOTAL", "", "", *[round(sum(r[i] for r in B["rows"]), 2) for i in (3, 4, 5)], ""]
        elif name == "overdue":
            B.update(title="Overdue Customers Report", sub=f"As of {today}", cols=["Sr.", "Customer", "Phone", "Overdue installments", "Oldest due date", "Days overdue", "Overdue amount (Rs.)"], money=[6])
            for r in overdue_rows(conn):
                if cid and str(r["customer_id"]) != str(cid):
                    continue
                B["rows"].append([r["sr_no"], r["name"], r["phone"], r["count"], r["oldest"], r["days_overdue"], r["amount"]])
            B["total"] = ["TOTAL", "", "", "", "", "", round(sum(r[6] for r in B["rows"]), 2)]
        elif name in ("completed", "running"):
            comp = name == "completed"
            B.update(title="Completed Installment Plans" if comp else "Running Installment Plans", sub=f"As of {today}",
                     cols=["Sr.", "Customer", "Item", "Financed (Rs.)", "Paid (Rs.)", "Remaining (Rs.)", "Plan (months)", "Status"], money=[3, 4, 5])
            for c in cs:
                if (c["status"] == "Completed") == comp:
                    B["rows"].append([c["sr_no"], c["name"], c["item"], rs(c["balance_p"]), rs(c["paid_p"]), rs(c["remaining_p"]), c["months"], c["status"]])
            B["total"] = ["TOTAL", "", "", *[round(sum(r[i] for r in B["rows"]), 2) for i in (3, 4, 5)], "", ""]
        elif name == "expected":
            mo = pre if len(pre) == 7 else date.today().strftime("%Y-%m")
            B.update(title="Expected Collection Report", sub=f"Month: {mo}", cols=["Sr.", "Customer", "Phone", "Installment #", "Due date", "Scheduled (Rs.)", "Received (Rs.)", "Still to receive (Rs.)"], money=[5, 6, 7])
            pay = {(r["customer_id"], r["installment_no"]): r["a"] for r in conn.execute("SELECT customer_id, installment_no, SUM(amount_p) a FROM payments WHERE voided=0 GROUP BY 1,2")}
            names = {c["id"]: c for c in cs}
            for r in conn.execute("SELECT * FROM installments WHERE substr(due_date,1,7)=? ORDER BY due_date", (mo,)):
                c = names.get(r["customer_id"])
                if not c:
                    continue
                got = pay.get((c["id"], r["no"]), 0)
                B["rows"].append([c["sr_no"], c["name"], c["phone"], r["no"], r["due_date"], rs(r["amount_p"]), rs(got), rs(max(0, r["amount_p"] - got))])
            B["total"] = ["TOTAL", "", "", "", "", *[round(sum(r[i] for r in B["rows"]), 2) for i in (5, 6, 7)]]
        elif name == "summary":
            s = dashboard_data(conn)["stats"]
            B.update(title="Financial Summary", sub=f"As of {today}", cols=["Item", "Value"], money=[])
            lab = [("Total customers", "total_customers"), ("Total financed amount (Rs.)", "total_financed"), ("Total received (Rs.)", "total_received"),
                   ("Total remaining balance (Rs.)", "total_remaining"), ("Total investment - sum of cash prices (Rs.)", "total_investment"),
                   ("Monthly revenue - sum of monthly installments (Rs.)", "monthly_revenue"), ("Money currently in the market (Rs.)", "money_in_market"),
                   ("Expected collection this month (Rs.)", "expected_this_month"), ("Due this month (Rs.)", "due_this_month"),
                   ("Received this month (Rs.)", "received_this_month"), ("Still to receive this month (Rs.)", "still_to_receive"), ("This-month status", "month_status")]
            B["rows"] = [[a, s[b]] for a, b in lab]
        else:
            return None
        return B

    @app.get("/api/reports/<name>")
    @login_required()
    def report(name):
        B = build(db(), name, request.args)
        if not B:
            return err("Unknown report.", 404)
        fmt = request.args.get("format", "json")
        if fmt == "xlsx":
            return xlsx_response(B, name)
        if fmt == "pdf":
            return pdf_table(B, name)
        return jsonify(title=B["title"], sub=B["sub"], columns=B["cols"], rows=B["rows"], total=B.get("total"), money=B["money"])

    def xlsx_response(B, name):
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        wb = Workbook()
        ws = wb.active
        ws.title = B["title"][:30]
        ws.append([f"KHAN TRADE - {B['title']}"])
        ws.append([B["sub"]])
        ws.append([])
        ws.append(B["cols"])
        for cell in ws[4]:
            cell.font, cell.fill = Font(bold=True, color="FFD400"), PatternFill("solid", fgColor="111111")
            cell.alignment = Alignment(horizontal="center", wrap_text=True)
        ws["A1"].font = Font(bold=True, size=14)
        for r in B["rows"]:
            ws.append(r)
        if B.get("total"):
            ws.append(B["total"])
            for cell in ws[ws.max_row]:
                cell.font = Font(bold=True)
        for i in B["money"]:
            for row in ws.iter_rows(min_row=5, min_col=i + 1, max_col=i + 1):
                row[0].number_format = "#,##0.00"
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(40, max(12, max(len(str(c.value or "")) for c in col[3:]) + 2))
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        log("report_exported", "report", name, "xlsx")
        db().commit()
        return send_file(buf, as_attachment=True, download_name=f"khantrade_{name}.xlsx", mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def pdf_table(B, name):
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib import colors
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        from reportlab.lib.styles import getSampleStyleSheet
        buf = io.BytesIO()
        wide = len(B["cols"]) > 6
        doc = SimpleDocTemplate(buf, pagesize=landscape(A4) if wide else A4, leftMargin=28, rightMargin=28, topMargin=28, bottomMargin=28)
        st = getSampleStyleSheet()
        fm = lambda v, i: f"{v:,.2f}" if isinstance(v, (int, float)) and i in B["money"] else ("" if v is None else str(v))
        data = [B["cols"]] + [[fm(v, i) for i, v in enumerate(r)] for r in B["rows"]] + ([[fm(v, i) for i, v in enumerate(B["total"])]] if B.get("total") else [])
        t = Table(data, repeatRows=1)
        sty = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111111")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#FFD400")),
               ("FONTSIZE", (0, 0), (-1, -1), 7.5), ("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F6F6F6")])]
        for i in B["money"]:
            sty.append(("ALIGN", (i, 1), (i, -1), "RIGHT"))
        if B.get("total"):
            sty += [("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#FFF3B0"))]
        t.setStyle(TableStyle(sty))
        doc.build([Paragraph(f"<b>{setting('business_name')}</b> - {B['title']}", st["Title"]), Paragraph(f"{B['sub']} &nbsp;|&nbsp; Generated {now()}", st["Normal"]), Spacer(1, 10), t])
        buf.seek(0)
        log("report_exported", "report", name, "pdf")
        db().commit()
        return send_file(buf, as_attachment=True, download_name=f"khantrade_{name}.pdf", mimetype="application/pdf")

    # ------------------------------------------------------------ receipt + statement PDFs
    @app.get("/api/payments/<int:pid>/receipt.pdf")
    @login_required()
    def receipt_pdf(pid):
        from reportlab.lib.pagesizes import A5
        from reportlab.pdfgen import canvas
        r = receipt_data(db(), pid)
        if not r:
            return err("Receipt not found.", 404)
        buf = io.BytesIO()
        w, h = A5
        c = canvas.Canvas(buf, pagesize=A5)
        c.setFillColorRGB(.07, .07, .07); c.rect(0, h - 70, w, 70, fill=1, stroke=0)
        c.setFillColorRGB(1, .83, 0); c.setFont("Helvetica-Bold", 22); c.drawString(30, h - 38, r["business"])
        c.setFont("Helvetica", 9); c.drawString(30, h - 54, r["address"] or "")
        c.setFillColorRGB(0, 0, 0); c.setFont("Helvetica-Bold", 14); c.drawString(30, h - 100, "PAYMENT RECEIPT" + ("  (CANCELLED)" if r["voided"] else ""))
        rows = [("Receipt No.", r["receipt_no"]), ("Date", r["paid_date"]), ("Customer", f"{r['customer']}  (Sr. {r['sr_no']})"), ("CNIC", r["cnic"] or "-"),
                ("Item", r["item"] or "-"), ("Installment", f"{r['installment_no']} of {r['months']}"), ("Amount received", f"Rs. {r['amount']:,.2f}"),
                ("Balance remaining after this payment", f"Rs. {r['remaining_after']:,.2f}"), ("Remarks", r["remarks"] or "-"), ("Received by", r["received_by"] or "-")]
        y = h - 130
        for k, v in rows:
            c.setFont("Helvetica", 9); c.setFillColorRGB(.4, .4, .4); c.drawString(30, y, k)
            c.setFont("Helvetica-Bold", 10 if k != "Amount received" else 13); c.setFillColorRGB(0, 0, 0); c.drawString(190, y, str(v)[:48])
            y -= 24
        c.line(30, 70, 150, 70); c.setFont("Helvetica", 8); c.drawString(30, 58, "Authorized signature - Khan Trade")
        c.drawString(30, 36, "Computer generated receipt. Keep it for your records.")
        c.save()
        buf.seek(0)
        return send_file(buf, mimetype="application/pdf", download_name=f"{r['receipt_no']}.pdf", as_attachment=request.args.get("download") == "1")

    @app.get("/api/customers/<int:cid>/statement.pdf")
    @login_required()
    def statement_pdf(cid):
        from reportlab.lib.pagesizes import A4
        from reportlab.lib import colors
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        from reportlab.lib.styles import getSampleStyleSheet
        c = full_customer(db(), cid)
        if not c or c["is_deleted"]:
            return err("Customer not found.", 404)
        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=30, rightMargin=30, topMargin=30, bottomMargin=30)
        st = getSampleStyleSheet()
        def tbl(data, hdr=True):
            t = Table(data, repeatRows=1 if hdr else 0)
            s = [("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.3, colors.grey)]
            if hdr:
                s += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111111")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#FFD400"))]
            t.setStyle(TableStyle(s))
            return t
        m = lambda v: "" if v is None else f"{v:,.2f}"
        info = [["Customer", c["name"], "Sr. No.", c["sr_no"]], ["CNIC", c["cnic"] or "-", "Phone", c["phone"] or "-"], ["Item", c["item"] or "-", "Plan", f"{c['months']} months"],
                ["Total price", m(c["total_price"]), "Advance", m(c["advance"])], ["Balance financed", m(c["balance"]), "Monthly installment", m(c["monthly"])],
                ["Total paid (installments)", m(c["total_paid"]), "Remaining balance", m(c["remaining"])]]
        sched = [["#", "Due date", "Installment", "Paid", "Date paid", "Receipt(s)", "Status"]] + [
            [i["no"], i["due_date"], m(i["amount"]), m(i["paid"]), i["date_paid"] or "", ", ".join(i["receipts"]), i["status"]] for i in c["installments"]]
        pays = [["Date", "Receipt", "Inst. #", "Amount", "Remarks"]] + [[p["paid_date"], p["receipt_no"], i["no"], m(p["amount"]), p["remarks"] or ""]
                                                                     for i in c["installments"] for p in i["payments"] if not p["voided"]]
        doc.build([Paragraph(f"<b>{setting('business_name')}</b> - Customer Statement", st["Title"]), Paragraph(f"Generated {now()}", st["Normal"]), Spacer(1, 8), tbl(info, False),
                   Spacer(1, 10), Paragraph("Installment schedule", st["Heading3"]), tbl(sched), Spacer(1, 10), Paragraph("Payment history", st["Heading3"]), tbl(pays)])
        buf.seek(0)
        log("statement_printed", "customer", cid, "")
        db().commit()
        return send_file(buf, mimetype="application/pdf", download_name=f"statement_{c['sr_no']}.pdf")

    # ------------------------------------------------------------ Excel import (Update 0.3.xlsm)
    FD = {"name": "B5", "father_name": "F5", "cnic": "B6", "phone": "F6", "address": "B7", "occupation": "B9", "employer": "F9", "employer_address": "B10",
          "work_phone": "B11", "years": "F11", "salary": "B12", "other_income": "F12", "income_proof_seen": "B14", "proof_type": "F14", "item": "B16",
          "sale_date": "F16", "cash_price": "B17", "total_price": "B18", "advance": "F18", "months": "F19", "first_due": "F20"}
    GFD = [dict(name="B22", father_name="F22", cnic="B23", phone="F23", address="B24", relation="B25", occupation="F25"),
           dict(name="B27", father_name="F27", cnic="B28", phone="F28", address="B29", relation="B30", occupation="F30")]
    DOCMAP = {"cust_cnic": "B37", "g1_cnic": "F37", "g2_cnic": "B38", "signed_agreement": "F38", "cust_photo": "B39", "guarantors_signed": "F39"}

    def sval(v):
        if v is None:
            return None
        if isinstance(v, datetime):
            return v.date().isoformat()
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        s = str(v).strip()
        return s or None

    def parse_workbook(path):
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True, keep_vba=False)
        if "Register" not in wb.sheetnames:
            raise ValueError("This file has no 'Register' sheet. Use the KHAN TRADE workbook (Update 0.x).")
        reg, fd = wb["Register"], wb["Form Data"] if "Form Data" in wb.sheetnames else None
        addr = {}
        if fd:
            for c in range(3, fd.max_column + 1):
                a = fd.cell(6, c).value
                if a:
                    addr[str(a).strip()] = c
        out = []
        for r in range(7, reg.max_row + 1):
            name = sval(reg.cell(r, 2).value)
            if not name:
                continue
            has_form = fd is not None and any(fd.cell(r, c).value not in (None, "") for c in range(3, 12))
            def f(a):
                return sval(fd.cell(r, addr[a]).value) if has_form and a in addr else None
            R = lambda col: sval(reg.cell(r, col).value)
            d = {"name": f(FD["name"]) or name, "father_name": f(FD["father_name"]), "cnic": f(FD["cnic"]) or R(3), "phone": f(FD["phone"]) or R(4),
                 "address": f(FD["address"]) or R(5), "employment": {}, "sale": {}, "plan": {}, "guarantors": [{}, {}], "cheques": [], "documents": {}}
            for k in ("occupation", "employer", "employer_address", "work_phone", "years", "salary", "other_income", "income_proof_seen", "proof_type"):
                d["employment"][k] = f(FD[k])
            d["employment"]["occupation"] = d["employment"]["occupation"] or R(6)
            d["employment"]["employer"] = d["employment"]["employer"] or R(7)
            d["sale"] = {"item": f(FD["item"]) or R(9), "sale_date": f(FD["sale_date"]), "cash_price": f(FD["cash_price"]) or R(10),
                         "total_price": f(FD["total_price"]) or R(11), "advance": f(FD["advance"]) or R(13) or 0}
            d["plan"] = {"months": f(FD["months"]) or R(38) or 12, "first_due": f(FD["first_due"]) or R(16)}
            for i, m in enumerate(GFD):
                d["guarantors"][i] = {k: f(a) for k, a in m.items()}
            d["guarantors"][0]["name"] = d["guarantors"][0]["name"] or R(17); d["guarantors"][0]["phone"] = d["guarantors"][0]["phone"] or R(18)
            d["guarantors"][1]["name"] = d["guarantors"][1]["name"] or R(19); d["guarantors"][1]["phone"] = d["guarantors"][1]["phone"] or R(20)
            if has_form:
                for row in (33, 34, 35):
                    bank, no = f(f"B{row}"), f(f"C{row}")
                    if bank or no:
                        who = f(f"A{row}") or ""
                        tf = "Guarantor 1" if who and who == d["guarantors"][0].get("name") else "Guarantor 2" if who and who == d["guarantors"][1].get("name") else "Customer"
                        d["cheques"].append({"taken_from": tf, "bank": bank, "cheque_no": no, "amount": f(f"D{row}"), "cheque_date": f(f"E{row}"),
                                             "received": f(f"F{row}") or "No", "remarks": f(f"G{row}")})
                for k, a in DOCMAP.items():
                    d["documents"][k] = "received" if (f(a) or "").lower() in ("yes", "y", "received") else "pending"
            elif R(21):
                bank, _, no = (R(21) or "").partition("/")
                d["cheques"].append({"taken_from": "Customer", "bank": bank.strip(), "cheque_no": no.strip(), "received": R(22) or "No"})
            pays = []
            for k in range(1, 13):
                amt = R(22 + k)
                if amt not in (None, "") and float(amt) > 0:
                    pays.append({"no": k, "amount": amt, "date": f(f"E{41 + k}"), "receipt": f(f"F{41 + k}"), "remarks": f(f"I{41 + k}")})
            out.append({"row": r, "sr": R(1), "data": d, "payments": pays})
        return out

    def analyse(conn, rows):
        seen = {}
        res = []
        for it in rows:
            d, issues, warn = it["data"], [], []
            try:
                v = clean_customer(d)
                bal = F.balance_p(v["sale"]["total_price_p"], v["sale"]["advance_p"])
                tot = 0
                for p in it["payments"]:
                    pa = F.to_p(p["amount"])
                    tot += pa
                    if p["no"] > v["plan"]["months"]:
                        issues.append(f"Payment for month {p['no']} but plan is {v['plan']['months']} months")
                if tot > bal:
                    issues.append("Payments are more than the balance")
            except Exception as ex:
                issues.append(str(ex))
                v, tot = None, 0
            cn = d.get("cnic")
            if cn and not __import__("re").fullmatch(r"\d{5}-\d{7}-\d", cn):
                warn.append("CNIC not in 00000-0000000-0 format")
            if not cn:
                warn.append("No CNIC")
            ph = (d.get("phone") or "")
            if ph.isdigit() and len(ph) == 10:
                warn.append("Phone has 10 digits (leading 0 missing?) - imported exactly as in Excel")
            dup = None
            if cn:
                x = cnic_clash(conn, cn)
                dup = f"Already in system: Sr. {x['sr_no']} {x['name']}" if x else (f"Same CNIC as file row {seen[cn]}" if cn in seen else None)
                seen.setdefault(cn, it["row"])
            else:
                x = conn.execute("SELECT c.sr_no, c.name FROM customers c JOIN sales s ON s.customer_id=c.id WHERE c.is_deleted=0 AND lower(c.name)=lower(?) AND s.total_price_p=?",
                                 (d["name"], F.to_p(d["sale"]["total_price"]) if d["sale"].get("total_price") else -1)).fetchone()
                dup = f"Same name and price already in system: Sr. {x['sr_no']}" if x else None
            res.append({"row": it["row"], "sr": it["sr"], "name": d["name"], "cnic": cn, "item": d["sale"].get("item"), "total": d["sale"].get("total_price"),
                        "advance": d["sale"].get("advance"), "months": d["plan"].get("months"), "first_due": d["plan"].get("first_due"),
                        "payments": len(it["payments"]), "paid": rs(tot), "issues": issues, "warnings": warn, "duplicate": dup,
                        "importable": not issues})
        return res

    @app.post("/api/import/preview")
    @login_required("admin")
    def import_preview():
        f = request.files.get("file")
        if not f or not (f.filename or "").lower().endswith((".xlsx", ".xlsm")):
            return err("Choose the Excel workbook (.xlsm or .xlsx).")
        token = uuid.uuid4().hex
        tmp = os.path.join(TMP_DIR, f"{token}.xlsx")
        f.save(tmp)
        try:
            rows = parse_workbook(tmp)
        except ValueError as ex:
            return err(str(ex))
        except Exception:
            return err("Could not read this Excel file. Is it damaged or password-protected?")
        finally:
            os.remove(tmp)
        with open(os.path.join(TMP_DIR, f"import_{token}.json"), "w", encoding="utf-8") as fh:
            json.dump(rows, fh, default=str)
        res = analyse(db(), rows)
        log("import_previewed", "import", token, f"{len(res)} rows")
        db().commit()
        return jsonify(token=token, rows=res, importable=sum(1 for r in res if r["importable"] and not r["duplicate"]))

    @app.post("/api/import/commit")
    @login_required("admin")
    def import_commit():
        d = request.get_json(silent=True) or {}
        token = "".join(ch for ch in str(d.get("token", "")) if ch.isalnum())
        p = os.path.join(TMP_DIR, f"import_{token}.json")
        if not os.path.exists(p):
            return err("Import session expired. Upload the file again.", 404)
        rows = json.load(open(p, encoding="utf-8"))
        want = set(d.get("rows") or [])
        conn = db()
        done, skipped = [], []
        for it in rows:
            if it["row"] not in want:
                continue
            try:
                v = clean_customer(it["data"])
            except ValueError as ex:
                skipped.append({"row": it["row"], "reason": str(ex)})
                continue
            if cnic_clash(conn, v["c"]["cnic"]) and not d.get("allow_duplicates"):
                skipped.append({"row": it["row"], "reason": "duplicate CNIC (not overwritten)"})
                continue
            try:
                conn.execute("BEGIN IMMEDIATE")
                sr = it["sr"]
                sr = int(sr) if sr and str(sr).isdigit() and not conn.execute("SELECT 1 FROM customers WHERE sr_no=?", (int(sr),)).fetchone() else next_sr(conn)
                cur = conn.execute("INSERT INTO customers(sr_no,name,father_name,cnic,phone,address,registered_at,created_by) VALUES(?,?,?,?,?,?,?,?)",
                                   (sr, v["c"]["name"], v["c"]["father_name"], v["c"]["cnic"], v["c"]["phone"], v["c"]["address"], v["sale"]["sale_date"] or now(), "excel-import"))
                cid = cur.lastrowid
                write_sale_plan(conn, cid, v)
                write_children(conn, cid, v, True)
                total = 0
                for pay in it["payments"]:
                    amt = F.to_p(pay["amount"])
                    inst = conn.execute("SELECT due_date FROM installments WHERE customer_id=? AND no=?", (cid, pay["no"])).fetchone()
                    if not inst:
                        raise ValueError(f"payment month {pay['no']} outside plan")
                    pd = pay["date"] or inst["due_date"]
                    note = "Imported from Excel" + ("" if pay["date"] else " (payment date not recorded - due date used)")
                    if pay.get("receipt"):
                        note += f"; Excel receipt {pay['receipt']}"
                    if pay.get("remarks"):
                        note += f"; {pay['remarks']}"
                    conn.execute("INSERT INTO payments(customer_id,installment_no,amount_p,paid_date,receipt_no,remarks,created_by,created_at) VALUES(?,?,?,?,?,?,?,?)",
                                 (cid, pay["no"], amt, pd, next_receipt(conn), note[:200], "excel-import", now()))
                    total += amt
                log("customer_imported", "customer", cid, f"{v['c']['name']} from Excel row {it['row']}; {len(it['payments'])} payments")
                conn.commit()
                done.append({"row": it["row"], "id": cid, "name": v["c"]["name"]})
            except Exception as ex:
                conn.rollback()
                skipped.append({"row": it["row"], "reason": str(ex)})
        os.remove(p)
        return jsonify(imported=done, skipped=skipped)
