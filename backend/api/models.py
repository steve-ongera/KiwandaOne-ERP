"""
KiwandaOne ERP — models
Single `api` app. UUID primary keys, soft delete, KES / 16% VAT defaults.
"""
import uuid
from decimal import Decimal

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


# ─────────────────────────────────────────────────────────────
# Base
# ─────────────────────────────────────────────────────────────
class SoftDeleteManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(is_deleted=False)


class BaseModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = SoftDeleteManager()
    all_objects = models.Manager()

    class Meta:
        abstract = True
        ordering = ["-created_at"]

    def soft_delete(self):
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.save(update_fields=["is_deleted", "deleted_at", "updated_at"])


def money(**kw):
    return models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0.00"), **kw)


def qty(**kw):
    return models.DecimalField(max_digits=16, decimal_places=3, default=Decimal("0"), **kw)


VAT_DEFAULT = Decimal("16.00")


# ─────────────────────────────────────────────────────────────
# Organisation & users
# ─────────────────────────────────────────────────────────────
class Branch(BaseModel):
    class Type(models.TextChoices):
        HQ = "HQ", "Head Office"
        PLANT = "PLANT", "Manufacturing Plant"
        DEPOT = "DEPOT", "Distribution Depot"
        WAREHOUSE = "WAREHOUSE", "Warehouse"

    name = models.CharField(max_length=150)
    code = models.CharField(max_length=20, unique=True)
    branch_type = models.CharField(max_length=20, choices=Type.choices, default=Type.DEPOT)
    county = models.CharField(max_length=80, blank=True)
    town = models.CharField(max_length=80, blank=True)
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ["name"]
        verbose_name_plural = "branches"

    def __str__(self):
        return f"{self.code} — {self.name}"


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Administrator"
        GENERAL_MANAGER = "GENERAL_MANAGER", "General Manager"
        PRODUCTION_MANAGER = "PRODUCTION_MANAGER", "Production Manager"
        QUALITY_OFFICER = "QUALITY_OFFICER", "Quality Officer"
        WAREHOUSE_MANAGER = "WAREHOUSE_MANAGER", "Warehouse Manager"
        PROCUREMENT_OFFICER = "PROCUREMENT_OFFICER", "Procurement Officer"
        SALES_MANAGER = "SALES_MANAGER", "Sales Manager"
        SALES_REP = "SALES_REP", "Sales Representative"
        DISTRIBUTION_MANAGER = "DISTRIBUTION_MANAGER", "Distribution Manager"
        DRIVER = "DRIVER", "Driver"
        ACCOUNTANT = "ACCOUNTANT", "Accountant"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    role = models.CharField(max_length=30, choices=Role.choices, default=Role.SALES_REP)
    phone = models.CharField(max_length=20, blank=True)
    employee_no = models.CharField(max_length=30, blank=True)
    national_id = models.CharField(max_length=20, blank=True)
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="users")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["first_name", "last_name"]

    @property
    def is_admin(self):
        return self.role == self.Role.ADMIN or self.is_superuser

    @property
    def full_name(self):
        return self.get_full_name() or self.username

    def __str__(self):
        return f"{self.full_name} ({self.get_role_display()})"


class AuditLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_logs")
    action = models.CharField(max_length=30)  # CREATE / UPDATE / DELETE / APPROVE / POST ...
    model_name = models.CharField(max_length=80)
    object_id = models.CharField(max_length=64, blank=True)
    object_repr = models.CharField(max_length=255, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class DocumentSequence(models.Model):
    prefix = models.CharField(max_length=10)
    year = models.PositiveIntegerField()
    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ("prefix", "year")


class Notification(BaseModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=150)
    message = models.TextField()
    category = models.CharField(max_length=30, default="INFO")  # INFO / STOCK / PRODUCTION / SALES / FINANCE / FLEET
    link = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False)


# ─────────────────────────────────────────────────────────────
# Catalog
# ─────────────────────────────────────────────────────────────
class UnitOfMeasure(BaseModel):
    name = models.CharField(max_length=50)
    code = models.CharField(max_length=10, unique=True)  # PCS, KG, L, CASE, CRATE, BTL

    class Meta(BaseModel.Meta):
        ordering = ["code"]

    def __str__(self):
        return self.code


class ProductCategory(BaseModel):
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20, unique=True)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children")
    description = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["name"]
        verbose_name_plural = "product categories"

    def __str__(self):
        return self.name


