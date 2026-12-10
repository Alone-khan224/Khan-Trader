"""KHAN TRADE - finance rules, ported 1:1 from Update 0.3.xlsm.

All money is held as integer paisa (1 rupee = 100) so sums never drift.
Division (balance / months) uses Decimal with round-half-up, and the LAST
installment absorbs the remainder so the schedule always adds up exactly.

Excel rules reproduced here (cell references are to the workbook):
  Balance            = Total price - Advance                     (Customer Form B19)
  Monthly installment= Balance / Plan months                     (B20)
  Due date n         = EDATE(first due, n-1)                     (B42:B53)
  Installment status = no payment -> Overdue if due < TODAY else Pending;
                       paid >= installment - Rs 0.5 -> Paid, else Partial   (H42:H53)
  Remaining          = Balance - total installments paid         (Register AJ)
  Total received     = Advance + installments paid               (Register D4 / B56)
  Customer status    = Completed if remaining <= 0; Running if no first due date;
                       Behind if paid < expected-by-today - Rs 0.5 else On track  (Register AK)
  This month         = received / due / still-to-receive         (Register AN, AO, AP)
"""
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
import calendar

TOLERANCE_P = 50  # Rs 0.50 expressed in paisa (Excel: ">= installment - 0.5")


def to_p(value):
    """Rupees (str/int/float/Decimal) -> integer paisa. None/'' -> None."""
    if value is None or str(value).strip() == "":
        return None
    d = Decimal(str(value).replace(",", "").strip())
    return int((d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def to_rs(p):
    """Integer paisa -> float rupees for JSON (2dp)."""
    return None if p is None else float(Decimal(p) / 100)


def fmt0(p):
    """Excel TEXT(x,"#,##0") equivalent used in the agreement."""
    r = (Decimal(p) / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return f"{int(r):,}"


def parse_date(s):
    if s is None or s == "":
        return None
    if isinstance(s, datetime):
        return s.date()
    if isinstance(s, date):
        return s
    return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()


def edate(d, n):
    """Excel EDATE: add n months, clamp the day to the end of the month."""
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def months_between(first_due, today):
    """Excel: (YEAR(TODAY)-YEAR(P))*12 + MONTH(TODAY)-MONTH(P)."""
    return (today.year - first_due.year) * 12 + today.month - first_due.month


def balance_p(total_p, advance_p):
    return (total_p or 0) - (advance_p or 0)


def monthly_p(balance, months):
    if not balance or balance <= 0 or not months or months <= 0:
        return 0
    return int((Decimal(balance) / Decimal(months)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def build_schedule(balance, months, first_due):
    """[(no, due_date, amount_p)] - equal installments, last one absorbs rounding."""
    if not first_due or not months or balance <= 0:
        return []
    base = monthly_p(balance, months)
    rows = []
    for n in range(1, months + 1):
        amt = base if n < months else balance - base * (months - 1)
        rows.append((n, edate(first_due, n - 1), amt))
    return rows


def installment_status(due, amount_p, paid_p, today):
    if paid_p <= 0:
        return "Overdue" if due < today else "Pending"
    return "Paid" if paid_p >= amount_p - TOLERANCE_P else "Partial"


def customer_status(balance, paid, monthly, months, first_due, today):
    remaining = balance - paid
    if remaining <= 0:
        return "Completed"
    if not first_due:
        return "Running"
    n_due = max(0, min(months, months_between(first_due, today) + (1 if today.day >= first_due.day else 0)))
    return "Behind" if paid < n_due * monthly - TOLERANCE_P else "On track"


def this_month(balance, paid, monthly, months, first_due, paid_by_inst, today):
    """Register columns AN / AO / AP. Returns (received, due, still_to_receive) in paisa."""
    if not first_due or balance <= 0:
        return 0, 0, 0
    k = months_between(first_due, today)
    if not (0 <= k < months):
        return 0, 0, 0
    received = paid_by_inst.get(k + 1, 0)
    remaining = balance - paid
    due = max(0, min(monthly, remaining + received))
    return received, due, max(0, due - received)


def derive(c, paid_by_inst, today):
    """c: dict with total_price_p, advance_p, cash_price_p, months, first_due(date), monthly_p."""
    bal = balance_p(c["total_price_p"], c["advance_p"])
    paid = sum(paid_by_inst.values())
    monthly = c["monthly_p"]
    rec, due, still = this_month(bal, paid, monthly, c["months"], c["first_due"], paid_by_inst, today)
    return {
        "balance_p": bal,
        "paid_p": paid,
        "remaining_p": bal - paid,
        "received_total_p": (c["advance_p"] or 0) + paid,
        "extra_over_cash_p": (c["total_price_p"] - c["cash_price_p"]) if c["cash_price_p"] and c["total_price_p"] else None,
        "status": customer_status(bal, paid, monthly, c["months"], c["first_due"], today),
        "month_received_p": rec,
        "month_due_p": due,
        "month_still_p": still,
    }
