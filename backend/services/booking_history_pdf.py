import io
from datetime import datetime
from decimal import Decimal
from typing import Any, Mapping, Sequence
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from services.ticket_service import format_show_datetime


BACKGROUND = "#090B12"
SURFACE = "#11141E"
SURFACE_RAISED = "#181C28"
BORDER = "#292E3D"
BLUE = "#287CFF"
BLUE_LIGHT = "#79B2FF"
WHITE = "#F4F6FB"
MUTED = "#9BA3B5"


def _paragraph(value: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(value if value is not None else "")), style)


def _inline_detail(label: str, value: Any, style: ParagraphStyle) -> Paragraph:
    safe_value = escape(str(value if value is not None else ""))
    return Paragraph(
        f'<font color="{BLUE_LIGHT}"><b>{escape(label.upper())}</b></font> '
        f'<font color="{WHITE}">{safe_value}</font>',
        style,
    )


def _format_amount(value: Any) -> str:
    amount = Decimal(str(value or 0))
    return f"Rs. {amount:,.2f}"


def _format_date(value: Any) -> str:
    return format_show_datetime(value) or "Not available"


def _status_label(value: Any) -> str:
    return str(value or "Unknown").replace("_", " ").title()


def _booking_card(
    booking: Mapping[str, Any],
    styles: dict[str, ParagraphStyle],
    card_width: float,
) -> Table:
    reference = booking.get("booking_number") or booking.get("id") or "Booking"
    status = _status_label(booking.get("status")).upper()

    header = Table(
        [[
            _paragraph(f"BOOKING  |  {reference}", styles["booking_reference"]),
            Paragraph(
                f'<font color="{BLUE_LIGHT}"><b>{escape(status)}</b></font>',
                styles["status"],
            ),
        ]],
        colWidths=[card_width * 0.72, card_width * 0.28],
    )
    header.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(SURFACE_RAISED)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LINEBELOW", (0, 0), (-1, -1), 0.7, colors.HexColor(BORDER)),
    ]))

    event_title = booking.get("event_title") or "Untitled event"
    venue = booking.get("venue_name") or "Not available"
    if booking.get("city"):
        venue = f"{venue}, {booking['city']}"

    ticket_count = int(booking.get("seat_count") or 0) + int(
        booking.get("zone_ticket_count") or 0
    )

    details = [
        [
            _paragraph(event_title, styles["event_title"]),
            _paragraph(_format_amount(booking.get("total_amount")), styles["amount"]),
        ],
        [
            _inline_detail("Show", _format_date(booking.get("start_time")), styles["detail"]),
            _inline_detail("Venue", venue, styles["detail"]),
        ],
        [
            _inline_detail("Tickets", ticket_count, styles["detail"]),
            _inline_detail("Booked", _format_date(booking.get("created_at")), styles["detail"]),
        ],
    ]
    full_width_rows = []

    refund_status = booking.get("refund_status")
    refund_amount = booking.get("refund_amount")
    if refund_status or refund_amount is not None:
        refund_details = _status_label(refund_status) if refund_status else ""
        if refund_amount is not None:
            amount_text = _format_amount(refund_amount)
            refund_details = (
                f"{refund_details} | {amount_text}" if refund_details else amount_text
            )

        refund_line = Paragraph(
            f'<font color="{BLUE_LIGHT}"><b>REFUND</b></font>'
            f'  <font color="{WHITE}">{escape(refund_details)}</font>',
            styles["detail"],
        )
        details.append([
            refund_line,
            _paragraph("", styles["detail"]),
        ])
        full_width_rows.append(len(details) - 1)

    cancellation_reason = booking.get("cancellation_reason")
    if cancellation_reason:
        cancellation_line = Paragraph(
            f'<font color="{BLUE_LIGHT}"><b>CANCELLATION</b></font>'
            f'  <font color="{WHITE}">{escape(str(cancellation_reason))}</font>',
            styles["detail"],
        )
        details.append([
            cancellation_line,
            _paragraph("", styles["detail"]),
        ])
        full_width_rows.append(len(details) - 1)

    body = Table(details, colWidths=[card_width / 2, card_width / 2])
    body_style = [
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(SURFACE)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, 0), 7),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 7),
    ]
    body_style.extend(
        ("SPAN", (0, row), (1, row)) for row in full_width_rows
    )
    body.setStyle(TableStyle(body_style))

    card = Table([[header], [body]], colWidths=[card_width])
    card.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor(BORDER)),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(SURFACE)),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return card


