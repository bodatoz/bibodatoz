# apps/keuangan/pdf_generators.py

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm, mm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
from reportlab.pdfgen import canvas
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from decimal import Decimal
from io import BytesIO
import qrcode
from django.conf import settings


class NumberedCanvas(canvas.Canvas):
    """Custom canvas to add page numbers"""

    def __init__(self, *args, **kwargs):
        canvas.Canvas.__init__(self, *args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_number(num_pages)
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)

    def draw_page_number(self, page_count):
        self.setFont("Helvetica", 8)
        self.drawRightString(
            A4[0] - 20*mm, 10*mm,
            f"Page {self._pageNumber} of {page_count}"
        )


def format_currency(amount):
    """Format currency with Indonesian style (dot separator)"""
    if amount is None:
        return "0"

    amount_str = f"{float(amount):.2f}"
    parts = amount_str.split('.')
    integer_part = parts[0]

    integer_with_separator = ""
    for i, digit in enumerate(reversed(integer_part)):
        if i > 0 and i % 3 == 0:
            integer_with_separator = "." + integer_with_separator
        integer_with_separator = digit + integer_with_separator

    return f"Rp {integer_with_separator},-"


def generate_qr_code(data, size=100):
    """
    Generate QR Code image

    Args:
        data: String data to encode in QR
        size: Size of QR code in pixels

    Returns:
        BytesIO: QR code image buffer
    """
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=10,
        border=2,
    )
    qr.add_data(data)
    qr.make(fit=True)

    img = qr.make_image(fill_color="black", back_color="white")

    # Convert to BytesIO
    buffer = BytesIO()
    img.save(buffer, format='PNG')
    buffer.seek(0)

    return buffer


