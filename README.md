# KHAN TRADE - Installment Management System

Replaces `Update 0.3.xlsm` (Customer Form, Register, Agreement Paper, Form Data, VBA buttons).

## Run it (Windows / Mac / Linux)
1. Install Python 3.10+ (python.org). 
2. Windows: double-click `START_WINDOWS.bat`.  Others: `pip install -r requirements.txt && python app.py`
3. Open http://127.0.0.1:5000 . On first start the console prints the `admin` password - you must change it at first login.
4. **Backup and Settings -> Import from Excel** -> choose your workbook -> review preview -> Import.
Lost admin password: `python app.py reset-admin`.

Shop network (other PCs/phones on the same Wi-Fi): `set KT_HOST=0.0.0.0` then run; open `http://<this-pc-ip>:5000`.
Internet hosting: run behind HTTPS with `waitress-serve --listen=127.0.0.1:5000 app:app` and `KT_SECURE_COOKIES=1`.
Your data is the single file `data/khantrade.db` (+ `data/uploads`). Backups: `data/backups` (automatic every 24h, last 30 kept).

## Excel rules preserved (see finance.py - each rule cites the workbook cell)
Balance = Total - Advance | Monthly = Balance / Months (1-12) | Due date n = EDATE(first due, n-1) |
Installment status: Pending/Overdue (due date < today) / Partial / Paid (>= amount - Rs 0.50) |
Remaining = Balance - installments paid | Total received = Advance + installments paid |
Customer status Completed / Running / Behind / On track (same month-count formula as Register!AK) |
This-month Received / Due / Still-to-receive (Register AN/AO/AP) | Total Investment = sum of cash prices |
Monthly Revenue = sum of monthly installments | Money in market = Investment - Received | yellow-until-grace-day banner.
The Urdu agreement wording is read from the workbook itself (agreement_terms.json), not retyped.

## Decisions that need your approval (not guessed silently)
1. Installments are rounded to the paisa; the LAST installment absorbs the remainder so the schedule adds up exactly (Excel keeps unrounded fractions). Difference: a few paisa.
2. "Overdue customers" counts any past-due installment not fully paid, including the unpaid part of a partly paid one (Excel only labels the row "Partial").
3. Payments may not exceed the remaining balance, nor be dated in the future.
4. Staff cannot change price/advance/plan/first-due after a payment exists, cannot cancel payments, delete customers, or see users/backups. Cancelled payments stay visible (crossed out).
5. "Money Currently in the Market" is kept exactly as in Excel (Cash prices - Total received, advances included).
6. Workbook phone numbers have 10 digits (leading 0 missing); they are imported exactly and flagged, not altered.

## Reminders (WhatsApp / SMS)
Menu -> **Reminders**. Lists customers with an installment due within 0/3/7/14 days or overdue, with a ready-typed message
(English or Urdu, editable by admin). **WhatsApp** opens wa.me with the text; **SMS** opens the phone's messages app; you press Send.
Mobile numbers are normalised to +92 (landlines are flagged). Every click is logged. Messages are NOT sent automatically:
that needs a WhatsApp Business API or an SMS gateway account (paid, with keys) - not included. Have a native reader check the default Urdu wording.

## Updating an existing install
Extract the new zip over your old folder (Replace files). Your data lives in `data/` and is not in the zip, so it is not touched.

## Not done / differences from your brief (honest list)
- Database is **SQLite**, not PostgreSQL (all 12 tables exist with relations; fine for one shop. Moving to PostgreSQL needs a small port).
- Front end is plain JavaScript, not React/Next.js. Charts are built-in SVG.
- **Agreement PDF** is made with the browser's Print -> "Save as PDF" (A4 layout) because the server has no Urdu shaping font. Receipts, statements and reports are server-made PDFs in English.
- Not hosted online; no automatic deployment. 
- Excel import skips duplicates; it never overwrites (no overwrite option).
- Workbook helper "Months Left / Amount to Receive Each Month" box is not reproduced (the schedule shows the same information).
- **The screens have not been click-tested in a real browser** (no browser available in my session). The server side has 83 automated tests (python test_app.py); the browser code was syntax-checked and the agreement renderer was tested with Node. Expect small visual or click bugs on first use - tell me what you see and I will fix it.