def _draw_page(canvas, document) -> None:
    canvas.saveState()
    page_width, page_height = A4

    canvas.setFillColor(colors.HexColor(BACKGROUND))
    canvas.rect(0, 0, page_width, page_height, fill=1, stroke=0)

    canvas.setFillColor(colors.HexColor(BLUE))
    canvas.rect(0, page_height - 0.16 * cm, page_width, 0.16 * cm, fill=1, stroke=0)

    canvas.setStrokeColor(colors.HexColor(BORDER))
    canvas.setLineWidth(0.6)
    canvas.line(
        document.leftMargin,
        1.15 * cm,
        page_width - document.rightMargin,
        1.15 * cm,
    )

    footer_y = 0.78 * cm
    canvas.setFillColor(colors.HexColor(BLUE))
    canvas.setFont("Helvetica-Bold", 8)
    canvas.drawString(document.leftMargin, footer_y, "TicketFlow")

    brand_width = stringWidth("TicketFlow", "Helvetica-Bold", 8)
    canvas.setFillColor(colors.HexColor(MUTED))
    canvas.setFont("Helvetica", 8)
    canvas.drawString(
        document.leftMargin + brand_width + 6,
        footer_y,
        "| Booking history",
    )
    canvas.drawRightString(
        page_width - document.rightMargin,
        footer_y,
        f"Page {document.page}",
    )
    canvas.restoreState()


def build_booking_history_pdf(
    bookings: Sequence[Mapping[str, Any]],
    period_label: str = "selected period",
) -> bytes:
    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=1.6 * cm,
        leftMargin=1.6 * cm,
        topMargin=1.7 * cm,
        bottomMargin=1.7 * cm,
        title="TicketFlow Booking History",
        author="TicketFlow",
    )

    base_styles = getSampleStyleSheet()
    styles = {
        "brand": ParagraphStyle(
            "HistoryBrand",
            parent=base_styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=28,
            leading=32,
            textColor=colors.HexColor(BLUE),
            spaceAfter=2,
        ),
        "section_title": ParagraphStyle(
            "HistorySectionTitle",
            parent=base_styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=13,
            textColor=colors.HexColor(WHITE),
            spaceAfter=5,
        ),
        "subtitle": ParagraphStyle(
            "HistorySubtitle",
            parent=base_styles["Normal"],
            fontSize=8,
            leading=12,
            textColor=colors.HexColor(MUTED),
        ),
        "summary": ParagraphStyle(
            "HistorySummary",
            parent=base_styles["Normal"],
            fontSize=8,
            leading=11,
            textColor=colors.HexColor(WHITE),
        ),
        "summary_right": ParagraphStyle(
            "HistorySummaryRight",
            parent=base_styles["Normal"],
            fontSize=8,
            leading=11,
            textColor=colors.HexColor(MUTED),
            alignment=TA_RIGHT,
        ),
        "booking_reference": ParagraphStyle(
            "HistoryBookingReference",
            parent=base_styles["Normal"],
            fontSize=8,
            leading=11,
            textColor=colors.HexColor(WHITE),
            wordWrap="CJK",
        ),
        "status": ParagraphStyle(
            "HistoryStatus",
            parent=base_styles["Normal"],
            fontSize=8,
            leading=11,
            alignment=TA_RIGHT,
        ),
        "detail": ParagraphStyle(
            "HistoryDetail",
            parent=base_styles["Normal"],
            fontSize=7.5,
            leading=10,
            textColor=colors.HexColor(WHITE),
            wordWrap="CJK",
        ),
        "event_title": ParagraphStyle(
            "HistoryEventTitle",
            parent=base_styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=13,
            textColor=colors.HexColor(WHITE),
            wordWrap="CJK",
        ),
        "amount": ParagraphStyle(
            "HistoryAmount",
            parent=base_styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=13,
            textColor=colors.HexColor(BLUE_LIGHT),
            alignment=TA_RIGHT,
        ),
    }

    page_width = A4[0] - document.leftMargin - document.rightMargin
    generated_date = datetime.now().strftime("%d %b %Y")
    booking_word = "booking" if len(bookings) == 1 else "bookings"

    summary_left = Paragraph(
        f'<font color="{BLUE}"><b>{len(bookings)}</b></font> '
        f"<b>{escape(booking_word)}</b> on record",
        styles["summary"],
    )
    summary_right = _paragraph(
        f"Prepared {generated_date}",
        styles["summary_right"],
    )

    summary = Table(
        [[summary_left, summary_right]],
        colWidths=[page_width / 2, page_width / 2],
    )
    summary.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(SURFACE_RAISED)),
        ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor(BORDER)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))

    elements = [
        Paragraph("TicketFlow", styles["brand"]),
        Paragraph("YOUR BOOKING HISTORY", styles["section_title"]),
        Paragraph(
            f"Booking records for the past {escape(period_label)}, "
            f"ending {generated_date}.",
            styles["subtitle"],
        ),
        Spacer(1, 0.35 * cm),
        summary,
        Spacer(1, 0.4 * cm),
    ]

    for index, booking in enumerate(bookings):
        booking_elements = [_booking_card(booking, styles, page_width)]
        if index < len(bookings) - 1:
            booking_elements.append(Spacer(1, 0.32 * cm))
        elements.append(KeepTogether(booking_elements))

    document.build(
        elements,
        onFirstPage=_draw_page,
        onLaterPages=_draw_page,
    )
    return buffer.getvalue()