class Product(BaseModel):
    class Type(models.TextChoices):
        RAW = "RAW", "Raw Material"
        PACKAGING = "PACKAGING", "Packaging Material"
        SEMI = "SEMI", "Semi-Finished"
        FINISHED = "FINISHED", "Finished Good"
        CONTAINER = "CONTAINER", "Returnable Container"

    sku = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=200)
    product_type = models.CharField(max_length=20, choices=Type.choices)
    category = models.ForeignKey(ProductCategory, null=True, blank=True, on_delete=models.SET_NULL, related_name="products")
    uom = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, related_name="products")
    barcode = models.CharField(max_length=50, blank=True)
    description = models.TextField(blank=True)
    pack_size = models.CharField(max_length=40, blank=True)          # e.g. "500ml", "2kg"
    units_per_case = models.PositiveIntegerField(default=1)
    weight_kg = models.DecimalField(max_digits=10, decimal_places=3, default=Decimal("0"))
    standard_cost = money()
    selling_price = money()
    vat_rate = models.DecimalField(max_digits=5, decimal_places=2, default=VAT_DEFAULT)
    reorder_level = qty()
    reorder_quantity = qty()
    shelf_life_days = models.PositiveIntegerField(default=0)
    is_returnable = models.BooleanField(default=False)               # crates / glass bottles
    deposit_amount = money()
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ["name"]

    def __str__(self):
        return f"{self.sku} — {self.name}"


class PriceList(BaseModel):
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20, unique=True)
    customer_type = models.CharField(max_length=20, blank=True)  # optional link to Customer.Type
    is_default = models.BooleanField(default=False)
    valid_from = models.DateField(null=True, blank=True)
    valid_to = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class PriceListItem(BaseModel):
    price_list = models.ForeignKey(PriceList, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="price_list_items")
    price = money()
    min_quantity = qty()

    class Meta(BaseModel.Meta):
        unique_together = ("price_list", "product", "min_quantity")


# ─────────────────────────────────────────────────────────────
# Procurement
# ─────────────────────────────────────────────────────────────
class Supplier(BaseModel):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=200)
    contact_person = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    kra_pin = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    payment_terms_days = models.PositiveIntegerField(default=30)
    current_balance = money()
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ["name"]

    def __str__(self):
        return self.name


class Warehouse(BaseModel):
    class Type(models.TextChoices):
        RAW = "RAW", "Raw Materials"
        PACKAGING = "PACKAGING", "Packaging"
        FINISHED = "FINISHED", "Finished Goods"
        GENERAL = "GENERAL", "General"
        QUARANTINE = "QUARANTINE", "Quarantine"
        EMPTIES = "EMPTIES", "Empties (Crates/Bottles)"

    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="warehouses")
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=20, unique=True)
    warehouse_type = models.CharField(max_length=20, choices=Type.choices, default=Type.GENERAL)
    manager = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="managed_warehouses")
    capacity_pallets = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ["name"]

    def __str__(self):
        return f"{self.code} — {self.name}"


class PurchaseOrder(BaseModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        APPROVED = "APPROVED", "Approved"
        PARTIAL = "PARTIAL", "Partially Received"
        RECEIVED = "RECEIVED", "Received"
        CANCELLED = "CANCELLED", "Cancelled"

    po_number = models.CharField(max_length=30, unique=True, blank=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="purchase_orders")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="purchase_orders")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="purchase_orders")
    order_date = models.DateField(default=timezone.localdate)
    expected_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    subtotal = money()
    vat_amount = money()
    total = money()
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="created_pos")
    approved_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="approved_pos")
    approved_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.po_number


class PurchaseOrderItem(BaseModel):
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = qty()
    unit_price = money()
    vat_rate = models.DecimalField(max_digits=5, decimal_places=2, default=VAT_DEFAULT)
    received_quantity = qty()
    line_total = money()

    class Meta(BaseModel.Meta):
        ordering = ["created_at"]


class GoodsReceivedNote(BaseModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        POSTED = "POSTED", "Posted"

    grn_number = models.CharField(max_length=30, unique=True, blank=True)
    purchase_order = models.ForeignKey(PurchaseOrder, null=True, blank=True, on_delete=models.PROTECT, related_name="grns")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="grns")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="grns")
    received_date = models.DateField(default=timezone.localdate)
    supplier_delivery_note = models.CharField(max_length=60, blank=True)
    supplier_invoice_no = models.CharField(max_length=60, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    received_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="grns")
    posted_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    def __str__(self):
        return self.grn_number


class GRNItem(BaseModel):
    grn = models.ForeignKey(GoodsReceivedNote, on_delete=models.CASCADE, related_name="items")
    po_item = models.ForeignKey(PurchaseOrderItem, null=True, blank=True, on_delete=models.SET_NULL)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = qty()
    unit_cost = money()
    batch_no = models.CharField(max_length=50, blank=True)
    manufacture_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["created_at"]


