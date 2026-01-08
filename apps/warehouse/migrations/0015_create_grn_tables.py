from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        # ← SESUAIKAN dengan migration terakhir yang stable
        ('warehouse', '0014_alter_itemcategory_category_type'),
    ]

    operations = [
        # Create GoodsReceiptNote table
        migrations.CreateModel(
            name='GoodsReceiptNote',
            fields=[
                ('grn_number', models.CharField(max_length=50,
                 primary_key=True, serialize=False, verbose_name='GRN Number')),
                ('receipt_date', models.DateField(verbose_name='Receipt Date')),
                ('supplier_invoice_number', models.CharField(blank=True,
                 max_length=100, verbose_name='Supplier Invoice Number')),
                ('supplier_delivery_note', models.CharField(blank=True,
                 max_length=100, verbose_name='Supplier Delivery Note')),
                ('notes', models.TextField(blank=True, verbose_name='Notes')),
                ('status', models.CharField(choices=[('draft', 'Draft'), ('completed', 'Completed'), (
                    'cancelled', 'Cancelled')], default='draft', max_length=20)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('completed_at', models.DateTimeField(blank=True, null=True)),
                ('purchase_order', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                 related_name='grns', to='warehouse.purchaseorder', verbose_name='Purchase Order')),
                ('received_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                 related_name='received_grns', to=settings.AUTH_USER_MODEL, verbose_name='Received By')),
                ('supplier', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                 related_name='grns', to='warehouse.supplier')),
            ],
            options={
                'verbose_name': 'Goods Receipt Note',
                'verbose_name_plural': 'Goods Receipt Notes',
                'db_table': 'warehouse_goodsreceiptnote',
                'ordering': ['-created_at'],
            },
        ),

        # Create GRNItem table
        migrations.CreateModel(
            name='GRNItem',
            fields=[
                ('id', models.BigAutoField(auto_created=True,
                 primary_key=True, serialize=False, verbose_name='ID')),
                ('quantity_received', models.DecimalField(decimal_places=2,
                 max_digits=15, verbose_name='Quantity Received')),
                ('unit_cost', models.DecimalField(decimal_places=2,
                 max_digits=15, verbose_name='Unit Cost')),
                ('quality_status', models.CharField(choices=[('accepted', 'Accepted'), ('rejected', 'Rejected'), (
                    'on_hold', 'On Hold')], default='accepted', max_length=20, verbose_name='Quality Status')),
                ('notes', models.TextField(blank=True, verbose_name='Notes')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('batch', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                 related_name='grn_items', to='warehouse.stockbatch')),
                ('grn', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                 related_name='items', to='warehouse.goodsreceiptnote')),
                ('item', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                 related_name='grn_items', to='warehouse.item')),
                ('location', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                 related_name='grn_items', to='warehouse.warehouselocation', verbose_name='Storage Location')),
            ],
            options={
                'verbose_name': 'GRN Item',
                'verbose_name_plural': 'GRN Items',
                'db_table': 'warehouse_grnitem',
                'ordering': ['item__name'],
            },
        ),
    ]
