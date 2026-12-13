"""
KiwandaOne ERP — serializers
Line items are nested and writable via `items` (related_name="items" on every line-item model).
"""
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from .models import (
    Account, AuditLog, BillOfMaterials, BOMItem, Branch, Customer, CustomerVisit, Delivery, DeliveryTrip,
    DriverProfile, Expense, ExpenseCategory, FuelLog, GoodsReceivedNote, GRNItem, Invoice, JournalEntry,
    JournalLine, MachineDowntime, MaterialConsumption, MpesaTransaction, Notification, Payment, PriceList,
    PriceListItem, Product, ProductCategory, ProductionLine, ProductionOrder, ProductionPlan,
    ProductionPlanItem, PurchaseOrder, PurchaseOrderItem, QualityCheck, Route, SalesOrder, SalesOrderItem,
    SalesTarget, StockAdjustment, StockBatch, StockMovement, StockTransfer, StockTransferItem, Supplier,
    SupplierBill, SupplierPayment, UnitOfMeasure, User, Vehicle, VehicleMaintenance, Warehouse,
)

EXCLUDE = ("is_deleted", "deleted_at")


def display(source):
    return serializers.CharField(source=source, read_only=True, default=None)


class WritableItemsMixin:
    """Create/replace nested `items` for a parent serializer. Subclass sets `item_fk`."""
    item_fk = None

    def create(self, validated_data):
        items = validated_data.pop("items", [])
        instance = super().create(validated_data)
        self._save_items(instance, items)
        return instance

    def update(self, instance, validated_data):
        items = validated_data.pop("items", None)
        instance = super().update(instance, validated_data)
        if items is not None:
            instance.items.all().delete()
            self._save_items(instance, items)
        return instance

    def _save_items(self, instance, items):
        model = self.fields["items"].child.Meta.model
        for data in items:
            data.pop("id", None)
            model.objects.create(**{self.item_fk: instance}, **data)


# ─────────────────────────────────────────────────────────────
# Auth & users
# ─────────────────────────────────────────────────────────────
class LoginSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["role"] = user.role
        token["name"] = user.full_name
        token["branch"] = str(user.branch_id) if user.branch_id else None
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        data["user"] = UserSerializer(self.user).data
        return data


class UserSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)
    role_display = display("get_role_display")
    branch_name = display("branch.name")
    password = serializers.CharField(write_only=True, required=False, validators=[validate_password])

    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name", "full_name", "role", "role_display",
                  "phone", "employee_no", "national_id", "branch", "branch_name", "is_active", "is_superuser",
                  "last_login", "date_joined", "password"]
        read_only_fields = ["is_superuser", "last_login", "date_joined"]

    def create(self, validated_data):
        password = validated_data.pop("password", None)
        user = User(**validated_data)
        user.set_password(password) if password else user.set_unusable_password()
        user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        instance = super().update(instance, validated_data)
        if password:
            instance.set_password(password)
            instance.save(update_fields=["password"])
        return instance


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField()
    new_password = serializers.CharField(validators=[validate_password])


class BranchSerializer(serializers.ModelSerializer):
    branch_type_display = display("get_branch_type_display")
    user_count = serializers.IntegerField(source="users.count", read_only=True)

    class Meta:
        model = Branch
        exclude = EXCLUDE


class AuditLogSerializer(serializers.ModelSerializer):
    user_name = display("user.full_name")

    class Meta:
        model = AuditLog
        fields = "__all__"


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        exclude = EXCLUDE
        read_only_fields = ["user"]


# ─────────────────────────────────────────────────────────────
# Catalog
# ─────────────────────────────────────────────────────────────
class UnitOfMeasureSerializer(serializers.ModelSerializer):
    class Meta:
        model = UnitOfMeasure
        exclude = EXCLUDE


class ProductCategorySerializer(serializers.ModelSerializer):
    parent_name = display("parent.name")
    product_count = serializers.IntegerField(source="products.count", read_only=True)

    class Meta:
        model = ProductCategory
        exclude = EXCLUDE