# ─────────────────────────────────────────────────────────────
# Inventory
# ─────────────────────────────────────────────────────────────
class StockBatch(BaseModel):
    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        QUARANTINE = "QUARANTINE", "Quarantine"
        EXPIRED = "EXPIRED", "Expired"
        DEPLETED = "DEPLETED", "Depleted"

    class Source(models.TextChoices):
        PURCHASE = "PURCHASE", "Purchase"
        PRODUCTION = "PRODUCTION", "Production"
        TRANSFER = "TRANSFER", "Transfer"
        ADJUSTMENT = "ADJUSTMENT", "Adjustment"
        RETURN = "RETURN", "Customer Return"

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="batches")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="batches")
    batch_no = models.CharField(max_length=50)
    quantity = qty()
    unit_cost = money()
    manufacture_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.AVAILABLE)
    source = models.CharField(max_length=15, choices=Source.choices, default=Source.PURCHASE)
    production_order = models.ForeignKey("ProductionOrder", null=True, blank=True, on_delete=models.SET_NULL, related_name="output_batches")

    class Meta(BaseModel.Meta):
        ordering = ["expiry_date", "created_at"]
        unique_together = ("product", "warehouse", "batch_no")

    def __str__(self):
        return f"{self.batch_no} ({self.product.sku})"


class StockMovement(BaseModel):
    class Type(models.TextChoices):
        RECEIPT = "RECEIPT", "Goods Receipt"
        PRODUCTION_IN = "PRODUCTION_IN", "Production Output"
        PRODUCTION_OUT = "PRODUCTION_OUT", "Material Consumption"
        SALE = "SALE", "Sale / Dispatch"
        TRANSFER_OUT = "TRANSFER_OUT", "Transfer Out"
        TRANSFER_IN = "TRANSFER_IN", "Transfer In"
        ADJUSTMENT = "ADJUSTMENT", "Adjustment"
        RETURN = "RETURN", "Return"

    movement_type = models.CharField(max_length=20, choices=Type.choices)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="movements")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="movements")
    batch = models.ForeignKey(StockBatch, null=True, blank=True, on_delete=models.SET_NULL, related_name="movements")
    quantity = qty()                      # signed: + in, - out
    unit_cost = money()
    balance_after = qty()
    reference_type = models.CharField(max_length=40, blank=True)
    reference_no = models.CharField(max_length=40, blank=True)
    notes = models.CharField(max_length=255, blank=True)
    performed_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="stock_movements")


class StockTransfer(BaseModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        IN_TRANSIT = "IN_TRANSIT", "In Transit"
        RECEIVED = "RECEIVED", "Received"
        CANCELLED = "CANCELLED", "Cancelled"

    transfer_number = models.CharField(max_length=30, unique=True, blank=True)
    from_warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="transfers_out")
    to_warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="transfers_in")
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.DRAFT)
    vehicle = models.ForeignKey("Vehicle", null=True, blank=True, on_delete=models.SET_NULL, related_name="transfers")
    requested_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="requested_transfers")
    dispatched_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="dispatched_transfers")
    received_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="received_transfers")
    dispatched_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)


class StockTransferItem(BaseModel):
    transfer = models.ForeignKey(StockTransfer, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = qty()
    received_quantity = qty()
    batch_allocations = models.JSONField(default=list, blank=True)  # [{batch_no, quantity, unit_cost, expiry_date}]

    class Meta(BaseModel.Meta):
        ordering = ["created_at"]


class StockAdjustment(BaseModel):
    class Reason(models.TextChoices):
        STOCK_COUNT = "STOCK_COUNT", "Stock Count Variance"
        DAMAGE = "DAMAGE", "Damage / Breakage"
        EXPIRY = "EXPIRY", "Expiry Write-off"
        THEFT = "THEFT", "Theft / Loss"
        OPENING = "OPENING", "Opening Balance"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    adjustment_number = models.CharField(max_length=30, unique=True, blank=True)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="adjustments")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="adjustments")
    batch = models.ForeignKey(StockBatch, null=True, blank=True, on_delete=models.SET_NULL, related_name="adjustments")
    batch_no = models.CharField(max_length=50, blank=True)    # for positive adjustments creating a batch
    quantity = qty()                                          # signed
    unit_cost = money()
    reason = models.CharField(max_length=20, choices=Reason.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    notes = models.TextField(blank=True)
    requested_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="requested_adjustments")
    approved_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="approved_adjustments")
    approved_at = models.DateTimeField(null=True, blank=True)


# ─────────────────────────────────────────────────────────────
# Production
# ─────────────────────────────────────────────────────────────
class ProductionLine(BaseModel):
    class Type(models.TextChoices):
        BOTTLING_GLASS = "BOTTLING_GLASS", "Glass Bottling"
        BOTTLING_PET = "BOTTLING_PET", "PET Bottling"
        CANNING = "CANNING", "Canning"
        SYRUP = "SYRUP", "Syrup / Mixing"
        PROCESSING = "PROCESSING", "Food Processing"
        BAKERY = "BAKERY", "Bakery"
        PACKAGING = "PACKAGING", "Packaging"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Running"
        IDLE = "IDLE", "Idle"
        MAINTENANCE = "MAINTENANCE", "Under Maintenance"
        DECOMMISSIONED = "DECOMMISSIONED", "Decommissioned"

    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="production_lines")
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20, unique=True)
    line_type = models.CharField(max_length=20, choices=Type.choices, default=Type.OTHER)
    capacity_per_hour = qty()       # units per hour
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.IDLE)
    supervisor = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="supervised_lines")

    class Meta(BaseModel.Meta):
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} — {self.name}"


