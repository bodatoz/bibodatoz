"""
Calculator Helper Functions for Multi-Product Calculations
Handles material quantity calculations for Books, Brochures, Banners, etc.
"""
from decimal import Decimal


class MaterialCalculator:
    """Base calculator for all product types"""

    @staticmethod
    def calculate_book_materials(material_type, oplagh, total_pages, signature_count, color_option, book_type_code, quantities):
        """
        Calculate material quantity for BOOKS

        Args:
            material_type: Material category code
            oplagh: Production quantity
            total_pages: Total pages
            signature_count: Calculated signature
            color_option: Boolean for color printing
            book_type_code: Book type code
            quantities: Dict from book size model (content_paper, cover, end_sheet)

        Returns:
            Decimal: Quantity needed
        """
        quantity = Decimal('0.00')

        # Paper quantities (from book size model)
        if material_type == 'content_paper':
            return quantities.get('content_paper', Decimal('0.00'))
        elif material_type == 'cover':
            return quantities.get('cover', Decimal('0.00'))
        elif material_type == 'end_sheet':
            return quantities.get('end_sheet', Decimal('0.00'))

        # Tinta calculations
        elif material_type.startswith('tinta_'):
            qty_base = (Decimal(str(oplagh)) *
                        Decimal(str(signature_count))) / Decimal('10000.0')
            color = material_type.replace('tinta_', '')

            if color_option or color == 'black':
                quantity = qty_base
            else:
                quantity = Decimal('1.0')

        # Plat
        elif material_type == 'plat':
            if color_option:
                quantity = Decimal(str(signature_count)) * \
                    Decimal('8.0') + Decimal('4.0')
            else:
                quantity = Decimal(str(signature_count)) * \
                    Decimal('2.0') + Decimal('4.0')

        # Lem Panas
        elif material_type == 'lem_panas':
            quantity = Decimal('0.005') * \
                (Decimal(str(oplagh)) / Decimal('25.0'))

        # Lem Dingin
        elif material_type == 'lem_dingin':
            quantity = (Decimal(str(oplagh)) *
                        Decimal('0.29')) / Decimal('1000.0')

        # Laminating
        elif material_type == 'laminating':
            quantity = (Decimal(str(oplagh)) *
                        Decimal('0.44')) / Decimal('9091.0')

        # Benang
        elif material_type == 'benang':
            if total_pages >= 300:
                qty_raw = (Decimal(str(oplagh)) * Decimal('3.5')
                           ) / Decimal('2742.0')
            else:
                qty_raw = (Decimal(str(oplagh)) * Decimal('1.5')
                           ) / Decimal('2742.0')
            quantity = qty_raw

        # Pita
        elif material_type == 'pita':
            if total_pages >= 300:
                qty_raw = (Decimal(str(oplagh)) * Decimal('5.0')
                           ) / Decimal('12500.0')
            else:
                qty_raw = (Decimal(str(oplagh)) * Decimal('2.0')
                           ) / Decimal('12500.0')
            quantity = qty_raw

        # Karton
        elif material_type == 'karton':
            quantity = ((Decimal(str(oplagh)) * Decimal('2.0')) /
                        Decimal('12.0')) / Decimal('30.0')

        # Kelambu
        elif material_type == 'kelambu':
            quantity = (Decimal(str(oplagh)) *
                        Decimal('2.1')) / Decimal('1741.0')

        # Kawat
        elif material_type == 'kawat':
            quantity = (Decimal(str(oplagh)) *
                        Decimal('2.0')) / Decimal('32500.0')

        else:
            quantity = Decimal('1.0')

        return quantity

    @staticmethod
    def calculate_brochure_materials(material_type, quantity, color_option, brochure_type_code, paper_data):
        """
        Calculate material quantity for BROCHURES/FLYERS

        Args:
            material_type: Material category code
            quantity: Total quantity needed
            color_option: Boolean for color printing
            brochure_type_code: 'simplex' or 'duplex'
            paper_data: Dict from calculation model (paper_reams, plano_capacity)

        Returns:
            Decimal: Quantity needed
        """
        qty = Decimal('0.00')
        qty_decimal = Decimal(str(quantity))

        # Paper
        if material_type == 'brochure_paper':
            # From calculation model
            return paper_data.get('paper_reams', Decimal('0.00'))

        # Plat (Printing Plates)
        elif material_type == 'plat':
            """
            Plat calculation for brochures:
            - Simplex (1 side): 1 plat (BW) or 4 plat (Color CMYK)
            - Duplex (2 sides): 2 plat (BW) or 8 plat (Color CMYK both sides)
            """
            if brochure_type_code == 'simplex':
                qty = Decimal('4.0') if color_option else Decimal('1.0')
            else:  # duplex
                qty = Decimal('8.0') if color_option else Decimal('2.0')

        # Tinta (Ink)
        elif material_type.startswith('tinta_'):
            """
            Tinta calculation:
            - Base formula: (quantity × sides) / 10000
            - For BW: only black ink
            - For Color: all CMYK inks
            """
            color = material_type.replace('tinta_', '')
            sides = 2 if brochure_type_code == 'duplex' else 1

            # Calculate coverage area in square meters (rough estimate)
            qty_base = (qty_decimal * Decimal(str(sides))) / Decimal('10000.0')

            if color_option:
                # Color printing uses all CMYK
                qty = qty_base
            else:
                # BW only uses black
                if color == 'black':
                    qty = qty_base
                else:
                    qty = Decimal('0.0')  # No color ink for BW

        # Laminating
        elif material_type == 'laminating':
            """
            Laminating calculation:
            - Formula: (quantity × sides × coverage_factor) / roll_coverage
            - coverage_factor: berapa m² per brochure (estimated)
            - roll_coverage: berapa m² per roll (standard ~100m²)
            """
            sides = 2 if brochure_type_code == 'duplex' else 1

            # Rough estimate: assume average brochure = 0.06 m² (A4 size)
            coverage_per_brochure = Decimal('0.06')
            roll_coverage = Decimal('100.0')  # m² per roll

            qty = (qty_decimal * Decimal(str(sides)) *
                   coverage_per_brochure) / roll_coverage

        # Cutting/Trimming
        elif material_type == 'cutting':
            """
            Cutting cost: usually per item or per batch
            For simplicity: 1 unit = 1000 cuts
            """
            qty = qty_decimal / Decimal('1000.0')

        # Folding
        elif material_type == 'folding':
            """
            Folding cost: per item
            Only for duplex or multi-fold brochures
            """
            if brochure_type_code == 'duplex':
                qty = qty_decimal / Decimal('1000.0')  # per 1000 folds
            else:
                qty = Decimal('0.0')

        else:
            qty = Decimal('1.0')

        return qty

    @staticmethod
    def calculate_banner_materials(material_type, width, height, quantity, finishing_options):
        """
        Calculate material quantity for BANNERS (Future expansion)

        Args:
            material_type: Material category code
            width: Banner width in meters
            height: Banner height in meters
            quantity: Total quantity
            finishing_options: Dict with finishing preferences

        Returns:
            Decimal: Quantity needed
        """
        # TODO: Implement banner calculation
        # - Roll media calculation based on size
        # - Ink for large format printing
        # - Welding/finishing materials
        pass

    @staticmethod
    def get_calculator_for_product(product_category):
        """
        Get appropriate calculator method for product category

        Args:
            product_category: 'book', 'brochure', 'banner', etc.

        Returns:
            callable: Calculator method
        """
        calculators = {
            'book': MaterialCalculator.calculate_book_materials,
            'brochure': MaterialCalculator.calculate_brochure_materials,
            'banner': MaterialCalculator.calculate_banner_materials,
        }
        return calculators.get(product_category)


