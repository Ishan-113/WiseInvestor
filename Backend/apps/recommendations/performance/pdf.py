"""Backend-created, text-selectable performance PDF without external services."""
from datetime import date


def format_date(value):
    return date.fromisoformat(value).strftime("%m/%d/%y") if value else "-"


def _escape(text):
    return str(text).encode("ascii", "replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def performance_pdf(result, mode):
    source = result[mode]
    summary = source["summary"]
    title = "WiseInvestor | V55 Long | " + ("Historical backtest" if mode == "backtest" else "Your forward simulation")
    heading = [
        title,
        "Simulated performance, not live returns. INR. Reference capital: " + str(
            source.get("reference_capital", 100000) if mode == "backtest" else result["wallet"]),
        *([f"Report: {source['report_version']}", source["cost_model"]] if mode == "backtest" and source.get("report_version") else []),
        f"Dates: {format_date(result['from_date'])} to {format_date(result['to_date'])} (blank = all)",
        f"Trades {summary['total_trades']} | Wins {summary['wins']} | Losses {summary['losses']} | Flats {summary.get('flats', 0)}",
        f"Gross {summary['gross_pnl']} | Net {summary['net_pnl']} | Max drawdown {summary['max_drawdown']}",
        "Date       Trades  Wins  Losses      Day P&L       Running P&L",
    ]
    lines = []
    for day in reversed(source["days"]):
        m = day["summary"]
        pnl = m["net_pnl"] if summary["pnl_basis"] == "net" else m["gross_pnl"]
        lines.append(f"{format_date(day['date']):10} {m['total_trades']:6} {m['wins']:5} {m['losses']:7} {str(pnl):>13} {str(day['running_total']):>17}")
    if not lines:
        lines = ["No completed trades in this range."]
    pages = [lines[i:i+42] for i in range(0, len(lines), 42)]
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>"]
    kids = []
    for number, chunk in enumerate(pages, 1):
        page_id = len(objects) + 1
        stream_id = page_id + 1
        kids.append(f"{page_id} 0 R")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {stream_id} 0 R >>".encode())
        content = b"BT /F1 9 Tf 35 805 Td 15 TL\n"
        for line in heading + chunk + [f"Page {number} of {len(pages)}"]:
            content += b"(" + _escape(line) + b") Tj T*\n"
        content += b"ET"
        objects.append(f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream")
    objects[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(kids)}] >>".encode()
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(pdf)
