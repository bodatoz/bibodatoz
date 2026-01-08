from decimal import Decimal
from datetime import datetime
from openpyxl.utils import get_column_letter


class WIPExcelExporter:
    """Excel exporter for WIP Reports"""

    def __init__(self, organization_name="ManuTrack"):
        self.organization_name = organization_name

    def generate_dashboard_excel(self, filepath, job_costs, summary, filters):
        """Generate WIP Dashboard Excel Report with Dynamic Columns"""
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
        except ImportError:
            raise ImportError("openpyxl is required for Excel export")

        wb = Workbook()
        ws = wb.active
        ws.title = "WIP Report"

        # Configuration based on filter
        cost_type = filters.get('cost_type', 'all')
        show_labor = cost_type in ['all', 'labor']
        show_machine = cost_type in ['all', 'machine']
        show_material = cost_type in ['all', 'material']

        # Styles
        header_fill = PatternFill(
            start_color="10B981", end_color="10B981", fill_type="solid")
        header_font = Font(bold=True, color="FFFFFF", size=11)
        title_font = Font(bold=True, size=14)
        border = Border(left=Side(style='thin'), right=Side(style='thin'),
                        top=Side(style='thin'), bottom=Side(style='thin'))

        # Title
        ws.merge_cells('A1:H1')
        ws['A1'] = f"{self.organization_name} - WORK IN PROCESS REPORT"
        ws['A1'].font = title_font
        ws['A1'].alignment = Alignment(horizontal='center')

        # Period & Filter Info
        ws.merge_cells('A2:H2')
        filter_info = f"Type: {cost_type.upper()}"
        period_text = f"Period: {filters.get('start_date', 'All')} to {filters.get('end_date', 'All')} | {filter_info}"
        ws['A2'] = period_text
        ws['A2'].alignment = Alignment(horizontal='center')

        # === SUMMARY SECTION ===
        row = 4
        ws[f'A{row}'] = "COST SUMMARY"
        ws[f'A{row}'].font = Font(bold=True, size=12)

        if show_labor:
            row += 1
            ws[f'A{row}'] = "Total Labor Cost"
            ws[f'B{row}'] = float(summary['total_labor'])
            ws[f'B{row}'].number_format = '#,##0.00'

        if show_machine:
            row += 1
            ws[f'A{row}'] = "Total Machine Cost"
            ws[f'B{row}'] = float(summary['total_machine'])
            ws[f'B{row}'].number_format = '#,##0.00'

        if show_material:
            row += 1
            ws[f'A{row}'] = "Total Material Cost"
            ws[f'B{row}'] = float(summary['total_material'])
            ws[f'B{row}'].number_format = '#,##0.00'

        row += 1
        ws[f'A{row}'] = "GRAND TOTAL"
        ws[f'A{row}'].font = Font(bold=True)
        ws[f'B{row}'] = float(summary['grand_total'])
        ws[f'B{row}'].number_format = '#,##0.00'
        ws[f'B{row}'].font = Font(bold=True)

        # === JOB DETAILS TABLE ===
        row += 3
        ws[f'A{row}'] = "JOB COST DETAILS"
        ws[f'A{row}'].font = Font(bold=True, size=12)

        # Dynamic Headers
        row += 1
        headers = ['Job Number', 'Item Name', 'Status', 'Hours']

        # Map headers to keys for easier data loop
        col_map = [
            ('job_number', 'Job Number'),
            ('item_name', 'Item Name'),
            ('status', 'Status'),
            ('hours', 'Hours')
        ]

        if show_labor:
            col_map.append(('labor', 'Labor Cost'))
        if show_machine:
            col_map.append(('machine', 'Machine Cost'))
        if show_material:
            col_map.append(('material', 'Material Cost'))

        col_map.append(('total', 'Total Cost'))

        # Write Headers
        for col_idx, (key, title) in enumerate(col_map, start=1):
            cell = ws.cell(row=row, column=col_idx)
            cell.value = title
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal='center')
            cell.border = border

        # Write Data
        for job_data in job_costs:
            row += 1
            current_col = 1

            # Static columns
            ws.cell(row=row, column=current_col,
                    value=job_data['job'].job_number).border = border
            current_col += 1
            ws.cell(row=row, column=current_col,
                    value=job_data['job'].item_name).border = border
            current_col += 1
            ws.cell(row=row, column=current_col,
                    value=job_data['job'].get_status_display()).border = border
            current_col += 1

            # Hours
            cell = ws.cell(row=row, column=current_col,
                           value=float(job_data['total_hours']))
            cell.number_format = '0.00'
            cell.border = border
            current_col += 1

            # Dynamic Cost columns
            if show_labor:
                cell = ws.cell(row=row, column=current_col,
                               value=float(job_data['labor_cost']))
                cell.number_format = '#,##0.00'
                cell.border = border
                current_col += 1

            if show_machine:
                cell = ws.cell(row=row, column=current_col,
                               value=float(job_data['machine_cost']))
                cell.number_format = '#,##0.00'
                cell.border = border
                current_col += 1

            if show_material:
                cell = ws.cell(row=row, column=current_col,
                               value=float(job_data['material_cost']))
                cell.number_format = '#,##0.00'
                cell.border = border
                current_col += 1

            # Total
            cell = ws.cell(row=row, column=current_col,
                           value=float(job_data['total_cost']))
            cell.number_format = '#,##0.00'
            cell.font = Font(bold=True)
            cell.border = border

        # Auto-size columns
        for col in range(1, len(col_map) + 1):
            ws.column_dimensions[get_column_letter(col)].width = 18

        wb.save(filepath)

    def generate_detail_excel(self, filepath, job, report_costs, material_details, totals):
        # (Kode ini tetap sama seperti yang Anda kirim sebelumnya,
        #  karena detail job biasanya selalu menampilkan semua komponen)
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
            from openpyxl.utils import get_column_letter
        except ImportError:
            raise ImportError("openpyxl is required")

        wb = Workbook()

        # Sheet 1: Labor Costs
        ws1 = wb.active
        ws1.title = "Labor Costs"

        header_fill = PatternFill(
            start_color="10B981", end_color="10B981", fill_type="solid")
        header_font = Font(bold=True, color="FFFFFF", size=11)
        title_font = Font(bold=True, size=14)
        border = Border(left=Side(style='thin'), right=Side(
            style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))

        ws1.merge_cells('A1:H1')
        ws1['A1'] = f"WIP DETAIL - {job.job_number}"
        ws1['A1'].font = title_font
        ws1['A1'].alignment = Alignment(horizontal='center')

        ws1.merge_cells('A2:H2')
        ws1['A2'] = job.item_name
        ws1['A2'].alignment = Alignment(horizontal='center')

        row = 4
        headers = ['Date', 'Operator', 'Machine',
                   'Duration (h)', 'Operator Cost', 'Assistant Cost', 'Machine Cost', 'Total']
        for col, header in enumerate(headers, start=1):
            cell = ws1.cell(row=row, column=col)
            cell.value = header
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal='center')
            cell.border = border

        for item in report_costs:
            row += 1
            ws1[f'A{row}'] = item['report'].end_time.strftime('%Y-%m-%d')
            ws1[f'B{row}'] = item['report'].operator_name
            ws1[f'C{row}'] = item['report'].machine_name if item['report'].machine else 'Non-Operator'
            ws1[f'D{row}'] = float(item['hours'])
            ws1[f'D{row}'].number_format = '0.00'
            ws1[f'E{row}'] = float(item['labor_calc']['operator_cost'])
            ws1[f'E{row}'].number_format = '#,##0.00'
            ws1[f'F{row}'] = float(item['labor_calc']['assistants_cost'])
            ws1[f'F{row}'].number_format = '#,##0.00'
            ws1[f'G{row}'] = float(item['machine_cost'])
            ws1[f'G{row}'].number_format = '#,##0.00'
            ws1[f'H{row}'] = float(item['total_cost'])
            ws1[f'H{row}'].number_format = '#,##0.00'
            for col in range(1, 9):
                ws1.cell(row=row, column=col).border = border

        # Sheet 2: Material Costs
        ws2 = wb.create_sheet("Material Costs")
        ws2.merge_cells('A1:D1')
        ws2['A1'] = "MATERIAL OUTGOING"
        ws2['A1'].font = title_font
        row = 2
        headers = ['SKU', 'Item Name', 'Quantity', 'Cost']
        for col, header in enumerate(headers, start=1):
            cell = ws2.cell(row=row, column=col)
            cell.value = header
            cell.font = header_font
            cell.fill = header_fill
            cell.border = border

        for sku, data in material_details['outgoing_by_item'].items():
            row += 1
            ws2[f'A{row}'] = sku
            ws2[f'B{row}'] = data['item'].name
            ws2[f'C{row}'] = float(data['quantity'])
            ws2[f'C{row}'].number_format = '0.00'
            ws2[f'D{row}'] = float(data['cost'])
            ws2[f'D{row}'].number_format = '#,##0.00'
            for col in range(1, 5):
                ws2.cell(row=row, column=col).border = border

        row += 3
        ws2.merge_cells(f'A{row}:D{row}')
        ws2[f'A{row}'] = "MATERIAL RETURNS"
        ws2[f'A{row}'].font = title_font
        row += 1
        for col, header in enumerate(headers, start=1):
            cell = ws2.cell(row=row, column=col)
            cell.value = header
            cell.font = header_font
            cell.fill = header_fill
            cell.border = border

        for sku, data in material_details['return_by_item'].items():
            row += 1
            ws2[f'A{row}'] = sku
            ws2[f'B{row}'] = data['item'].name
            ws2[f'C{row}'] = float(data['quantity'])
            ws2[f'C{row}'].number_format = '0.00'
            ws2[f'D{row}'] = float(data['cost'])
            ws2[f'D{row}'].number_format = '#,##0.00'
            for col in range(1, 5):
                ws2.cell(row=row, column=col).border = border

        for ws in [ws1, ws2]:
            for col in range(1, 10):
                ws.column_dimensions[get_column_letter(col)].width = 18

        wb.save(filepath)