# ============================================
# QUICK ACCESS FUNCTIONS
# ============================================

def calculate_material_quantity(product_category, material_type, **kwargs):
    """
    Universal material calculator

    Usage:
        # For books:
        qty = calculate_material_quantity(
            'book', 
            'content_paper',
            oplagh=5000,
            total_pages=200,
            signature_count=12.5,
            color_option=True,
            book_type_code='softcover',
            quantities={'content_paper': 125.0}
        )

        # For brochures:
        qty = calculate_material_quantity(
            'brochure',
            'brochure_paper',
            quantity=10000,
            color_option=True,
            brochure_type_code='duplex',
            paper_data={'paper_reams': 20.5}
        )
    """
    calculator = MaterialCalculator.get_calculator_for_product(
        product_category)

    if calculator is None:
        return Decimal('0.00')

    if product_category == 'book':
        return calculator(
            material_type,
            kwargs.get('oplagh', 0),
            kwargs.get('total_pages', 0),
            kwargs.get('signature_count', 0),
            kwargs.get('color_option', False),
            kwargs.get('book_type_code', ''),
            kwargs.get('quantities', {})
        )
    elif product_category == 'brochure':
        return calculator(
            material_type,
            kwargs.get('quantity', 0),
            kwargs.get('color_option', False),
            kwargs.get('brochure_type_code', ''),
            kwargs.get('paper_data', {})
        )
    elif product_category == 'banner':
        return calculator(
            material_type,
            kwargs.get('width', 0),
            kwargs.get('height', 0),
            kwargs.get('quantity', 0),
            kwargs.get('finishing_options', {})
        )

    return Decimal('0.00')