class ProductSerializer(serializers.ModelSerializer):
    category_name = display("category.name")
    uom_code = display("uom.code")
    product_type_display = display("get_product_type_display")
    on_hand = serializers.DecimalField(max_digits=18, decimal_places=3, read_only=True, required=False)

    class Meta:
        model = Product
        exclude = EXCLUDE


class PriceListItemSerializer(serializers.ModelSerializer):
    product_name = display("product.name")
    product_sku = display("product.sku")

    class Meta:
        model = PriceListItem
        exclude = EXCLUDE
        read_only_fields = ["price_list"]


class PriceListSerializer(WritableItemsMixin, serializers.ModelSerializer):
    item_fk = "price_list"
    items = PriceListItemSerializer(many=True, required=False)

    class Meta:
        model = PriceList
        exclude = EXCLUDE


# ─────────────────────────────────────────────────────────────
# Procurement
# ─────────────────────────────────────────────────────────────
class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        exclude = EXCLUDE
        read_only_fields = ["current_balance"]


class PurchaseOrderItemSerializer(serializers.ModelSerializer):
    product_name = display("product.name")
    product_sku = display("product.sku")
    uom = display("product.uom.code")

    class Meta:
        model = PurchaseOrderItem
        exclude = EXCLUDE
        read_only_fields = ["purchase_order", "received_quantity", "line_total"]


class PurchaseOrderSerializer(WritableItemsMixin, serializers.ModelSerializer):
    item_fk = "purchase_order"
    items = PurchaseOrderItemSerializer(many=True, required=False)
    supplier_name = display("supplier.name")
    branch_name = display("branch.name")
    warehouse_name = display("warehouse.name")
    status_display = display("get_status_display")
    created_by_name = display("created_by.full_name")
    approved_by_name = display("approved_by.full_name")

    class Meta:
        model = PurchaseOrder
        exclude = EXCLUDE
        read_only_fields = ["po_number", "status", "subtotal", "vat_amount", "total", "created_by", "approved_by", "approved_at"]


class GRNItemSerializer(serializers.ModelSerializer):
    product_name = display("product.name")
    product_sku = display("product.sku")

    class Meta:
        model = GRNItem
        exclude = EXCLUDE
        read_only_fields = ["grn"]


class GoodsReceivedNoteSerializer(WritableItemsMixin, serializers.ModelSerializer):
    item_fk = "grn"
    items = GRNItemSerializer(many=True, required=False)
    supplier_name = display("supplier.name")
    warehouse_name = display("warehouse.name")
    po_number = display("purchase_order.po_number")
    received_by_name = display("received_by.full_name")

    class Meta:
        model = GoodsReceivedNote
        exclude = EXCLUDE
        read_only_fields = ["grn_number", "status", "received_by", "posted_at"]


# ─────────────────────────────────────────────────────────────
# Inventory
# ─────────────────────────────────────────────────────────────
class WarehouseSerializer(serializers.ModelSerializer):
    branch_name = display("branch.name")
    manager_name = display("manager.full_name")
    warehouse_type_display = display("get_warehouse_type_display")

    class Meta:
        model = Warehouse
        exclude = EXCLUDE


class StockBatchSerializer(serializers.ModelSerializer):
    product_name = display("product.name")
    product_sku = display("product.sku")
    uom = display("product.uom.code")
    warehouse_name = display("warehouse.name")
    branch_name = display("warehouse.branch.name")
    days_to_expiry = serializers.SerializerMethodField()

    class Meta:
        model = StockBatch
        exclude = EXCLUDE

    def get_days_to_expiry(self, obj):
        from django.utils import timezone
        return (obj.expiry_date - timezone.localdate()).days if obj.expiry_date else None


class StockMovementSerializer(serializers.ModelSerializer):
    product_name = display("product.name")
    product_sku = display("product.sku")
    warehouse_name = display("warehouse.name")
    batch_no = display("batch.batch_no")
    movement_type_display = display("get_movement_type_display")
    performed_by_name = display("performed_by.full_name")

    class Meta:
        model = StockMovement
        exclude = EXCLUDE