class BillOfMaterials(BaseModel):
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="boms")
    code = models.CharField(max_length=30, unique=True)
    version = models.CharField(max_length=10, default="1.0")
    output_quantity = models.DecimalField(max_digits=16, decimal_places=3, default=Decimal("1"))
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        unique_together = ("product", "version")
        verbose_name_plural = "bills of materials"

    def __str__(self):
        return f"{self.code} v{self.version}"


class BOMItem(BaseModel):
    bom = models.ForeignKey(BillOfMaterials, on_delete=models.CASCADE, related_name="items")
    component = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="used_in_boms")
    quantity = models.DecimalField(max_digits=16, decimal_places=4)  # per bom.output_quantity
    wastage_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0"))

    class Meta(BaseModel.Meta):
        ordering = ["created_at"]


class ProductionPlan(BaseModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        APPROVED = "APPROVED", "Approved"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    plan_number = models.CharField(max_length=30, unique=True, blank=True)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="production_plans")
    name = models.CharField(max_length=150)
    period_start = models.DateField()
    period_end = models.DateField()
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.DRAFT)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="created_plans")
    approved_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="approved_plans")
    approved_at = models.DateTimeField(null=True, blank=True)


class ProductionPlanItem(BaseModel):
    plan = models.ForeignKey(ProductionPlan, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    production_line = models.ForeignKey(ProductionLine, null=True, blank=True, on_delete=models.SET_NULL)
    planned_quantity = qty()
    scheduled_date = models.DateField(null=True, blank=True)
    notes = models.CharField(max_length=255, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["scheduled_date", "created_at"]


class ProductionOrder(BaseModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        RELEASED = "RELEASED", "Released"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        NORMAL = "NORMAL", "Normal"
        HIGH = "HIGH", "High"
        URGENT = "URGENT", "Urgent"

    order_number = models.CharField(max_length=30, unique=True, blank=True)
    plan = models.ForeignKey(ProductionPlan, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="production_orders")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="production_orders")
    bom = models.ForeignKey(BillOfMaterials, on_delete=models.PROTECT, related_name="production_orders")
    production_line = models.ForeignKey(ProductionLine, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders")
    source_warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="production_issues")
    output_warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="production_receipts")
    planned_quantity = qty()
    produced_quantity = qty()
    rejected_quantity = qty()
    batch_no = models.CharField(max_length=50, blank=True)
    scheduled_start = models.DateTimeField(null=True, blank=True)
    scheduled_end = models.DateTimeField(null=True, blank=True)
    actual_start = models.DateTimeField(null=True, blank=True)
    actual_end = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.DRAFT)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    total_material_cost = money()
    unit_cost = money()
    supervisor = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="supervised_orders")
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="created_production_orders")
    notes = models.TextField(blank=True)

    @property
    def yield_percent(self):
        total = self.produced_quantity + self.rejected_quantity
        return round(float(self.produced_quantity / total * 100), 2) if total else 0

    def __str__(self):
        return self.order_number


class MaterialConsumption(BaseModel):
    production_order = models.ForeignKey(ProductionOrder, on_delete=models.CASCADE, related_name="consumptions")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    batch = models.ForeignKey(StockBatch, null=True, on_delete=models.SET_NULL)
    quantity = qty()
    unit_cost = money()

    @property
    def total_cost(self):
        return self.quantity * self.unit_cost


class QualityCheck(BaseModel):
    class Type(models.TextChoices):
        RAW_MATERIAL = "RAW_MATERIAL", "Incoming Raw Material"
        IN_PROCESS = "IN_PROCESS", "In-Process"
        FINISHED = "FINISHED", "Finished Product"

    class Result(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PASS = "PASS", "Pass"
        FAIL = "FAIL", "Fail"
        CONDITIONAL = "CONDITIONAL", "Conditional Release"

    check_type = models.CharField(max_length=20, choices=Type.choices)
    production_order = models.ForeignKey(ProductionOrder, null=True, blank=True, on_delete=models.CASCADE, related_name="quality_checks")
    batch = models.ForeignKey(StockBatch, null=True, blank=True, on_delete=models.SET_NULL, related_name="quality_checks")
    parameters = models.JSONField(default=dict, blank=True)  # {"brix": 10.8, "ph": 2.5, "co2_volumes": 3.7, "fill_volume_ml": 500}
    result = models.CharField(max_length=15, choices=Result.choices, default=Result.PENDING)
    checked_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="quality_checks")
    checked_at = models.DateTimeField(default=timezone.now)
    remarks = models.TextField(blank=True)