class PurchaseOrderPDF:
    """Generate Purchase Order PDF"""

    def __init__(self, po, request=None):
        self.po = po
        self.request = request
        self.buffer = BytesIO()
        self.pagesize = A4
        self.width, self.height = self.pagesize

    def generate(self):
        """Generate the PDF document"""
        doc = SimpleDocTemplate(
            self.buffer,
            pagesize=self.pagesize,
            rightMargin=20*mm,
            leftMargin=20*mm,
            topMargin=15*mm,
            bottomMargin=20*mm,
            title=f"Purchase Order - {self.po.po_number}"
        )

        # Build content
        story = []

        # Add header
        story.extend(self._create_header())
        story.append(Spacer(1, 6*mm))

        # Add PO info
        story.extend(self._create_po_info())
        story.append(Spacer(1, 5*mm))

        # Add supplier info
        story.extend(self._create_supplier_info())
        story.append(Spacer(1, 5*mm))

        # Add items table
        story.extend(self._create_items_table())
        story.append(Spacer(1, 8*mm))

        # Add approval section with QR Code
        story.extend(self._create_approval_section())

        # Build PDF
        doc.build(story, canvasmaker=NumberedCanvas)

        # Get PDF data
        pdf = self.buffer.getvalue()
        self.buffer.close()
        return pdf

    def _create_header(self):
        """Create document header with company info"""
        elements = []
        styles = getSampleStyleSheet()

        left_style = ParagraphStyle(
            'LeftStyle',
            parent=styles['Normal'],
            fontSize=9,
            textColor=colors.HexColor('#1a1a1a'),
            alignment=TA_LEFT,
            leading=11
        )

        title_style = ParagraphStyle(
            'Title',
            parent=styles['Heading1'],
            fontSize=18,
            textColor=colors.HexColor('#000000'),
            alignment=TA_CENTER,
            fontName='Helvetica-Bold',
            spaceAfter=0
        )

        subtitle_style = ParagraphStyle(
            'Subtitle',
            parent=styles['Normal'],
            fontSize=10,
            textColor=colors.HexColor('#404040'),
            alignment=TA_CENTER,
            leading=12
        )

        left_info = Paragraph(
            """<b>INDONESIA PUBLISHING HOUSE</b><br/>
            P.O. Box 1186, Phone 6030392,<br/>
            6042006<br/>
            Bandung 40011""",
            left_style
        )

        elements.append(left_info)
        elements.append(Spacer(1, 8*mm))
        elements.append(Paragraph("PURCHASE ORDER", title_style))
        elements.append(Spacer(1, 2*mm))
        elements.append(
            Paragraph("(Indonesia Publishing House)", subtitle_style))

        return elements

    def _create_po_info(self):
        """Create PO number and date info"""
        elements = []
        styles = getSampleStyleSheet()

        info_left_style = ParagraphStyle(
            'InfoLeftStyle',
            parent=styles['Normal'],
            fontSize=10,
            textColor=colors.HexColor('#1a1a1a'),
            fontName='Helvetica-Bold',
            alignment=TA_LEFT
        )

        info_right_style = ParagraphStyle(
            'InfoRightStyle',
            parent=styles['Normal'],
            fontSize=10,
            textColor=colors.HexColor('#1a1a1a'),
            fontName='Helvetica-Bold',
            alignment=TA_RIGHT
        )

        po_date = self.po.po_date.strftime(
            '%d/%m/%Y') if self.po.po_date else '-'

        data = [
            [
                Paragraph(f"No. {self.po.po_number}", info_left_style),
                Paragraph(f"Date: {po_date}", info_right_style)
            ]
        ]

        table = Table(data, colWidths=[8.5*cm, 8.5*cm])
        table.setStyle(TableStyle([
            ('ALIGN', (0, 0), (0, 0), 'LEFT'),
            ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))

        elements.append(table)
        return elements

    def _create_supplier_info(self):
        """Create supplier and ship-to information"""
        elements = []
        styles = getSampleStyleSheet()

        content_style = ParagraphStyle(
            'ContentStyle',
            parent=styles['Normal'],
            fontSize=9,
            textColor=colors.HexColor('#1a1a1a'),
            leading=12
        )

        supplier_parts = []
        supplier_parts.append(
            f"<b>Purchased From:</b> {self.po.supplier.name}")

        if self.po.supplier.address:
            address_clean = self.po.supplier.address.strip().replace('\n', '<br/>')
            supplier_parts.append(address_clean)

        if self.po.supplier.phone:
            supplier_parts.append(f"Phone: {self.po.supplier.phone}")

        supplier_text = "<br/>".join(supplier_parts)

        ship_to_text = """<b>Ship To:</b> Penerbit Advent Indonesia<br/>
        Jalan Raya Cimindi 72<br/>
        Bandung 40184"""

        data = [
            [
                Paragraph(supplier_text, content_style),
                Paragraph(ship_to_text, content_style)
            ]
        ]

        table = Table(data, colWidths=[8.5*cm, 8.5*cm])
        table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#999999')),
            ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cccccc')),
            ('LEFTPADDING', (0, 0), (-1, -1), 4*mm),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4*mm),
            ('TOPPADDING', (0, 0), (-1, -1), 4*mm),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4*mm),
        ]))

        elements.append(table)
        return elements

    def _create_items_table(self):
        """Create items table with all content centered"""
        elements = []
        styles = getSampleStyleSheet()

        header_style = ParagraphStyle(
            'HeaderStyle',
            parent=styles['Normal'],
            fontSize=10,
            textColor=colors.HexColor('#1a1a1a'),
            fontName='Helvetica-Bold',
            alignment=TA_CENTER,
            leading=12
        )

        cell_center_style = ParagraphStyle(
            'CellCenterStyle',
            parent=styles['Normal'],
            fontSize=9,
            textColor=colors.HexColor('#1a1a1a'),
            alignment=TA_CENTER,
            leading=11
        )

        cell_left_style = ParagraphStyle(
            'CellLeftStyle',
            parent=styles['Normal'],
            fontSize=9,
            textColor=colors.HexColor('#1a1a1a'),
            alignment=TA_LEFT,
            leading=11
        )

        cell_right_style = ParagraphStyle(
            'CellRightStyle',
            parent=styles['Normal'],
            fontSize=9,
            textColor=colors.HexColor('#1a1a1a'),
            alignment=TA_RIGHT,
            leading=11
        )

        data = [
            [
                Paragraph("<b>QUANTITY</b>", header_style),
                Paragraph("<b>UNIT</b>", header_style),
                Paragraph("<b>DESCRIPTION</b>", header_style),
                Paragraph("<b>PRICE</b>", header_style),
            ]
        ]

        items = self.po.items.select_related('item').all()
        total_amount = Decimal('0.00')

        for item in items:
            qty = f"{float(item.quantity_ordered):,.0f}".replace(',', '.')
            unit_price = format_currency(item.unit_price)
            line_total = item.quantity_ordered * item.unit_price
            total_amount += line_total

            description = f"{item.item.sku} - {item.item.name}"

            data.append([
                Paragraph(qty, cell_center_style),
                Paragraph(item.item.uom_purchase or 'pcs', cell_center_style),
                Paragraph(description, cell_left_style),
                Paragraph(unit_price, cell_right_style),
            ])

        data.append([
            Paragraph("", cell_center_style),
            Paragraph("", cell_center_style),
            Paragraph("<b>Total:</b>", cell_right_style),
            Paragraph(f"<b>{format_currency(total_amount)}</b>",
                      cell_right_style),
        ])

        table = Table(
            data,
            colWidths=[2.5*cm, 2.5*cm, 8.5*cm, 3.5*cm],
            repeatRows=1
        )

        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e8e8e8')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#1a1a1a')),
            ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 10),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 4*mm),
            ('TOPPADDING', (0, 0), (-1, 0), 4*mm),
            ('ALIGN', (0, 1), (0, -2), 'CENTER'),
            ('ALIGN', (1, 1), (1, -2), 'CENTER'),
            ('ALIGN', (2, 1), (2, -2), 'LEFT'),
            ('ALIGN', (3, 1), (3, -2), 'RIGHT'),
            ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#e8e8e8')),
            ('FONTNAME', (2, -1), (-1, -1), 'Helvetica-Bold'),
            ('ALIGN', (2, -1), (2, -1), 'RIGHT'),
            ('ALIGN', (3, -1), (3, -1), 'RIGHT'),
            ('TOPPADDING', (0, -1), (-1, -1), 4*mm),
            ('BOTTOMPADDING', (0, -1), (-1, -1), 4*mm),
            ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#999999')),
            ('LINEBELOW', (0, 0), (-1, 0), 1, colors.HexColor('#666666')),
            ('LINEABOVE', (0, -1), (-1, -1), 1, colors.HexColor('#666666')),
            ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cccccc')),
            ('LEFTPADDING', (0, 0), (-1, -1), 3*mm),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3*mm),
            ('TOPPADDING', (0, 1), (-1, -2), 3*mm),
            ('BOTTOMPADDING', (0, 1), (-1, -2), 3*mm),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))

        elements.append(table)
        return elements

    def _create_approval_section(self):
        """Create approval signature section with QR Code"""
        elements = []
        styles = getSampleStyleSheet()

        label_style = ParagraphStyle(
            'ApprovalLabel',
            parent=styles['Normal'],
            fontSize=9,
            textColor=colors.HexColor('#1a1a1a'),
            alignment=TA_CENTER,
            fontName='Helvetica-Bold',
            leading=11
        )

        name_style = ParagraphStyle(
            'ApprovalName',
            parent=styles['Normal'],
            fontSize=10,
            textColor=colors.HexColor('#1a1a1a'),
            alignment=TA_CENTER,
            fontName='Helvetica-Bold',
            leading=12
        )

        date_style = ParagraphStyle(
            'ApprovalDate',
            parent=styles['Normal'],
            fontSize=9,
            textColor=colors.HexColor('#505050'),
            alignment=TA_CENTER,
            leading=11
        )

        # Determine approval status
        if self.po.status in ['approved', 'partial', 'completed']:
            # ✅ FIXED: Generate verification URL for QR Code
            from django.conf import settings

            # Use SITE_URL from settings
            site_url = getattr(settings, 'SITE_URL', 'http://localhost:8000')

            # Remove trailing slash if exists
            site_url = site_url.rstrip('/')

            # Build verification URL
            verification_path = f'/keuangan/po/{self.po.po_number}/verify/'
            verification_url = f"{site_url}{verification_path}"

            print(f"✅ QR Code URL: {verification_url}")  # DEBUG

            # Generate QR Code
            qr_buffer = generate_qr_code(verification_url, size=100)
            qr_image = Image(qr_buffer, width=25*mm, height=25*mm)

            # ✅ NEW: Get approval signature (prioritize approval_signature from PO)
            approver_signature = None

            # First, try to use approval signature (signed during approval)
            if self.po.approval_signature:
                try:
                    import base64
                    from io import BytesIO

                    # Extract base64 data
                    signature_data = self.po.approval_signature
                    if 'base64,' in signature_data:
                        signature_data = signature_data.split('base64,')[1]

                    # Decode and create image
                    img_data = base64.b64decode(signature_data)
                    img_buffer = BytesIO(img_data)
                    approver_signature = Image(
                        img_buffer, width=25*mm, height=15*mm)
                except Exception as e:
                    print(f"Error loading approval signature: {e}")
                    approver_signature = None

            # Fallback to profile signature if approval signature not available
            if not approver_signature and self.po.approved_by and self.po.approved_by.signature:
                try:
                    sig_path = self.po.approved_by.signature.path
                    approver_signature = Image(
                        sig_path, width=25*mm, height=15*mm)
                except Exception as e:
                    print(f"Error loading profile signature: {e}")
                    approver_signature = None

            # If no signature available, use placeholder
            if not approver_signature:
                approver_signature = Paragraph("&nbsp;", name_style)

            approver_name = self.po.approved_by.full_name if self.po.approved_by else '-'
            approval_date = self.po.approved_at.strftime(
                '%d/%m/%Y') if self.po.approved_at else '-'

            data = [
                [
                    Paragraph("<b>Approved</b>", label_style),
                    Paragraph("<b>Management Approval</b>", label_style),
                ],
                [
                    Paragraph("&nbsp;", name_style),
                    approver_signature,  # ✅ Approval signature or profile signature
                ],
                [
                    Paragraph(self.po.created_by.full_name, name_style),
                    Paragraph(approver_name, name_style),
                ],
                [
                    Paragraph(self.po.created_at.strftime(
                        '%d/%m/%Y'), date_style),
                    Paragraph(approval_date, date_style),
                ],
                [
                    Paragraph("", name_style),
                    qr_image,  # QR Code for verification
                ],
                [
                    Paragraph("", name_style),
                    Paragraph("<i>Scan untuk verifikasi</i>", date_style),
                ],
            ]

            row_heights = [8*mm, 15*mm, 8*mm, 7*mm, 28*mm, 5*mm]

        elif self.po.status == 'pending_approval':
            data = [
                [
                    Paragraph("<b>Approved</b>", label_style),
                    Paragraph("<b>Management Approval</b>", label_style),
                ],
                [
                    Paragraph("&nbsp;", name_style),
                    Paragraph("&nbsp;", name_style),
                ],
                [
                    Paragraph(self.po.created_by.full_name, name_style),
                    Paragraph("<i>PENDING</i>", name_style),
                ],
                [
                    Paragraph(self.po.created_at.strftime(
                        '%d/%m/%Y'), date_style),
                    Paragraph("-", date_style),
                ],
            ]
            row_heights = [8*mm, 12*mm, 8*mm, 7*mm]

        else:
            data = [
                [
                    Paragraph("<b>Approved</b>", label_style),
                    Paragraph("<b>Management Approval</b>", label_style),
                ],
                [
                    Paragraph("&nbsp;", name_style),
                    Paragraph("&nbsp;", name_style),
                ],
                [
                    Paragraph("-", name_style),
                    Paragraph("-", name_style),
                ],
                [
                    Paragraph("-", date_style),
                    Paragraph("-", date_style),
                ],
            ]
            row_heights = [8*mm, 12*mm, 8*mm, 7*mm]

        table = Table(data, colWidths=[8.5*cm, 8.5*cm],
                      rowHeights=row_heights)
        table.setStyle(TableStyle([
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#999999')),
            ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cccccc')),
            ('LINEBELOW', (0, 0), (-1, 0), 0.75, colors.HexColor('#666666')),
            ('LEFTPADDING', (0, 0), (-1, -1), 3*mm),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3*mm),
            ('TOPPADDING', (0, 0), (-1, -1), 2*mm),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2*mm),
        ]))

        elements.append(table)

        if self.po.status == 'declined' and self.po.decline_reason:
            note_style = ParagraphStyle(
                'NoteStyle',
                parent=styles['Normal'],
                fontSize=9,
                textColor=colors.HexColor('#dc2626'),
                fontName='Helvetica-Bold',
                alignment=TA_CENTER
            )
            elements.append(Spacer(1, 3*mm))
            elements.append(Paragraph(
                f"<b>DECLINED:</b> {self.po.decline_reason}",
                note_style
            ))

        return elements


def generate_po_pdf(po, request=None):
    """
    Generate Purchase Order PDF

    Args:
        po: PurchaseOrder instance
        request: HttpRequest object (optional, for building absolute URLs)

    Returns:
        BytesIO: PDF file buffer
    """
    generator = PurchaseOrderPDF(po, request=request)
    return generator.generate()