class StockTransferItemSerializer(serializers.ModelSerializer):
    product_name = display("product.name")
    product_sku = display("product.sku")

    class Meta:
        model = StockTransferItem
        exclude = EXCLUDE
        read_only_fields = ["transfer", "received_quantity", "batch_allocations"]


class StockTransferSerializer(WritableItemsMixin, serializers.ModelSerializer):
    item_fk = "transfer"
    items = StockTransferItemSerializer(many=True, required=False)
    from_warehouse_name = display("from_warehouse.name")
    to_warehouse_name = display("to_warehouse.name")
    vehicle_registration = display("vehicle.registration_number")
    requested_by_name = display("requested_by.full_name")
    status_display = display("get_status_display")

    class Meta:
        model = StockTransfer
        exclude = EXCLUDE
        read_only_fields = ["transfer_number", "status", "requested_by", "dispatched_by", "received_by",
                            "dispatched_at", "received_at"]

    def validate(self, attrs):
        f, t = attrs.get("from_warehouse"), attrs.get("to_warehouse")
        if f and t and f == t:
            raise serializers.ValidationError("Source and destination warehouses must differ.")
        return attrs


class StockAdjustmentSerializer(serializers.ModelSerializer):
    product_name = display("product.name")
    warehouse_name = display("warehouse.name")
    reason_display = display("get_reason_display")
    requested_by_name = display("requested_by.full_name")
    approved_by_name = display("approved_by.full_name")

    class Meta:
        model = StockAdjustment
        exclude = EXCLUDE
        read_only_fields = ["adjustment_number", "status", "requested_by", "approved_by", "approved_at"]


# ─────────────────────────────────────────────────────────────
# Production
# ─────────────────────────────────────────────────────────────
class ProductionLineSerializer(serializers.ModelSerializer):
    branch_name = display("branch.name")
    supervisor_name = display("supervisor.full_name")
    line_type_display = display("get_line_type_display")
    status_display = display("get_status_display")

    class Meta:
        model = ProductionLine
        exclude = EXCLUDE


class BOMItemSerializer(serializers.ModelSerializer):
    component_name = display("component.name")
    component_sku = display("component.sku")
    uom = display("component.uom.code")
    unit_cost = serializers.DecimalField(source="component.standard_cost", max_digits=16, decimal_places=2, read_only=True)

    class Meta:
        model = BOMItem
        exclude = EXCLUDE
        read_only_fields = ["bom"]


class BillOfMaterialsSerializer(WritableItemsMixin, serializers.ModelSerializer):
    item_fk = "bom"
    items = BOMItemSerializer(many=True, required=False)
    product_name = display("product.name")
    product_sku = display("product.sku")
    estimated_unit_cost = serializers.SerializerMethodField()

    class Meta:
        model = BillOfMaterials
        exclude = EXCLUDE

    def get_estimated_unit_cost(self, obj):
        total = sum(i.quantity * (1 + i.wastage_percent / 100) * i.component.standard_cost for i in obj.items.all())
        return round(total / obj.output_quantity, 2) if obj.output_quantity else 0


class ProductionPlanItemSerializer(serializers.ModelSerializer):
    product_name = display("product.name")
    product_sku = display("product.sku")
    line_name = display("production_line.name")

    class Meta:
        model = ProductionPlanItem
        exclude = EXCLUDE
        read_only_fields = ["plan"]


class ProductionPlanSerializer(WritableItemsMixin, serializers.ModelSerializer):
    item_fk = "plan"
    items = ProductionPlanItemSerializer(many=True, required=False)
    branch_name = display("branch.name")
    status_display = display("get_status_display")
    created_by_name = display("created_by.full_name")
    approved_by_name = display("approved_by.full_name")
    order_count = serializers.IntegerField(source="orders.count", read_only=True)

    class Meta:
        model = ProductionPlan
        exclude = EXCLUDE
        read_only_fields = ["plan_number", "status", "created_by", "approved_by", "approved_at"]

    def validate(self, attrs):
        s, e = attrs.get("period_start"), attrs.get("period_end")
        if s and e and e < s:
            raise serializers.ValidationError("Period end must be after period start.")
        return attrs