class MachineDowntime(BaseModel):
    class Reason(models.TextChoices):
        BREAKDOWN = "BREAKDOWN", "Breakdown"
        CHANGEOVER = "CHANGEOVER", "Changeover"
        CLEANING = "CLEANING", "Cleaning / CIP"
        POWER = "POWER", "Power Outage"
        MATERIAL_SHORTAGE = "MATERIAL_SHORTAGE", "Material Shortage"
        PLANNED = "PLANNED", "Planned Maintenance"
        OTHER = "OTHER", "Other"

    production_line = models.ForeignKey(ProductionLine, on_delete=models.CASCADE, related_name="downtimes")
    production_order = models.ForeignKey(ProductionOrder, null=True, blank=True, on_delete=models.SET_NULL, related_name="downtimes")
    reason = models.CharField(max_length=20, choices=Reason.choices)
    start_time = models.DateTimeField()
    end_time = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    reported_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="downtimes")

    @property
    def duration_minutes(self):
        end = self.end_time or timezone.now()
        return round((end - self.start_time).total_seconds() / 60, 1)


# ─────────────────────────────────────────────────────────────
# Customers & sales
# ─────────────────────────────────────────────────────────────
class Route(BaseModel):
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="routes")
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=20, unique=True)
    sales_rep = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="routes")
    visit_days = models.CharField(max_length=40, blank=True)  # "MON,THU"
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} — {self.name}"


class Customer(BaseModel):
    class Type(models.TextChoices):
        DISTRIBUTOR = "DISTRIBUTOR", "Distributor"
        WHOLESALER = "WHOLESALER", "Wholesaler"
        SUPERMARKET = "SUPERMARKET", "Supermarket"
        RETAILER = "RETAILER", "Retailer / Duka"
        HORECA = "HORECA", "Hotel / Restaurant / Café"
        KEY_ACCOUNT = "KEY_ACCOUNT", "Key Account"

    customer_code = models.CharField(max_length=20, unique=True, blank=True)
    business_name = models.CharField(max_length=200)
    customer_type = models.CharField(max_length=20, choices=Type.choices, default=Type.RETAILER)
    contact_person = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    kra_pin = models.CharField(max_length=20, blank=True)
    county = models.CharField(max_length=80, blank=True)
    town = models.CharField(max_length=80, blank=True)
    address = models.TextField(blank=True)
    latitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    longitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="customers")
    route = models.ForeignKey(Route, null=True, blank=True, on_delete=models.SET_NULL, related_name="customers")
    sales_rep = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="customers")
    parent_distributor = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="sub_customers")
    price_list = models.ForeignKey(PriceList, null=True, blank=True, on_delete=models.SET_NULL, related_name="customers")
    credit_limit = money()
    payment_terms_days = models.PositiveIntegerField(default=0)  # 0 = cash
    current_balance = money()
    empties_balance = models.IntegerField(default=0)            # crates/bottles held by customer
    is_active = models.BooleanField(default=True)
    onboarded_date = models.DateField(default=timezone.localdate)

    class Meta(BaseModel.Meta):
        ordering = ["business_name"]

    @property
    def available_credit(self):
        return self.credit_limit - self.current_balance

    def __str__(self):
        return f"{self.customer_code} — {self.business_name}"


class SalesOrder(BaseModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SUBMITTED = "SUBMITTED", "Submitted"
        APPROVED = "APPROVED", "Approved"
        DISPATCHED = "DISPATCHED", "Dispatched"
        DELIVERED = "DELIVERED", "Delivered"
        PARTIAL = "PARTIAL", "Partially Delivered"
        CANCELLED = "CANCELLED", "Cancelled"

    class Source(models.TextChoices):
        REP = "REP", "Sales Rep"
        OFFICE = "OFFICE", "Office"
        PHONE = "PHONE", "Phone / WhatsApp"

    order_number = models.CharField(max_length=30, unique=True, blank=True)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="orders")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="sales_orders")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="sales_orders")
    sales_rep = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="sales_orders")
    order_date = models.DateField(default=timezone.localdate)
    requested_delivery_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.DRAFT)
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.OFFICE)
    subtotal = money()
    discount_amount = money()
    vat_amount = money()
    total = money()
    cost_of_goods = money()
    approved_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="approved_sales_orders")
    approved_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    def __str__(self):
        return self.order_number


