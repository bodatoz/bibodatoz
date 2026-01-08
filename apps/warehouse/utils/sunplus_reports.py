from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from datetime import datetime


class SunplusReportGenerator:
    """
    Generator untuk membuat laporan dengan format Sunplus
    Compatible dengan sistem finance
    """

    def __init__(self, title, organization_name=""):
        self.title = title
        self.organization_name = organization_name or "ManuTrack Manufacturing System"
        self.page_size = A4
        self.margin = 20 * mm
        self.styles = getSampleStyleSheet()
        self._setup_custom_styles()

    def _setup_custom_styles(self):
        """Setup custom styles for Sunplus format"""
        # Header style
        self.styles.add(ParagraphStyle(
            name='SunplusHeader',
            parent=self.styles['Heading1'],
            fontSize=16,
            textColor=colors.HexColor('#1a1a1a'),
            alignment=TA_CENTER,
            spaceAfter=6,
            fontName='Helvetica-Bold'
        ))

        # Subheader style
        self.styles.add(ParagraphStyle(
            name='SunplusSubHeader',
            parent=self.styles['Normal'],
            fontSize=10,
            textColor=colors.HexColor('#4a4a4a'),
            alignment=TA_CENTER,
            spaceAfter=12,
            fontName='Helvetica'
        ))

        # Report info style
        self.styles.add(ParagraphStyle(
            name='ReportInfo',
            parent=self.styles['Normal'],
            fontSize=9,
            textColor=colors.HexColor('#666666'),
            alignment=TA_LEFT,
            fontName='Helvetica'
        ))

    def _create_header_footer(self, canvas, doc):
        """Create Sunplus-style header and footer"""
        canvas.saveState()

        # Header
        canvas.setFont('Helvetica-Bold', 16)
        canvas.drawCentredString(
            self.page_size[0] / 2.0,
            self.page_size[1] - 30 * mm,
            self.organization_name
        )

        canvas.setFont('Helvetica', 10)
        canvas.drawCentredString(
            self.page_size[0] / 2.0,
            self.page_size[1] - 36 * mm,
            self.title
        )

        # Line under header
        canvas.setStrokeColor(colors.HexColor('#cccccc'))
        canvas.setLineWidth(0.5)
        canvas.line(
            self.margin,
            self.page_size[1] - 40 * mm,
            self.page_size[0] - self.margin,
            self.page_size[1] - 40 * mm
        )

        # Footer
        canvas.setFont('Helvetica', 8)
        canvas.setFillColor(colors.HexColor('#666666'))

        # Page number
        page_num = canvas.getPageNumber()
        canvas.drawRightString(
            self.page_size[0] - self.margin,
            self.margin - 10 * mm,
            f"Page {page_num}"
        )

        # Print date/time
        print_time = datetime.now().strftime("%d/%m/%Y %H:%M")
        canvas.drawString(
            self.margin,
            self.margin - 10 * mm,
            f"Printed: {print_time}"
        )

        # Line above footer
        canvas.setStrokeColor(colors.HexColor('#cccccc'))
        canvas.line(
            self.margin,
            self.margin - 5 * mm,
            self.page_size[0] - self.margin,
            self.margin - 5 * mm
        )

        canvas.restoreState()

    def _create_sunplus_table_style(self, has_total_row=False, num_rows=0):
        """Create standard Sunplus table style"""
        style = TableStyle([
            # Header styling
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e8e8e8')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#1a1a1a')),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 9),
            ('ALIGN', (0, 0), (-1, 0), 'LEFT'),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
            ('TOPPADDING', (0, 0), (-1, 0), 8),

            # Data rows styling
            ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 1), (-1, -1), 8),
            ('ALIGN', (0, 1), (-1, -1), 'LEFT'),
            ('TOPPADDING', (0, 1), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 5),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),

            # Grid
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cccccc')),
            ('LINEBELOW', (0, 0), (-1, 0), 1.5, colors.HexColor('#666666')),

            # Alternating row colors
            ('ROWBACKGROUNDS', (0, 1), (-1, -1),
             [colors.white, colors.HexColor('#f9f9f9')]),
        ])

        # Total row styling
        if has_total_row and num_rows > 1:
            last_row = num_rows - 1
            style.add('BACKGROUND', (0, last_row),
                      (-1, last_row), colors.HexColor('#e0e0e0'))
            style.add('FONTNAME', (0, last_row),
                      (-1, last_row), 'Helvetica-Bold')
            style.add('LINEABOVE', (0, last_row), (-1, last_row),
                      1.5, colors.HexColor('#666666'))

        return style

    def generate_stock_card_pdf(self, filename, data):
        """
        Generate Stock Card Report in SUNPLUS format with FIFO tracking.
        """
        doc = SimpleDocTemplate(
            filename,
            pagesize=self.page_size,
            rightMargin=self.margin,
            leftMargin=self.margin,
            topMargin=50 * mm,
            bottomMargin=25 * mm
        )

        story = []

        # Report Info
        info_data = [
            ['Period:',
                f"{data.get('date_from', '')} to {data.get('date_to', '')}"],
            ['Item Filter:', data.get('item_filter', 'All Items')],
            ['Category Filter:', data.get(
                'category_filter', 'All Categories')],
            ['Generated:', datetime.now().strftime('%d/%m/%Y %H:%M')],
        ]

        info_table = Table(info_data, colWidths=[35*mm, 90*mm])
        info_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('FONTNAME', (1, 0), (1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
        ]))

        story.append(info_table)
        story.append(Spacer(1, 15))

        # Transaction Details Table (SUNPLUS Format)
        table_data = [['Date', 'Reference', 'Description', 'Qty IN', 'Qty OUT', 'UOM',
                       'Debit (IDR)', 'Kredit (IDR)', 'Balance (IDR)']]

        for trans in data.get('transactions', []):
            table_data.append([
                str(trans.get('date', '')),
                str(trans.get('reference', ''))[:20],
                str(trans.get('description', ''))[:35],
                f"{trans.get('qty_in', 0):,.2f}" if trans.get(
                    'qty_in', 0) > 0 else '-',
                f"{trans.get('qty_out', 0):,.2f}" if trans.get(
                    'qty_out', 0) > 0 else '-',
                str(trans.get('uom', '')),
                f"{trans.get('debit', 0):,.0f}" if trans.get(
                    'debit', 0) > 0 else '-',
                f"{trans.get('kredit', 0):,.0f}" if trans.get(
                    'kredit', 0) > 0 else '-',
                f"{trans.get('running_balance', 0):,.0f}",
            ])

        # Total row
        table_data.append([
            '',
            '',
            'TOTAL:',
            '',
            '',
            '',
            f"Rp {data.get('total_debit', 0):,.0f}",
            f"Rp {data.get('total_kredit', 0):,.0f}",
            f"Rp {data.get('final_balance', 0):,.0f}",
        ])

        # Column widths optimized for Stock Card
        col_widths = [18*mm, 25*mm, 45*mm, 17 *
                      mm, 17*mm, 12*mm, 22*mm, 22*mm, 25*mm]

        detail_table = Table(table_data, colWidths=col_widths, repeatRows=1)
        detail_table.setStyle(self._create_sunplus_table_style(
            has_total_row=True,
            num_rows=len(table_data)
        ))

        # Align numeric columns to right
        for i in range(1, len(table_data)):
            detail_table.setStyle(TableStyle([
                ('ALIGN', (3, i), (8, i), 'RIGHT'),
            ]))

        story.append(detail_table)

        # Signature Section
        story.append(Spacer(1, 25))

        sig_data = [
            ['Prepared By:', '', 'Reviewed By:', '', 'Approved By:'],
            ['', '', '', '', ''],
            ['', '', '', '', ''],
            ['_______________', '', '_______________', '', '_______________'],
            ['Warehouse Staff', '', 'Warehouse Manager', '', 'Finance Manager'],
            ['Date: _________', '', 'Date: _________', '', 'Date: _________'],
        ]

        sig_table = Table(sig_data, colWidths=[
                          35*mm, 5*mm, 35*mm, 5*mm, 35*mm])
        sig_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]))

        story.append(sig_table)

        doc.build(story, onFirstPage=self._create_header_footer,
                  onLaterPages=self._create_header_footer)

    def generate_low_stock_alert_pdf(self, filename, data):
        """
        Generate Low Stock Alert Report in SUNPLUS format.
        """
        doc = SimpleDocTemplate(
            filename,
            pagesize=self.page_size,
            rightMargin=self.margin,
            leftMargin=self.margin,
            topMargin=50 * mm,
            bottomMargin=25 * mm
        )

        story = []

        # Report Info
        info_data = [
            ['Report Date:', datetime.now().strftime('%d/%m/%Y')],
            ['Category Filter:', data.get(
                'category_filter', 'All Categories')],
            ['Total Low Stock Items:', str(data.get('total_items', 0))],
        ]

        info_table = Table(info_data, colWidths=[40*mm, 80*mm])
        info_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
        ]))

        story.append(info_table)
        story.append(Spacer(1, 15))

        # Items Table
        table_data = [['No', 'SKU', 'Item Name', 'Category', 'Current', 'Min Stock',
                       'Reorder Point', 'Shortage', 'UOM', 'Status']]

        for idx, item in enumerate(data.get('items', []), 1):
            table_data.append([
                str(idx),
                str(item.get('sku', ''))[:15],
                str(item.get('name', ''))[:30],
                str(item.get('category', ''))[:15],
                f"{item.get('current_stock', 0):,.2f}",
                f"{item.get('minimum_stock', 0):,.2f}",
                f"{item.get('reorder_point', 0):,.2f}",
                f"{item.get('shortage', 0):,.2f}",
                str(item.get('uom', '')),
                str(item.get('status', '')),
            ])

        col_widths = [10*mm, 22*mm, 45*mm, 25*mm,
                      17*mm, 17*mm, 20*mm, 17*mm, 12*mm, 20*mm]

        detail_table = Table(table_data, colWidths=col_widths, repeatRows=1)
        detail_table.setStyle(self._create_sunplus_table_style(
            has_total_row=False,
            num_rows=len(table_data)
        ))

        # Align numeric columns
        for i in range(1, len(table_data)):
            detail_table.setStyle(TableStyle([
                ('ALIGN', (4, i), (7, i), 'RIGHT'),
            ]))

        story.append(detail_table)

        # Notes
        story.append(Spacer(1, 20))
        notes_para = Paragraph(
            "<b>Notes:</b><br/>"
            "• OUT OF STOCK: Items with zero stock<br/>"
            "• CRITICAL: Stock below minimum level<br/>"
            "• LOW STOCK: Stock below reorder point<br/>"
            "Action required: Generate purchase requisition for items with shortage.",
            self.styles['ReportInfo']
        )
        story.append(notes_para)

        doc.build(story, onFirstPage=self._create_header_footer,
                  onLaterPages=self._create_header_footer)