class MaterialConsumptionSerializer(serializers.ModelSerializer):
    product_name = display("product.name")
    batch_no = display("batch.batch_no")
    total_cost = serializers.DecimalField(max_digits=18, decimal_places=2, read_only=True)

    class Meta:
        model = MaterialConsumption
        exclude = EXCLUDE


class ProductionOrderSerializer(serializers.ModelSerializer):
    product_name = display("product.name")
    product_sku = display("product.sku")
    bom_code = display("bom.code")
    line_name = display("production_line.name")
    branch_name = display("branch.name")
    plan_number = display("plan.plan_number")
    source_warehouse_name = display("source_warehouse.name")
    output_warehouse_name = display("output_warehouse.name")
    supervisor_name = display("supervisor.full_name")
    status_display = display("get_status_display")
    yield_percent = serializers.FloatField(read_only=True)
    consumptions = MaterialConsumptionSerializer(many=True, read_only=True)

    class Meta:
        model = ProductionOrder
        exclude = EXCLUDE
        read_only_fields = ["order_number", "status", "produced_quantity", "rejected_quantity", "actual_start",
                            "actual_end", "total_material_cost", "unit_cost", "created_by"]

    def validate(self, attrs):
        bom, product = attrs.get("bom"), attrs.get("product")
        if bom and product and bom.product_id != product.id:
            raise serializers.ValidationError({"bom": "This BOM belongs to a different product."})
        return attrs


class QualityCheckSerializer(serializers.ModelSerializer):
    order_number = display("production_order.order_number")
    batch_no = display("batch.batch_no")
    product_name = display("batch.product.name")
    checked_by_name = display("checked_by.full_name")
    result_display = display("get_result_display")

    class Meta:
        model = QualityCheck
        exclude = EXCLUDE
        read_only_fields = ["checked_by"]


class MachineDowntimeSerializer(serializers.ModelSerializer):
    line_name = display("production_line.name")
    order_number = display("production_order.order_number")
    reason_display = display("get_reason_display")
    duration_minutes = serializers.FloatField(read_only=True)

    class Meta:
        model = MachineDowntime
        exclude = EXCLUDE
        read_only_fields = ["reported_by"]


# ─────────────────────────────────────────────────────────────
# Customers & sales
# ─────────────────────────────────────────────────────────────
class RouteSerializer(serializers.ModelSerializer):
    branch_name = display("branch.name")
    sales_rep_name = display("sales_rep.full_name")
    customer_count = serializers.IntegerField(source="customers.count", read_only=True)

    class Meta:
        model = Route
        exclude = EXCLUDE


class CustomerSerializer(serializers.ModelSerializer):
    customer_type_display = display("get_customer_type_display")
    branch_name = display("branch.name")
    route_name = display("route.name")
    sales_rep_name = display("sales_rep.full_name")
    parent_distributor_name = display("parent_distributor.business_name")
    price_list_name = display("price_list.name")
    available_credit = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)

    class Meta:
        model = Customer
        exclude = EXCLUDE
        read_only_fields = ["customer_code", "current_balance", "empties_balance"]


class SalesOrderItemSerializer(serializers.ModelSerializer):
    product_name = display("product.name")
    product_sku = display("product.sku")
    uom = display("product.uom.code")

    class Meta:
        model = SalesOrderItem
        exclude = EXCLUDE
        read_only_fields = ["order", "vat_amount", "line_total", "delivered_quantity"]
        extra_kwargs = {"unit_price": {"required": False}}


class SalesOrderSerializer(WritableItemsMixin, serializers.ModelSerializer):
    item_fk = "order"
    items = SalesOrderItemSerializer(many=True, required=False)
    customer_name = display("customer.business_name")
    customer_code = display("customer.customer_code")
    customer_phone = display("customer.phone")
    branch_name = display("branch.name")
    warehouse_name = display("warehouse.name")
    sales_rep_name = display("sales_rep.full_name")
    status_display = display("get_status_display")
    approved_by_name = display("approved_by.full_name")

    class Meta:
        model = SalesOrder
        exclude = EXCLUDE
        read_only_fields = ["order_number", "status", "subtotal", "discount_amount", "vat_amount", "total",
                            "cost_of_goods", "approved_by", "approved_at"]