class WIPPDFExporter:
    """PDF exporter for WIP Reports"""

    def __init__(self, organization_name="ManuTrack"):
        self.organization_name = organization_name

    def generate_dashboard_pdf(self, filepath, job_costs, summary, filters):
        """Generate WIP Dashboard PDF Report with Dynamic Columns"""
        try:
            from reportlab.lib.pagesizes import A4, landscape
            from reportlab.lib import colors
            from reportlab.lib.units import cm
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.lib.enums import TA_CENTER
        except ImportError:
            raise ImportError("reportlab is required for PDF export")

        doc = SimpleDocTemplate(filepath, pagesize=landscape(A4))
        elements = []
        styles = getSampleStyleSheet()

        # Configuration
        cost_type = filters.get('cost_type', 'all')
        show_labor = cost_type in ['all', 'labor']
        show_machine = cost_type in ['all', 'machine']
        show_material = cost_type in ['all', 'material']

        # Title
        title_style = ParagraphStyle('CustomTitle', parent=styles['Heading1'], fontSize=16,
                                     textColor=colors.HexColor('#10B981'), spaceAfter=30, alignment=TA_CENTER)
        elements.append(
            Paragraph(f"{self.organization_name}<br/>WORK IN PROCESS REPORT", title_style))

        # Filter Info
        period_text = f"Period: {filters.get('start_date', 'All')} to {filters.get('end_date', 'All')} (Filter: {cost_type.upper()})"
        elements.append(Paragraph(period_text, styles['Normal']))
        elements.append(Spacer(1, 0.5*cm))

        # Summary Table
        summary_data = [['Cost Category', 'Amount (Rp)']]
        if show_labor:
            summary_data.append(
                ['Labor Cost', f"{summary['total_labor']:,.2f}"])
        if show_machine:
            summary_data.append(
                ['Machine Cost', f"{summary['total_machine']:,.2f}"])
        if show_material:
            summary_data.append(
                ['Material Cost', f"{summary['total_material']:,.2f}"])
        summary_data.append(['GRAND TOTAL', f"{summary['grand_total']:,.2f}"])

        summary_table = Table(summary_data, colWidths=[8*cm, 8*cm])
        summary_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#10B981')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 12),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#FEF3C7')),
            ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
            ('GRID', (0, 0), (-1, -1), 1, colors.black)
        ]))
        elements.append(summary_table)
        elements.append(Spacer(1, 1*cm))

        # Job Details Table Construction
        headers = ['Job Number', 'Item', 'Status', 'Hours']
        col_widths = [3*cm, 5*cm, 2.5*cm, 2*cm]

        if show_labor:
            headers.append('Labor')
            col_widths.append(3*cm)
        if show_machine:
            headers.append('Machine')
            col_widths.append(3*cm)
        if show_material:
            headers.append('Material')
            col_widths.append(3*cm)

        headers.append('Total')
        col_widths.append(3*cm)

        job_data = [headers]

        for item in job_costs:
            row = [
                item['job'].job_number,
                item['job'].item_name[:20],
                item['job'].get_status_display(),
                f"{item['total_hours']:.2f}"
            ]
            if show_labor:
                row.append(f"{item['labor_cost']:,.0f}")
            if show_machine:
                row.append(f"{item['machine_cost']:,.0f}")
            if show_material:
                row.append(f"{item['material_cost']:,.0f}")
            row.append(f"{item['total_cost']:,.0f}")

            job_data.append(row)

        job_table = Table(job_data, colWidths=col_widths)
        job_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#10B981')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey)
        ]))

        elements.append(job_table)
        doc.build(elements)

    def generate_detail_pdf(self, filepath, job, report_costs, material_details, totals):
        # (Kode ini tetap sama seperti sebelumnya)
        try:
            from reportlab.lib.pagesizes import A4, landscape
            from reportlab.lib import colors
            from reportlab.lib.units import cm
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.lib.enums import TA_CENTER
        except ImportError:
            raise ImportError("reportlab is required")

        doc = SimpleDocTemplate(filepath, pagesize=landscape(A4))
        elements = []
        styles = getSampleStyleSheet()

        title_style = ParagraphStyle('CustomTitle', parent=styles['Heading1'], fontSize=14,
                                     textColor=colors.HexColor('#10B981'), spaceAfter=20, alignment=TA_CENTER)
        elements.append(Paragraph(
            f"WIP DETAIL REPORT<br/>{job.job_number} - {job.item_name}", title_style))
        elements.append(Spacer(1, 0.5*cm))

        # Labor Costs
        elements.append(Paragraph("<b>LABOR COSTS</b>", styles['Heading2']))
        labor_data = [['Date', 'Operator', 'Machine', 'Hours',
                       'Op. Cost', 'Asst. Cost', 'Mach. Cost', 'Total']]
        for item in report_costs:
            labor_data.append([
                item['report'].end_time.strftime('%Y-%m-%d'),
                item['report'].operator_name[:15],
                (item['report'].machine_name[:12]
                 if item['report'].machine else 'N/A'),
                f"{item['hours']:.2f}",
                f"{item['labor_calc']['operator_cost']:,.0f}",
                f"{item['labor_calc']['assistants_cost']:,.0f}",
                f"{item['machine_cost']:,.0f}",
                f"{item['total_cost']:,.0f}",
            ])
        labor_table = Table(labor_data, colWidths=[
                            2.5*cm, 3*cm, 3*cm, 2*cm, 3*cm, 3*cm, 3*cm, 3*cm])
        labor_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#10B981')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey)
        ]))
        elements.append(labor_table)
        elements.append(Spacer(1, 1*cm))

        # Material Costs
        elements.append(Paragraph("<b>MATERIAL COSTS</b>", styles['Heading2']))
        elements.append(
            Paragraph("<i>Material Outgoing:</i>", styles['Normal']))
        mat_out_data = [['SKU', 'Item Name', 'Quantity', 'Cost']]
        for sku, data in material_details['outgoing_by_item'].items():
            mat_out_data.append(
                [sku, data['item'].name[:30], f"{data['quantity']:.2f}", f"{data['cost']:,.0f}"])
        mat_out_table = Table(mat_out_data, colWidths=[
                              4*cm, 10*cm, 3*cm, 4*cm])
        mat_out_table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#DC2626')), ('TEXTCOLOR', (0, 0),
                               (-1, 0), colors.whitesmoke), ('FONTSIZE', (0, 0), (-1, -1), 8), ('GRID', (0, 0), (-1, -1), 0.5, colors.grey)]))
        elements.append(mat_out_table)

        elements.append(Spacer(1, 0.5*cm))
        elements.append(
            Paragraph("<i>Material Returns:</i>", styles['Normal']))
        mat_ret_data = [['SKU', 'Item Name', 'Quantity', 'Cost']]
        for sku, data in material_details['return_by_item'].items():
            mat_ret_data.append(
                [sku, data['item'].name[:30], f"{data['quantity']:.2f}", f"{data['cost']:,.0f}"])
        mat_ret_table = Table(mat_ret_data, colWidths=[
                              4*cm, 10*cm, 3*cm, 4*cm])
        mat_ret_table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#16A34A')), ('TEXTCOLOR', (0, 0),
                               (-1, 0), colors.whitesmoke), ('FONTSIZE', (0, 0), (-1, -1), 8), ('GRID', (0, 0), (-1, -1), 0.5, colors.grey)]))
        elements.append(mat_ret_table)

        doc.build(elements)