class SalesOrderItem(BaseModel):
    order = models.ForeignKey(SalesOrder, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = qty()
    unit_price = money()
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0"))
    vat_rate = models.DecimalField(max_digits=5, decimal_places=2, default=VAT_DEFAULT)
    vat_amount = money()
    line_total = money()
    delivered_quantity = qty()

    class Meta(BaseModel.Meta):
        ordering = ["created_at"]


class CustomerVisit(BaseModel):
    class Outcome(models.TextChoices):
        ORDER_TAKEN = "ORDER_TAKEN", "Order Taken"
        NO_ORDER = "NO_ORDER", "No Order"
        CLOSED = "CLOSED", "Outlet Closed"
        COLLECTION = "COLLECTION", "Payment Collection"
        MERCHANDISING = "MERCHANDISING", "Merchandising"

    sales_rep = models.ForeignKey(User, on_delete=models.PROTECT, related_name="visits")
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="visits")
    check_in_time = models.DateTimeField(default=timezone.now)
    check_out_time = models.DateTimeField(null=True, blank=True)
    latitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    longitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    outcome = models.CharField(max_length=20, choices=Outcome.choices, default=Outcome.NO_ORDER)
    sales_order = models.ForeignKey(SalesOrder, null=True, blank=True, on_delete=models.SET_NULL, related_name="visits")
    notes = models.TextField(blank=True)


class SalesTarget(BaseModel):
    sales_rep = models.ForeignKey(User, on_delete=models.CASCADE, related_name="targets")
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="sales_targets")
    period_start = models.DateField()
    period_end = models.DateField()
    target_amount = money()
    target_cases = models.PositiveIntegerField(default=0)
    category = models.ForeignKey(ProductCategory, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta(BaseModel.Meta):
        ordering = ["-period_start"]


# ─────────────────────────────────────────────────────────────
# Distribution & fleet
# ─────────────────────────────────────────────────────────────
class Vehicle(BaseModel):
    class Type(models.TextChoices):
        TRUCK = "TRUCK", "Truck"
        VAN = "VAN", "Van"
        PICKUP = "PICKUP", "Pickup"
        MOTORBIKE = "MOTORBIKE", "Motorbike"
        TRAILER = "TRAILER", "Trailer"

    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        ON_TRIP = "ON_TRIP", "On Trip"
        MAINTENANCE = "MAINTENANCE", "In Maintenance"
        INACTIVE = "INACTIVE", "Inactive"

    class Ownership(models.TextChoices):
        OWNED = "OWNED", "Company Owned"
        LEASED = "LEASED", "Leased"
        CONTRACTED = "CONTRACTED", "Contracted Transporter"

    registration_number = models.CharField(max_length=20, unique=True)
    make = models.CharField(max_length=50, blank=True)
    model = models.CharField(max_length=50, blank=True)
    vehicle_type = models.CharField(max_length=15, choices=Type.choices, default=Type.TRUCK)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="vehicles")
    ownership = models.CharField(max_length=15, choices=Ownership.choices, default=Ownership.OWNED)
    capacity_kg = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    capacity_cases = models.PositiveIntegerField(default=0)
    fuel_type = models.CharField(max_length=15, default="DIESEL")
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.AVAILABLE)
    odometer = models.PositiveIntegerField(default=0)
    insurance_expiry = models.DateField(null=True, blank=True)
    inspection_expiry = models.DateField(null=True, blank=True)
    tracker_id = models.CharField(max_length=50, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["registration_number"]

    def __str__(self):
        return self.registration_number


class DriverProfile(BaseModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="driver_profile")
    license_number = models.CharField(max_length=30)
    license_class = models.CharField(max_length=20, blank=True)
    license_expiry = models.DateField(null=True, blank=True)
    is_available = models.BooleanField(default=True)

    def __str__(self):
        return self.user.full_name


class DeliveryTrip(BaseModel):
    class Status(models.TextChoices):
        PLANNED = "PLANNED", "Planned"
        LOADING = "LOADING", "Loading"
        IN_TRANSIT = "IN_TRANSIT", "In Transit"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    trip_number = models.CharField(max_length=30, unique=True, blank=True)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="trips")
    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT, related_name="trips")
    driver = models.ForeignKey(User, on_delete=models.PROTECT, related_name="trips")
    turn_boy = models.CharField(max_length=120, blank=True)
    route = models.ForeignKey(Route, null=True, blank=True, on_delete=models.SET_NULL, related_name="trips")
    loaded_from = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="trips")
    trip_date = models.DateField(default=timezone.localdate)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.PLANNED)
    start_odometer = models.PositiveIntegerField(null=True, blank=True)
    end_odometer = models.PositiveIntegerField(null=True, blank=True)
    departed_at = models.DateTimeField(null=True, blank=True)
    returned_at = models.DateTimeField(null=True, blank=True)
    total_cases = models.PositiveIntegerField(default=0)
    cash_collected = money()
    empties_collected = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="created_trips")
    notes = models.TextField(blank=True)

    @property
    def distance_km(self):
        if self.start_odometer is not None and self.end_odometer is not None:
            return self.end_odometer - self.start_odometer
        return None