class CustomerVisitSerializer(serializers.ModelSerializer):
    customer_name = display("customer.business_name")
    sales_rep_name = display("sales_rep.full_name")
    order_number = display("sales_order.order_number")
    outcome_display = display("get_outcome_display")

    class Meta:
        model = CustomerVisit
        exclude = EXCLUDE
        extra_kwargs = {"sales_rep": {"required": False}}


class SalesTargetSerializer(serializers.ModelSerializer):
    sales_rep_name = display("sales_rep.full_name")
    branch_name = display("branch.name")
    category_name = display("category.name")

    class Meta:
        model = SalesTarget
        exclude = EXCLUDE


# ─────────────────────────────────────────────────────────────
# Distribution & fleet
# ─────────────────────────────────────────────────────────────
class VehicleSerializer(serializers.ModelSerializer):
    branch_name = display("branch.name")
    status_display = display("get_status_display")
    vehicle_type_display = display("get_vehicle_type_display")

    class Meta:
        model = Vehicle
        exclude = EXCLUDE


class DriverProfileSerializer(serializers.ModelSerializer):
    name = display("user.full_name")
    phone = display("user.phone")
    branch_name = display("user.branch.name")

    class Meta:
        model = DriverProfile
        exclude = EXCLUDE


class DeliverySerializer(serializers.ModelSerializer):
    order_number = display("sales_order.order_number")
    customer_name = display("sales_order.customer.business_name")
    customer_phone = display("sales_order.customer.phone")
    customer_town = display("sales_order.customer.town")
    order_total = serializers.DecimalField(source="sales_order.total", max_digits=16, decimal_places=2, read_only=True)
    items = SalesOrderItemSerializer(source="sales_order.items", many=True, read_only=True)
    status_display = display("get_status_display")

    class Meta:
        model = Delivery
        exclude = EXCLUDE
        read_only_fields = ["trip", "sales_order", "status", "delivered_at"]


class DeliveryTripSerializer(serializers.ModelSerializer):
    deliveries = DeliverySerializer(many=True, read_only=True)
    order_ids = serializers.ListField(child=serializers.UUIDField(), write_only=True, required=False)
    vehicle_registration = display("vehicle.registration_number")
    driver_name = display("driver.full_name")
    route_name = display("route.name")
    branch_name = display("branch.name")
    loaded_from_name = display("loaded_from.name")
    status_display = display("get_status_display")
    distance_km = serializers.IntegerField(read_only=True)

    class Meta:
        model = DeliveryTrip
        exclude = EXCLUDE
        read_only_fields = ["trip_number", "status", "departed_at", "returned_at", "total_cases", "cash_collected",
                            "empties_collected", "created_by"]

    def validate_driver(self, value):
        if value.role != User.Role.DRIVER:
            raise serializers.ValidationError("Selected user is not a driver.")
        return value


class FuelLogSerializer(serializers.ModelSerializer):
    vehicle_registration = display("vehicle.registration_number")
    driver_name = display("driver.full_name")
    trip_number = display("trip.trip_number")

    class Meta:
        model = FuelLog
        exclude = EXCLUDE


class VehicleMaintenanceSerializer(serializers.ModelSerializer):
    vehicle_registration = display("vehicle.registration_number")
    maintenance_type_display = display("get_maintenance_type_display")

    class Meta:
        model = VehicleMaintenance
        exclude = EXCLUDE


# ─────────────────────────────────────────────────────────────
# Finance
# ─────────────────────────────────────────────────────────────
class AccountSerializer(serializers.ModelSerializer):
    parent_name = display("parent.name")
    account_type_display = display("get_account_type_display")

    class Meta:
        model = Account
        exclude = EXCLUDE
        read_only_fields = ["is_system"]


class JournalLineSerializer(serializers.ModelSerializer):
    account_code = display("account.code")
    account_name = display("account.name")

    class Meta:
        model = JournalLine
        exclude = EXCLUDE
        read_only_fields = ["entry"]

    def validate(self, attrs):
        if attrs.get("debit", 0) and attrs.get("credit", 0):
            raise serializers.ValidationError("A line cannot have both a debit and a credit.")
        return attrs


