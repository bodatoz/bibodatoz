"""
Management command to populate master data for Multi-Product Calculator
Run: python manage.py setup_multiproduct_calculator
"""
from django.core.management.base import BaseCommand
from django.db import transaction
from apps.supervisor.models import (
    BookSizeCalculationModel, MaterialCategory, BookType, BookTypeRequiredMaterial
)
from decimal import Decimal


class Command(BaseCommand):
    help = 'Setup master data for Book & Brochure Calculator'

    def handle(self, *args, **options):
        self.stdout.write(self.style.WARNING(
            '\n🚀 Starting Multi-Product Calculator Setup...\n'))

        try:
            with transaction.atomic():
                # 1. Update existing book models
                self.stdout.write('📚 Updating existing book models...')
                self.update_existing_book_models()

                # 2. Create brochure calculation models
                self.stdout.write(
                    '\n📄 Creating brochure calculation models...')
                self.create_brochure_models()

                # 3. Update material categories
                self.stdout.write('\n📦 Updating material categories...')
                self.update_material_categories()

                # 4. Create brochure types
                self.stdout.write('\n📋 Creating brochure types...')
                self.create_brochure_types()

                # 5. Link brochure material requirements
                self.stdout.write(
                    '\n🔗 Linking brochure material requirements...')
                self.link_brochure_requirements()

            self.stdout.write(self.style.SUCCESS(
                '\n✅ Multi-Product Calculator Setup Completed!\n'))
            self.stdout.write(self.style.SUCCESS('Next steps:'))
            self.stdout.write('1. ✓ Book calculator - Ready to use!')
            self.stdout.write(
                '2. ✓ Brochure models - Created (Simplex, Duplex)')
            self.stdout.write(
                '3. → Go to "Material Links" to link brochure papers')
            self.stdout.write('4. → Add brochure sizes (A4, A5, custom)')
            self.stdout.write('5. → Start using Brochure Calculator!\n')

        except Exception as e:
            self.stdout.write(self.style.ERROR(f'\n❌ Error: {str(e)}\n'))
            import traceback
            traceback.print_exc()

    def update_existing_book_models(self):
        """Update existing book calculation models with new fields"""
        updated = BookSizeCalculationModel.objects.filter(
            product_category='book'
        ).update(
            formula_type='signature'
        )
        self.stdout.write(f'  ✓ Updated {updated} existing book models')

        # Verify book types have product_category
        book_types_updated = BookType.objects.filter(
            type_code__in=['stitching', 'softcover', 'hardcover', 'imitasi']
        ).update(
            product_category='book'
        )
        self.stdout.write(f'  ✓ Updated {book_types_updated} book types')

        # Update material categories for books
        MaterialCategory.objects.filter(
            category_code__in=[
                'content_paper', 'cover', 'plat', 'tinta_black',
                'tinta_yellow', 'tinta_magenta', 'tinta_cyan',
                'kawat', 'lem_panas', 'lem_dingin', 'end_sheet',
                'karton', 'laminating', 'kelambu', 'pita', 'benang'
            ]
        ).update(applicable_to='book,all')
        self.stdout.write('  ✓ Updated material categories applicability')

    def create_brochure_models(self):
        """Create brochure calculation models (Plano-based)"""
        brochure_models_data = [
            {
                'product_category': 'brochure',
                'name': 'Standard Plano 65x100',
                'model_type': 'model_1',  # Reuse for compatibility
                'formula_type': 'sheet',
                'signature_divisor': Decimal('1.0'),  # Not used for brochures
                'cover_divisor': Decimal('1.0'),
                'endsheet_divisor': Decimal('1.0'),
                'plano_width': Decimal('65.0'),
                'plano_height': Decimal('100.0'),
                'description': 'Standard plano 65×100 cm untuk brochure/flyer'
            },
            {
                'product_category': 'brochure',
                'name': 'Large Plano 79x109',
                'model_type': 'model_2',
                'formula_type': 'sheet',
                'signature_divisor': Decimal('1.0'),
                'cover_divisor': Decimal('1.0'),
                'endsheet_divisor': Decimal('1.0'),
                'plano_width': Decimal('79.0'),
                'plano_height': Decimal('109.0'),
                'description': 'Large plano 79×109 cm untuk brochure besar'
            },
        ]

        for model_data in brochure_models_data:
            model, created = BookSizeCalculationModel.objects.get_or_create(
                product_category='brochure',
                name=model_data['name'],
                defaults=model_data
            )
            if created:
                self.stdout.write(
                    f'  ✓ Created: {model.name} ({model.plano_width}×{model.plano_height}cm)')
            else:
                self.stdout.write(f'  - Already exists: {model.name}')

    def update_material_categories(self):
        """Add brochure-specific material categories"""
        new_categories = [
            {
                'category_code': 'brochure_paper',
                'display_name': 'Brochure Paper',
                'sort_order': 20,
                'applicable_to': 'brochure',
                'description': 'Paper untuk brochure/flyer'
            },
            {
                'category_code': 'cutting',
                'display_name': 'Cutting/Trimming',
                'sort_order': 21,
                'applicable_to': 'brochure',
                'description': 'Biaya cutting/trimming'
            },
            {
                'category_code': 'folding',
                'display_name': 'Folding',
                'sort_order': 22,
                'applicable_to': 'brochure',
                'description': 'Biaya folding/lipat'
            },
        ]

        for cat_data in new_categories:
            category, created = MaterialCategory.objects.get_or_create(
                category_code=cat_data['category_code'],
                defaults=cat_data
            )
            if created:
                self.stdout.write(f'  ✓ Created: {category.display_name}')
            else:
                self.stdout.write(
                    f'  - Already exists: {category.display_name}')

        # Update shared materials to 'all'
        MaterialCategory.objects.filter(
            category_code__in=['plat', 'tinta_black', 'tinta_yellow',
                               'tinta_magenta', 'tinta_cyan', 'laminating']
        ).update(applicable_to='all')
        self.stdout.write(
            '  ✓ Updated shared materials (plat, tinta, laminating) to "all"')

    def create_brochure_types(self):
        """Create brochure types (Simplex, Duplex)"""
        brochure_types_data = [
            {
                'product_category': 'brochure',
                'type_code': 'simplex',
                'display_name': 'Simplex (1 Side)',
                'default_labor_percent': Decimal('30.00'),
                'default_aplaid_percent': Decimal('40.00'),
                'description': 'Brochure cetak 1 sisi'
            },
            {
                'product_category': 'brochure',
                'type_code': 'duplex',
                'display_name': 'Duplex (2 Sides)',
                'default_labor_percent': Decimal('35.00'),
                'default_aplaid_percent': Decimal('45.00'),
                'description': 'Brochure cetak 2 sisi (bolak-balik)'
            },
        ]

        for type_data in brochure_types_data:
            btype, created = BookType.objects.get_or_create(
                product_category='brochure',
                type_code=type_data['type_code'],
                defaults=type_data
            )
            if created:
                self.stdout.write(
                    f'  ✓ Created: {btype.display_name} (Labor: {btype.default_labor_percent}%)')
            else:
                self.stdout.write(f'  - Already exists: {btype.display_name}')

    def link_brochure_requirements(self):
        """Link material requirements to brochure types"""
        requirements = {
            'simplex': [
                ('brochure_paper', True, 1),
                ('plat', True, 2),
                ('tinta_black', True, 3),
                ('tinta_yellow', False, 4),
                ('tinta_magenta', False, 5),
                ('tinta_cyan', False, 6),
                ('laminating', False, 7),
                ('cutting', False, 8),
            ],
            'duplex': [
                ('brochure_paper', True, 1),
                ('plat', True, 2),
                ('tinta_black', True, 3),
                ('tinta_yellow', False, 4),
                ('tinta_magenta', False, 5),
                ('tinta_cyan', False, 6),
                ('laminating', False, 7),
                ('cutting', False, 8),
                ('folding', False, 9),
            ],
        }

        for type_code, materials in requirements.items():
            try:
                brochure_type = BookType.objects.get(
                    product_category='brochure',
                    type_code=type_code
                )

                for material_code, is_mandatory, sort_order in materials:
                    try:
                        material_category = MaterialCategory.objects.get(
                            category_code=material_code
                        )

                        req, created = BookTypeRequiredMaterial.objects.get_or_create(
                            book_type=brochure_type,
                            material_category=material_category,
                            defaults={
                                'is_mandatory': is_mandatory,
                                'sort_order': sort_order
                            }
                        )
                        if created:
                            mandatory_str = '(mandatory)' if is_mandatory else '(optional)'
                            self.stdout.write(
                                f'  ✓ {brochure_type.display_name} → {material_category.display_name} {mandatory_str}')

                    except MaterialCategory.DoesNotExist:
                        self.stdout.write(self.style.WARNING(
                            f'  ⚠ Material not found: {material_code}'))

            except BookType.DoesNotExist:
                self.stdout.write(self.style.ERROR(
                    f'  ✗ Brochure type not found: {type_code}'))