class Delivery(BaseModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        DELIVERED = "DELIVERED", "Delivered"
        PARTIAL = "PARTIAL", "Partially Delivered"
        FAILED = "FAILED", "Failed"

    trip = models.ForeignKey(DeliveryTrip, on_delete=models.CASCADE, related_name="deliveries")
    sales_order = models.ForeignKey(SalesOrder, on_delete=models.PROTECT, related_name="deliveries")
    sequence = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    delivered_at = models.DateTimeField(null=True, blank=True)
    received_by_name = models.CharField(max_length=120, blank=True)
    received_by_phone = models.CharField(max_length=20, blank=True)
    latitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    longitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    empties_collected = models.PositiveIntegerField(default=0)
    cash_collected = money()
    failure_reason = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["sequence"]
        verbose_name_plural = "deliveries"


class FuelLog(BaseModel):
    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name="fuel_logs")
    trip = models.ForeignKey(DeliveryTrip, null=True, blank=True, on_delete=models.SET_NULL, related_name="fuel_logs")
    driver = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="fuel_logs")
    date = models.DateField(default=timezone.localdate)
    litres = models.DecimalField(max_digits=10, decimal_places=2)
    cost = money()
    odometer = models.PositiveIntegerField(default=0)
    station = models.CharField(max_length=120, blank=True)
    receipt_no = models.CharField(max_length=50, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["-date"]


class VehicleMaintenance(BaseModel):
    class Type(models.TextChoices):
        SERVICE = "SERVICE", "Routine Service"
        REPAIR = "REPAIR", "Repair"
        TYRES = "TYRES", "Tyres"
        INSPECTION = "INSPECTION", "NTSA Inspection"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        SCHEDULED = "SCHEDULED", "Scheduled"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        COMPLETED = "COMPLETED", "Completed"

    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name="maintenance_records")
    maintenance_type = models.CharField(max_length=15, choices=Type.choices)
    description = models.TextField()
    vendor = models.CharField(max_length=120, blank=True)
    cost = money()
    service_date = models.DateField(default=timezone.localdate)
    odometer = models.PositiveIntegerField(default=0)
    next_service_date = models.DateField(null=True, blank=True)
    next_service_odometer = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.SCHEDULED)

    class Meta(BaseModel.Meta):
        ordering = ["-service_date"]


# ─────────────────────────────────────────────────────────────
# Finance
# ─────────────────────────────────────────────────────────────
class Account(BaseModel):
    class Type(models.TextChoices):
        ASSET = "ASSET", "Asset"
        LIABILITY = "LIABILITY", "Liability"
        EQUITY = "EQUITY", "Equity"
        INCOME = "INCOME", "Income"
        EXPENSE = "EXPENSE", "Expense"

    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=150)
    account_type = models.CharField(max_length=10, choices=Type.choices)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children")
    description = models.TextField(blank=True)
    is_system = models.BooleanField(default=False)   # used by auto-posting, cannot be deleted
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} {self.name}"


class JournalEntry(BaseModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        POSTED = "POSTED", "Posted"
        REVERSED = "REVERSED", "Reversed"

    entry_number = models.CharField(max_length=30, unique=True, blank=True)
    date = models.DateField(default=timezone.localdate)
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="journal_entries")
    description = models.CharField(max_length=255)
    reference_type = models.CharField(max_length=40, blank=True)
    reference_no = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    is_automatic = models.BooleanField(default=False)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="journal_entries")
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["-date", "-created_at"]
        verbose_name_plural = "journal entries"


class JournalLine(BaseModel):
    entry = models.ForeignKey(JournalEntry, on_delete=models.CASCADE, related_name="items")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="lines")
    debit = money()
    credit = money()
    description = models.CharField(max_length=255, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["created_at"]


class Invoice(BaseModel):
    class Status(models.TextChoices):
        UNPAID = "UNPAID", "Unpaid"
        PARTIAL = "PARTIAL", "Partially Paid"
        PAID = "PAID", "Paid"
        VOID = "VOID", "Void"

    invoice_number = models.CharField(max_length=30, unique=True, blank=True)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="invoices")
    sales_order = models.ForeignKey(SalesOrder, null=True, blank=True, on_delete=models.PROTECT, related_name="invoices")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="invoices")
    issue_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField()
    subtotal = money()
    discount_amount = money()
    vat_amount = money()
    total = money()
    amount_paid = money()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.UNPAID)
    etims_invoice_number = models.CharField(max_length=60, blank=True)
    etims_status = models.CharField(max_length=20, default="PENDING")
    notes = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["-issue_date", "-created_at"]

    @property
    def balance(self):
        return self.total - self.amount_paid

    @property
    def is_overdue(self):
        return self.status in (self.Status.UNPAID, self.Status.PARTIAL) and self.due_date < timezone.localdate()