class JournalEntrySerializer(WritableItemsMixin, serializers.ModelSerializer):
    item_fk = "entry"
    items = JournalLineSerializer(many=True, required=False)
    branch_name = display("branch.name")
    created_by_name = display("created_by.full_name")
    total_debit = serializers.SerializerMethodField()

    class Meta:
        model = JournalEntry
        exclude = EXCLUDE
        read_only_fields = ["entry_number", "status", "is_automatic", "created_by", "posted_at"]

    def get_total_debit(self, obj):
        return sum(l.debit for l in obj.items.all())

    def update(self, instance, validated_data):
        if instance.status != JournalEntry.Status.DRAFT:
            raise serializers.ValidationError("Posted entries cannot be edited.")
        return super().update(instance, validated_data)


class InvoiceSerializer(serializers.ModelSerializer):
    customer_name = display("customer.business_name")
    customer_code = display("customer.customer_code")
    customer_kra_pin = display("customer.kra_pin")
    order_number = display("sales_order.order_number")
    branch_name = display("branch.name")
    status_display = display("get_status_display")
    balance = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)
    is_overdue = serializers.BooleanField(read_only=True)
    items = SalesOrderItemSerializer(source="sales_order.items", many=True, read_only=True)

    class Meta:
        model = Invoice
        exclude = EXCLUDE
        read_only_fields = ["invoice_number", "customer", "sales_order", "branch", "subtotal", "discount_amount",
                            "vat_amount", "total", "amount_paid", "status"]


class PaymentSerializer(serializers.ModelSerializer):
    customer_name = display("customer.business_name")
    invoice_number = display("invoice.invoice_number")
    branch_name = display("branch.name")
    method_display = display("get_method_display")
    received_by_name = display("received_by.full_name")

    class Meta:
        model = Payment
        exclude = EXCLUDE
        read_only_fields = ["receipt_number", "status", "allocations", "received_by"]


class MpesaTransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = MpesaTransaction
        exclude = EXCLUDE + ("raw_callback",)


class StkPushSerializer(serializers.Serializer):
    customer = serializers.PrimaryKeyRelatedField(queryset=Customer.objects.all())
    invoice = serializers.PrimaryKeyRelatedField(queryset=Invoice.objects.all(), required=False, allow_null=True)
    phone = serializers.CharField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=1)


class SupplierBillSerializer(serializers.ModelSerializer):
    supplier_name = display("supplier.name")
    po_number = display("purchase_order.po_number")
    grn_number = display("grn.grn_number")
    balance = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)

    class Meta:
        model = SupplierBill
        exclude = EXCLUDE
        read_only_fields = ["bill_number", "amount_paid", "status", "total"]

    def validate(self, attrs):
        if attrs.get("due_date") and attrs.get("bill_date") and attrs["due_date"] < attrs["bill_date"]:
            raise serializers.ValidationError({"due_date": "Due date cannot be before the bill date."})
        return attrs


class SupplierPaymentSerializer(serializers.ModelSerializer):
    supplier_name = display("supplier.name")
    bill_number = display("bill.bill_number")
    paid_by_name = display("paid_by.full_name")

    class Meta:
        model = SupplierPayment
        exclude = EXCLUDE
        read_only_fields = ["payment_number", "paid_by"]


class ExpenseCategorySerializer(serializers.ModelSerializer):
    account_name = display("account.name")

    class Meta:
        model = ExpenseCategory
        exclude = EXCLUDE


class ExpenseSerializer(serializers.ModelSerializer):
    category_name = display("category.name")
    branch_name = display("branch.name")
    status_display = display("get_status_display")
    recorded_by_name = display("recorded_by.full_name")
    approved_by_name = display("approved_by.full_name")

    class Meta:
        model = Expense
        exclude = EXCLUDE
        read_only_fields = ["expense_number", "status", "recorded_by", "approved_by", "approved_at"]

    def validate(self, attrs):
        if attrs.get("vat_amount", 0) > attrs.get("amount", 0):
            raise serializers.ValidationError("VAT cannot exceed the expense amount.")
        return attrs
