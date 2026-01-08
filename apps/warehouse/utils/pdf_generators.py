# apps/warehouse/utils/pdf_generators.py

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


class GeneralRequisitionPDF:
    """Generate General Requisition PDF"""

    def __init__(self, gr, request=None):
        self.gr = gr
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
            title=f"General Requisition - {self.gr.gr_number}"
        )

        # Build content
        story = []

        # Add header
        story.extend(self._create_header())
        story.append(Spacer(1, 6*mm))

        # Add GR info
        story.extend(self._create_gr_info())
        story.append(Spacer(1, 5*mm))

        # Add items table
        story.extend(self._create_items_table())
        story.append(Spacer(1, 8*mm))

        # Add signature section
        story.extend(self._create_signature_section())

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
        elements.append(Paragraph("GENERAL REQUISITION", title_style))
        elements.append(Spacer(1, 2*mm))
        elements.append(
            Paragraph("(Permintaan Pengadaan Barang)", subtitle_style))

        return elements

    def _create_gr_info(self):
        """Create GR number and info"""
        elements = []
        styles = getSampleStyleSheet()

        info_style = ParagraphStyle(
            'InfoStyle',
            parent=styles['Normal'],
            fontSize=10,
            textColor=colors.HexColor('#1a1a1a'),
            fontName='Helvetica-Bold',
            alignment=TA_LEFT
        )

        # Status color
        status_colors = {
            'draft': '#f59e0b',
            'pending_approval': '#eab308',
            'approved': '#10b981',
            'declined': '#ef4444',
            'completed': '#3b82f6',
        }
        status_color = status_colors.get(self.gr.status, '#6b7280')

        data = [
            [
                Paragraph(f"<b>No.</b> {self.gr.gr_number}", info_style),
                Paragraph(
                    f"<b>Date:</b> {self.gr.created_at.strftime('%d/%m/%Y')}", info_style),
            ],
            [
                Paragraph(
                    f"<b>Type:</b> {self.gr.get_jenis_permintaan_display()}", info_style),
                Paragraph(
                    f"<b>Status:</b> <font color='{status_color}'>{self.gr.get_status_display()}</font>", info_style),
            ],
        ]

        table = Table(data, colWidths=[8.5*cm, 8.5*cm])
        table.setStyle(TableStyle([
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 2*mm),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2*mm),
        ]))

        elements.append(table)
        return elements

    def _create_items_table(self):
        """Create items table"""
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

        data = [
            [
                Paragraph("<b>NO</b>", header_style),
                Paragraph("<b>SKU</b>", header_style),
                Paragraph("<b>ITEM NAME</b>", header_style),
                Paragraph("<b>QUANTITY</b>", header_style),
                Paragraph("<b>UOM</b>", header_style),
                Paragraph("<b>NOTES</b>", header_style),
            ]
        ]

        items = self.gr.items.select_related('item').all()

        for idx, item in enumerate(items, 1):
            qty = f"{float(item.quantity_requested):,.2f}".replace(',', '.')
            notes = item.notes if item.notes else '-'

            data.append([
                Paragraph(str(idx), cell_center_style),
                Paragraph(item.item.sku, cell_center_style),
                Paragraph(item.item.name, cell_left_style),
                Paragraph(qty, cell_center_style),
                Paragraph(item.item.uom_purchase or 'pcs', cell_center_style),
                Paragraph(notes, cell_left_style),
            ])

        table = Table(
            data,
            colWidths=[1*cm, 2.5*cm, 6*cm, 2*cm, 1.5*cm, 4*cm],
            repeatRows=1
        )

        table.setStyle(TableStyle([
            # Header
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e8e8e8')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#1a1a1a')),
            ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 10),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 4*mm),
            ('TOPPADDING', (0, 0), (-1, 0), 4*mm),

            # Body
            ('ALIGN', (0, 1), (0, -1), 'CENTER'),  # NO
            ('ALIGN', (1, 1), (1, -1), 'CENTER'),  # SKU
            ('ALIGN', (2, 1), (2, -1), 'LEFT'),    # Item Name
            ('ALIGN', (3, 1), (3, -1), 'CENTER'),  # Quantity
            ('ALIGN', (4, 1), (4, -1), 'CENTER'),  # UOM
            ('ALIGN', (5, 1), (5, -1), 'LEFT'),    # Notes

            # Borders
            ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#999999')),
            ('LINEBELOW', (0, 0), (-1, 0), 1, colors.HexColor('#666666')),
            ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cccccc')),

            # Padding
            ('LEFTPADDING', (0, 0), (-1, -1), 3*mm),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3*mm),
            ('TOPPADDING', (0, 1), (-1, -1), 3*mm),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 3*mm),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))

        elements.append(table)
        return elements

    def _create_signature_section(self):
        """Create signature section with submitter and supervisor signatures + QR Codes"""
        elements = []
        styles = getSampleStyleSheet()

        label_style = ParagraphStyle(
            'SignatureLabel',
            parent=styles['Normal'],
            fontSize=9,
            textColor=colors.HexColor('#1a1a1a'),
            alignment=TA_CENTER,
            fontName='Helvetica-Bold',
            leading=11
        )

        name_style = ParagraphStyle(
            'SignatureName',
            parent=styles['Normal'],
            fontSize=10,
            textColor=colors.HexColor('#1a1a1a'),
            alignment=TA_CENTER,
            fontName='Helvetica-Bold',
            leading=12
        )

        date_style = ParagraphStyle(
            'SignatureDate',
            parent=styles['Normal'],
            fontSize=9,
            textColor=colors.HexColor('#505050'),
            alignment=TA_CENTER,
            leading=11
        )

        # ✅ Generate QR Code URL (same for both - points to verification page)
        site_url = getattr(settings, 'SITE_URL', 'http://localhost:8000')
        site_url = site_url.rstrip('/')
        verification_path = f'/warehouse/gr/{self.gr.gr_number}/verify/'
        verification_url = f"{site_url}{verification_path}"

        print(f"✅ GR QR Code URL: {verification_url}")

        # ✅ Get submitter signature
        submitter_signature = None
        if self.gr.submitter_signature:
            try:
                import base64
                signature_data = self.gr.submitter_signature
                if 'base64,' in signature_data:
                    signature_data = signature_data.split('base64,')[1]

                img_data = base64.b64decode(signature_data)
                img_buffer = BytesIO(img_data)
                submitter_signature = Image(
                    img_buffer, width=25*mm, height=15*mm)
            except Exception as e:
                print(f"Error loading submitter signature: {e}")
                submitter_signature = None

        if not submitter_signature:
            submitter_signature = Paragraph("&nbsp;", name_style)

        # ✅ Get supervisor signature (if approved)
        supervisor_signature = None
        if self.gr.status == 'approved' and self.gr.supervisor_signature:
            try:
                import base64
                signature_data = self.gr.supervisor_signature
                if 'base64,' in signature_data:
                    signature_data = signature_data.split('base64,')[1]

                img_data = base64.b64decode(signature_data)
                img_buffer = BytesIO(img_data)
                supervisor_signature = Image(
                    img_buffer, width=25*mm, height=15*mm)
            except Exception as e:
                print(f"Error loading supervisor signature: {e}")
                supervisor_signature = None

        # Fallback to profile signature if approval signature not available
        if not supervisor_signature and self.gr.status == 'approved' and self.gr.approved_by:
            if hasattr(self.gr.approved_by, 'signature') and self.gr.approved_by.signature:
                try:
                    sig_path = self.gr.approved_by.signature.path
                    supervisor_signature = Image(
                        sig_path, width=25*mm, height=15*mm)
                except Exception as e:
                    print(f"Error loading supervisor profile signature: {e}")
                    supervisor_signature = None

        if not supervisor_signature:
            supervisor_signature = Paragraph("&nbsp;", name_style)

        # ✅ Build signature table based on status
        if self.gr.status == 'approved':
            # ✅ Generate QR Code (reuse same URL for both columns)
            qr_buffer_submitter = generate_qr_code(verification_url, size=100)
            qr_image_submitter = Image(
                qr_buffer_submitter, width=25*mm, height=25*mm)

            qr_buffer_supervisor = generate_qr_code(verification_url, size=100)
            qr_image_supervisor = Image(
                qr_buffer_supervisor, width=25*mm, height=25*mm)

            supervisor_name = self.gr.approved_by.full_name if self.gr.approved_by else '-'
            approval_date = self.gr.approved_at.strftime(
                '%d/%m/%Y') if self.gr.approved_at else '-'

            data = [
                [
                    Paragraph("<b>Requested By</b>", label_style),
                    Paragraph("<b>Approved By</b>", label_style),
                ],
                [
                    submitter_signature,
                    supervisor_signature,
                ],
                [
                    Paragraph(self.gr.created_by_fullname, name_style),
                    Paragraph(supervisor_name, name_style),
                ],
                [
                    Paragraph(self.gr.created_at.strftime(
                        '%d/%m/%Y'), date_style),
                    Paragraph(approval_date, date_style),
                ],
                [
                    qr_image_submitter,  # ✅ QR Code for submitter column
                    qr_image_supervisor,  # ✅ QR Code for supervisor column
                ],
                [
                    Paragraph("<i>Scan untuk verifikasi</i>", date_style),
                    Paragraph("<i>Scan untuk verifikasi</i>", date_style),
                ],
            ]
            row_heights = [8*mm, 15*mm, 8*mm, 7*mm, 28*mm, 5*mm]

        elif self.gr.status == 'pending_approval':
            # ✅ Submitter has QR, supervisor pending
            qr_buffer_submitter = generate_qr_code(verification_url, size=100)
            qr_image_submitter = Image(
                qr_buffer_submitter, width=25*mm, height=25*mm)

            data = [
                [
                    Paragraph("<b>Requested By</b>", label_style),
                    Paragraph("<b>Supervisor Approval</b>", label_style),
                ],
                [
                    submitter_signature,
                    Paragraph("&nbsp;", name_style),
                ],
                [
                    Paragraph(self.gr.created_by_fullname, name_style),
                    Paragraph("<i>PENDING</i>", name_style),
                ],
                [
                    Paragraph(self.gr.created_at.strftime(
                        '%d/%m/%Y'), date_style),
                    Paragraph("-", date_style),
                ],
                [
                    qr_image_submitter,  # ✅ QR Code for submitter
                    # No QR for pending supervisor
                    Paragraph("&nbsp;", name_style),
                ],
                [
                    Paragraph("<i>Scan untuk verifikasi</i>", date_style),
                    Paragraph("&nbsp;", date_style),
                ],
            ]
            row_heights = [8*mm, 15*mm, 8*mm, 7*mm, 28*mm, 5*mm]

        elif self.gr.status == 'declined':
            # ✅ Submitter has QR, supervisor declined (no QR)
            qr_buffer_submitter = generate_qr_code(verification_url, size=100)
            qr_image_submitter = Image(
                qr_buffer_submitter, width=25*mm, height=25*mm)

            declined_name = self.gr.declined_by.full_name if self.gr.declined_by else '-'
            declined_date = self.gr.declined_at.strftime(
                '%d/%m/%Y') if self.gr.declined_at else '-'

            data = [
                [
                    Paragraph("<b>Requested By</b>", label_style),
                    Paragraph("<b>Declined By</b>", label_style),
                ],
                [
                    submitter_signature,
                    Paragraph("&nbsp;", name_style),
                ],
                [
                    Paragraph(self.gr.created_by_fullname, name_style),
                    Paragraph(declined_name, name_style),
                ],
                [
                    Paragraph(self.gr.created_at.strftime(
                        '%d/%m/%Y'), date_style),
                    Paragraph(declined_date, date_style),
                ],
                [
                    qr_image_submitter,  # ✅ QR Code for submitter
                    Paragraph("&nbsp;", name_style),  # No QR for decline
                ],
                [
                    Paragraph("<i>Scan untuk verifikasi</i>", date_style),
                    Paragraph("&nbsp;", date_style),
                ],
            ]
            row_heights = [8*mm, 15*mm, 8*mm, 7*mm, 28*mm, 5*mm]

        else:
            # Draft or other status - no signatures, no QR codes
            data = [
                [
                    Paragraph("<b>Requested By</b>", label_style),
                    Paragraph("<b>Supervisor Approval</b>", label_style),
                ],
                [
                    Paragraph("&nbsp;", name_style),
                    Paragraph("&nbsp;", name_style),
                ],
                [
                    Paragraph(
                        self.gr.created_by_fullname if self.gr.status != 'draft' else '-', name_style),
                    Paragraph("-", name_style),
                ],
                [
                    Paragraph(self.gr.created_at.strftime('%d/%m/%Y')
                              if self.gr.status != 'draft' else '-', date_style),
                    Paragraph("-", date_style),
                ],
            ]
            row_heights = [8*mm, 12*mm, 8*mm, 7*mm]

        table = Table(data, colWidths=[8.5*cm, 8.5*cm], rowHeights=row_heights)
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

        # Add decline reason if declined
        if self.gr.status == 'declined' and self.gr.decline_reason:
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
                f"<b>DECLINED REASON:</b> {self.gr.decline_reason}",
                note_style
            ))

        # Add approval notes if approved
        if self.gr.status == 'approved' and self.gr.approval_notes:
            note_style = ParagraphStyle(
                'NoteStyle',
                parent=styles['Normal'],
                fontSize=9,
                textColor=colors.HexColor('#10b981'),
                fontName='Helvetica',
                alignment=TA_CENTER
            )
            elements.append(Spacer(1, 3*mm))
            elements.append(Paragraph(
                f"<b>Notes:</b> {self.gr.approval_notes}",
                note_style
            ))

        return elements