class Payment(BaseModel):
    class Method(models.TextChoices):
        CASH = "CASH", "Cash"
        MPESA = "MPESA", "M-Pesa"
        BANK = "BANK", "Bank Transfer"
        CHEQUE = "CHEQUE", "Cheque"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        CONFIRMED = "CONFIRMED", "Confirmed"
        FAILED = "FAILED", "Failed"
        REVERSED = "REVERSED", "Reversed"

    receipt_number = models.CharField(max_length=30, unique=True, blank=True)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="payments")
    invoice = models.ForeignKey(Invoice, null=True, blank=True, on_delete=models.SET_NULL, related_name="payments")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="payments")
    amount = money()
    method = models.CharField(max_length=10, choices=Method.choices, default=Method.CASH)
    reference = models.CharField(max_length=60, blank=True)
    mpesa_receipt = models.CharField(max_length=30, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    payment_date = models.DateField(default=timezone.localdate)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.CONFIRMED)
    allocations = models.JSONField(default=list, blank=True)  # [{invoice_number, amount}]
    received_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="payments_received")
    notes = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["-payment_date", "-created_at"]


class MpesaTransaction(BaseModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SUCCESS = "SUCCESS", "Success"
        FAILED = "FAILED", "Failed"

    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.SET_NULL, related_name="mpesa_transactions")
    invoice = models.ForeignKey(Invoice, null=True, blank=True, on_delete=models.SET_NULL, related_name="mpesa_transactions")
    phone = models.CharField(max_length=20)
    amount = money()
    account_reference = models.CharField(max_length=40)
    merchant_request_id = models.CharField(max_length=80, blank=True)
    checkout_request_id = models.CharField(max_length=80, blank=True, db_index=True)
    result_code = models.CharField(max_length=10, blank=True)
    result_desc = models.CharField(max_length=255, blank=True)
    mpesa_receipt = models.CharField(max_length=30, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    payment = models.ForeignKey(Payment, null=True, blank=True, on_delete=models.SET_NULL, related_name="mpesa_transactions")
    initiated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    raw_callback = models.JSONField(default=dict, blank=True)


class SupplierBill(BaseModel):
    class Status(models.TextChoices):
        UNPAID = "UNPAID", "Unpaid"
        PARTIAL = "PARTIAL", "Partially Paid"
        PAID = "PAID", "Paid"
        VOID = "VOID", "Void"

    bill_number = models.CharField(max_length=30, unique=True, blank=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="bills")
    purchase_order = models.ForeignKey(PurchaseOrder, null=True, blank=True, on_delete=models.SET_NULL, related_name="bills")
    grn = models.ForeignKey(GoodsReceivedNote, null=True, blank=True, on_delete=models.SET_NULL, related_name="bills")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="supplier_bills")
    supplier_invoice_no = models.CharField(max_length=60, blank=True)
    bill_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField()
    subtotal = money()
    vat_amount = money()
    total = money()
    amount_paid = money()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.UNPAID)

    @property
    def balance(self):
        return self.total - self.amount_paid


class SupplierPayment(BaseModel):
    payment_number = models.CharField(max_length=30, unique=True, blank=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="payments")
    bill = models.ForeignKey(SupplierBill, null=True, blank=True, on_delete=models.SET_NULL, related_name="payments")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="supplier_payments")
    amount = money()
    method = models.CharField(max_length=10, choices=Payment.Method.choices, default=Payment.Method.BANK)
    reference = models.CharField(max_length=60, blank=True)
    payment_date = models.DateField(default=timezone.localdate)
    paid_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="supplier_payments")
    notes = models.TextField(blank=True)


class ExpenseCategory(BaseModel):
    name = models.CharField(max_length=100)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="expense_categories")

    class Meta(BaseModel.Meta):
        ordering = ["name"]
        verbose_name_plural = "expense categories"

    def __str__(self):
        return self.name


class Expense(BaseModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending Approval"
        APPROVED = "APPROVED", "Approved"
        PAID = "PAID", "Paid"
        REJECTED = "REJECTED", "Rejected"

    expense_number = models.CharField(max_length=30, unique=True, blank=True)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="expenses")
    category = models.ForeignKey(ExpenseCategory, on_delete=models.PROTECT, related_name="expenses")
    amount = money()
    vat_amount = money()
    payee = models.CharField(max_length=150)
    description = models.TextField()
    expense_date = models.DateField(default=timezone.localdate)
    payment_method = models.CharField(max_length=10, choices=Payment.Method.choices, default=Payment.Method.CASH)
    reference = models.CharField(max_length=60, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    recorded_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="recorded_expenses")
    approved_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="approved_expenses")
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["-expense_date", "-created_at"]