def generate_gr_pdf(gr, request=None):
    """
    Generate General Requisition PDF

    Args:
        gr: GeneralRequisition instance
        request: HttpRequest object (optional)

    Returns:
        bytes: PDF file data
    """
    generator = GeneralRequisitionPDF(gr, request=request)
    return generator.generate()


# apps/warehouse/utils/pdf_generators.py
# Tambahkan class baru di file yang sama

class JobRequisitionPDF:
    """Generate Job Requisition PDF with Digital Signatures"""

    def __init__(self, req, request=None):
        self.req = req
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
            title=f"Job Requisition - {self.req.req_number}"
        )

        # Build content
        story = []

        # Add header
        story.extend(self._create_header())
        story.append(Spacer(1, 6*mm))

        # Add requisition info
        story.extend(self._create_req_info())
        story.append(Spacer(1, 5*mm))

        # Add items table
        story.extend(self._create_items_table())
        story.append(Spacer(1, 8*mm))

        # Add signature section
        story.extend(self._create_signature_section())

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
        elements.append(Paragraph("JOB REQUISITION", title_style))
        elements.append(Spacer(1, 2*mm))
        elements.append(
            Paragraph("(Permintaan Pengambilan Barang untuk Job)", subtitle_style))

        return elements

    def _create_req_info(self):
        """Create requisition info"""
        elements = []
        styles = getSampleStyleSheet()

        info_style = ParagraphStyle(
            'InfoStyle',
            parent=styles['Normal'],
            fontSize=10,
            textColor=colors.HexColor('#1a1a1a'),
            fontName='Helvetica-Bold',
            alignment=TA_LEFT
        )

        # Status color
        status_colors = {
            'draft': '#f59e0b',
            'pending_supervisor': '#eab308',
            'approved_supervisor': '#10b981',
            'rejected_supervisor': '#ef4444',
            'pending_manager': '#fb923c',
            'approved': '#10b981',
            'rejected': '#ef4444',
            'processing': '#3b82f6',
            'completed': '#6366f1',
        }
        status_color = status_colors.get(self.req.status, '#6b7280')

        job_ref = self.req.get_job_reference()

        data = [
            [
                Paragraph(f"<b>No.</b> {self.req.req_number}", info_style),
                Paragraph(
                    f"<b>Date:</b> {self.req.created_at.strftime('%d/%m/%Y')}", info_style),
            ],
            [
                Paragraph(f"<b>Job Number:</b> {job_ref}", info_style),
                Paragraph(
                    f"<b>Status:</b> <font color='{status_color}'>{self.req.get_status_display()}</font>", info_style),
            ],
        ]

        table = Table(data, colWidths=[8.5*cm, 8.5*cm])
        table.setStyle(TableStyle([
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 2*mm),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2*mm),
        ]))

        elements.append(table)
        return elements

    def _create_items_table(self):
        """Create items table"""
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

        data = [
            [
                Paragraph("<b>NO</b>", header_style),
                Paragraph("<b>SKU</b>", header_style),
                Paragraph("<b>ITEM NAME</b>", header_style),
                Paragraph("<b>QTY</b>", header_style),
                Paragraph("<b>UOM</b>", header_style),
                Paragraph("<b>NOTES</b>", header_style),
            ]
        ]

        items = self.req.items.select_related('item').all()

        for idx, item in enumerate(items, 1):
            qty = f"{float(item.quantity_requested):,.2f}".replace(',', '.')
            notes = item.notes if item.notes else '-'

            data.append([
                Paragraph(str(idx), cell_center_style),
                Paragraph(item.item.sku, cell_center_style),
                Paragraph(item.item.name, cell_left_style),
                Paragraph(qty, cell_center_style),
                Paragraph(item.item.uom_usage or 'pcs', cell_center_style),
                Paragraph(notes, cell_left_style),
            ])

        table = Table(
            data,
            colWidths=[1*cm, 2.5*cm, 6*cm, 2*cm, 1.5*cm, 4*cm],
            repeatRows=1
        )

        table.setStyle(TableStyle([
            # Header
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e8e8e8')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#1a1a1a')),
            ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 10),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 4*mm),
            ('TOPPADDING', (0, 0), (-1, 0), 4*mm),

            # Body
            ('ALIGN', (0, 1), (0, -1), 'CENTER'),  # NO
            ('ALIGN', (1, 1), (1, -1), 'CENTER'),  # SKU
            ('ALIGN', (2, 1), (2, -1), 'LEFT'),    # Item Name
            ('ALIGN', (3, 1), (3, -1), 'CENTER'),  # Quantity
            ('ALIGN', (4, 1), (4, -1), 'CENTER'),  # UOM
            ('ALIGN', (5, 1), (5, -1), 'LEFT'),    # Notes

            # Borders
            ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#999999')),
            ('LINEBELOW', (0, 0), (-1, 0), 1, colors.HexColor('#666666')),
            ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cccccc')),

            # Padding
            ('LEFTPADDING', (0, 0), (-1, -1), 3*mm),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3*mm),
            ('TOPPADDING', (0, 1), (-1, -1), 3*mm),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 3*mm),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))

        elements.append(table)
        return elements

    def _create_signature_section(self):
        """Create signature section with 3 columns: Submitter, Supervisor, Manager"""
        elements = []
        styles = getSampleStyleSheet()

        label_style = ParagraphStyle(
            'SignatureLabel',
            parent=styles['Normal'],
            fontSize=9,
            textColor=colors.HexColor('#1a1a1a'),
            alignment=TA_CENTER,
            fontName='Helvetica-Bold',
            leading=11
        )

        name_style = ParagraphStyle(
            'SignatureName',
            parent=styles['Normal'],
            fontSize=9,
            textColor=colors.HexColor('#1a1a1a'),
            alignment=TA_CENTER,
            fontName='Helvetica-Bold',
            leading=11
        )

        date_style = ParagraphStyle(
            'SignatureDate',
            parent=styles['Normal'],
            fontSize=8,
            textColor=colors.HexColor('#505050'),
            alignment=TA_CENTER,
            leading=10
        )

        # ✅ Generate QR Code URL
        site_url = getattr(settings, 'SITE_URL', 'http://localhost:8000')
        site_url = site_url.rstrip('/')
        verification_path = f'/warehouse/job-req/{self.req.req_number}/verify/'
        verification_url = f"{site_url}{verification_path}"

        print(f"✅ Job Req QR Code URL: {verification_url}")

        # Helper function to load signature
        def load_signature(signature_data):
            if not signature_data:
                return Paragraph("&nbsp;", name_style)

            try:
                import base64
                if 'base64,' in signature_data:
                    signature_data = signature_data.split('base64,')[1]

                img_data = base64.b64decode(signature_data)
                img_buffer = BytesIO(img_data)
                return Image(img_buffer, width=20*mm, height=12*mm)
            except Exception as e:
                print(f"Error loading signature: {e}")
                return Paragraph("&nbsp;", name_style)

        # ✅ Get submitter signature
        submitter_signature = load_signature(self.req.submitter_signature)

        # ✅ Get supervisor signature
        supervisor_signature = load_signature(self.req.supervisor_signature)

        # ✅ Get manager signature
        manager_signature = load_signature(self.req.manager_signature)

        # ✅ Build signature table based on status
        if self.req.status == 'approved':
            # All 3 signatures present
            qr_buffer_1 = generate_qr_code(verification_url, size=80)
            qr_image_1 = Image(qr_buffer_1, width=20*mm, height=20*mm)

            qr_buffer_2 = generate_qr_code(verification_url, size=80)
            qr_image_2 = Image(qr_buffer_2, width=20*mm, height=20*mm)

            qr_buffer_3 = generate_qr_code(verification_url, size=80)
            qr_image_3 = Image(qr_buffer_3, width=20*mm, height=20*mm)

            data = [
                [
                    Paragraph("<b>Requested By</b>", label_style),
                    Paragraph("<b>Supervisor</b>", label_style),
                    Paragraph("<b>Manager</b>", label_style),
                ],
                [
                    submitter_signature,
                    supervisor_signature,
                    manager_signature,
                ],
                [
                    Paragraph(self.req.created_by_fullname, name_style),
                    Paragraph(
                        self.req.supervisor_approved_by.full_name if self.req.supervisor_approved_by else '-', name_style),
                    Paragraph(
                        self.req.manager_approved_by.full_name if self.req.manager_approved_by else '-', name_style),
                ],
                [
                    Paragraph(self.req.created_at.strftime(
                        '%d/%m/%Y'), date_style),
                    Paragraph(self.req.supervisor_approved_at.strftime(
                        '%d/%m/%Y') if self.req.supervisor_approved_at else '-', date_style),
                    Paragraph(self.req.manager_approved_at.strftime(
                        '%d/%m/%Y') if self.req.manager_approved_at else '-', date_style),
                ],
                [
                    qr_image_1,
                    qr_image_2,
                    qr_image_3,
                ],
                [
                    Paragraph("<i>Scan to verify</i>", date_style),
                    Paragraph("<i>Scan to verify</i>", date_style),
                    Paragraph("<i>Scan to verify</i>", date_style),
                ],
            ]
            row_heights = [7*mm, 13*mm, 7*mm, 6*mm, 22*mm, 5*mm]

        elif self.req.status == 'pending_manager':
            # Submitter + Supervisor have signatures, Manager pending
            qr_buffer_1 = generate_qr_code(verification_url, size=80)
            qr_image_1 = Image(qr_buffer_1, width=20*mm, height=20*mm)

            qr_buffer_2 = generate_qr_code(verification_url, size=80)
            qr_image_2 = Image(qr_buffer_2, width=20*mm, height=20*mm)

            data = [
                [
                    Paragraph("<b>Requested By</b>", label_style),
                    Paragraph("<b>Supervisor</b>", label_style),
                    Paragraph("<b>Manager</b>", label_style),
                ],
                [
                    submitter_signature,
                    supervisor_signature,
                    Paragraph("&nbsp;", name_style),
                ],
                [
                    Paragraph(self.req.created_by_fullname, name_style),
                    Paragraph(
                        self.req.supervisor_approved_by.full_name if self.req.supervisor_approved_by else '-', name_style),
                    Paragraph("<i>PENDING</i>", name_style),
                ],
                [
                    Paragraph(self.req.created_at.strftime(
                        '%d/%m/%Y'), date_style),
                    Paragraph(self.req.supervisor_approved_at.strftime(
                        '%d/%m/%Y') if self.req.supervisor_approved_at else '-', date_style),
                    Paragraph("-", date_style),
                ],
                [
                    qr_image_1,
                    qr_image_2,
                    Paragraph("&nbsp;", name_style),
                ],
                [
                    Paragraph("<i>Scan to verify</i>", date_style),
                    Paragraph("<i>Scan to verify</i>", date_style),
                    Paragraph("&nbsp;", date_style),
                ],
            ]
            row_heights = [7*mm, 13*mm, 7*mm, 6*mm, 22*mm, 5*mm]

        elif self.req.status == 'pending_supervisor':
            # Only submitter has signature
            qr_buffer_1 = generate_qr_code(verification_url, size=80)
            qr_image_1 = Image(qr_buffer_1, width=20*mm, height=20*mm)

            data = [
                [
                    Paragraph("<b>Requested By</b>", label_style),
                    Paragraph("<b>Supervisor</b>", label_style),
                    Paragraph("<b>Manager</b>", label_style),
                ],
                [
                    submitter_signature,
                    Paragraph("&nbsp;", name_style),
                    Paragraph("&nbsp;", name_style),
                ],
                [
                    Paragraph(self.req.created_by_fullname, name_style),
                    Paragraph("<i>PENDING</i>", name_style),
                    Paragraph("<i>PENDING</i>", name_style),
                ],
                [
                    Paragraph(self.req.created_at.strftime(
                        '%d/%m/%Y'), date_style),
                    Paragraph("-", date_style),
                    Paragraph("-", date_style),
                ],
                [
                    qr_image_1,
                    Paragraph("&nbsp;", name_style),
                    Paragraph("&nbsp;", name_style),
                ],
                [
                    Paragraph("<i>Scan to verify</i>", date_style),
                    Paragraph("&nbsp;", date_style),
                    Paragraph("&nbsp;", date_style),
                ],
            ]
            row_heights = [7*mm, 13*mm, 7*mm, 6*mm, 22*mm, 5*mm]

        elif self.req.status in ['rejected_supervisor', 'rejected']:
            # Show rejection info
            qr_buffer_1 = generate_qr_code(verification_url, size=80)
            qr_image_1 = Image(qr_buffer_1, width=20*mm, height=20*mm)

            rejected_by_user = self.req.supervisor_rejected_by if self.req.status == 'rejected_supervisor' else self.req.manager_rejected_by
            rejected_at = self.req.supervisor_rejected_at if self.req.status == 'rejected_supervisor' else self.req.manager_rejected_at
            rejected_label = "Supervisor" if self.req.status == 'rejected_supervisor' else "Manager"

            data = [
                [
                    Paragraph("<b>Requested By</b>", label_style),
                    Paragraph(
                        f"<b>Rejected By ({rejected_label})</b>", label_style),
                ],
                [
                    submitter_signature,
                    Paragraph("&nbsp;", name_style),
                ],
                [
                    Paragraph(self.req.created_by_fullname, name_style),
                    Paragraph(
                        rejected_by_user.full_name if rejected_by_user else '-', name_style),
                ],
                [
                    Paragraph(self.req.created_at.strftime(
                        '%d/%m/%Y'), date_style),
                    Paragraph(rejected_at.strftime('%d/%m/%Y')
                              if rejected_at else '-', date_style),
                ],
                [
                    qr_image_1,
                    Paragraph("&nbsp;", name_style),
                ],
                [
                    Paragraph("<i>Scan to verify</i>", date_style),
                    Paragraph("&nbsp;", date_style),
                ],
            ]
            row_heights = [7*mm, 13*mm, 7*mm, 6*mm, 22*mm, 5*mm]

        else:
            # Draft or other status - no signatures
            data = [
                [
                    Paragraph("<b>Requested By</b>", label_style),
                    Paragraph("<b>Supervisor</b>", label_style),
                    Paragraph("<b>Manager</b>", label_style),
                ],
                [
                    Paragraph("&nbsp;", name_style),
                    Paragraph("&nbsp;", name_style),
                    Paragraph("&nbsp;", name_style),
                ],
                [
                    Paragraph(
                        self.req.created_by_fullname if self.req.status != 'draft' else '-', name_style),
                    Paragraph("-", name_style),
                    Paragraph("-", name_style),
                ],
                [
                    Paragraph(self.req.created_at.strftime('%d/%m/%Y')
                              if self.req.status != 'draft' else '-', date_style),
                    Paragraph("-", date_style),
                    Paragraph("-", date_style),
                ],
            ]
            row_heights = [7*mm, 10*mm, 7*mm, 6*mm]

        # Determine column widths based on status
        if self.req.status in ['rejected_supervisor', 'rejected']:
            col_widths = [8.5*cm, 8.5*cm]
        else:
            col_widths = [5.67*cm, 5.67*cm, 5.67*cm]

        table = Table(data, colWidths=col_widths, rowHeights=row_heights)
        table.setStyle(TableStyle([
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#999999')),
            ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cccccc')),
            ('LINEBELOW', (0, 0), (-1, 0), 0.75, colors.HexColor('#666666')),
            ('LEFTPADDING', (0, 0), (-1, -1), 2*mm),
            ('RIGHTPADDING', (0, 0), (-1, -1), 2*mm),
            ('TOPPADDING', (0, 0), (-1, -1), 2*mm),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2*mm),
        ]))

        elements.append(table)

        # Add rejection reason if rejected
        if self.req.status == 'rejected_supervisor' and self.req.supervisor_rejection_reason:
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
                f"<b>SUPERVISOR REJECTION REASON:</b> {self.req.supervisor_rejection_reason}",
                note_style
            ))

        if self.req.status == 'rejected' and self.req.manager_rejection_reason:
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
                f"<b>MANAGER REJECTION REASON:</b> {self.req.manager_rejection_reason}",
                note_style
            ))

        # Add approval notes if approved
        if self.req.status == 'approved':
            if self.req.supervisor_approval_notes:
                note_style = ParagraphStyle(
                    'NoteStyle',
                    parent=styles['Normal'],
                    fontSize=9,
                    textColor=colors.HexColor('#10b981'),
                    fontName='Helvetica',
                    alignment=TA_CENTER
                )
                elements.append(Spacer(1, 3*mm))
                elements.append(Paragraph(
                    f"<b>Supervisor Notes:</b> {self.req.supervisor_approval_notes}",
                    note_style
                ))

            if self.req.manager_approval_notes:
                note_style = ParagraphStyle(
                    'NoteStyle',
                    parent=styles['Normal'],
                    fontSize=9,
                    textColor=colors.HexColor('#10b981'),
                    fontName='Helvetica',
                    alignment=TA_CENTER
                )
                elements.append(Spacer(1, 3*mm))
                elements.append(Paragraph(
                    f"<b>Manager Notes:</b> {self.req.manager_approval_notes}",
                    note_style
                ))

        return elements


def generate_job_req_pdf(req, request=None):
    """
    Generate Job Requisition PDF

    Args:
        req: JobRequisition instance
        request: HttpRequest object (optional)

    Returns:
        bytes: PDF file data
    """
    generator = JobRequisitionPDF(req, request=request)
    return generator.generate()
