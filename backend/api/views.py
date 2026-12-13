"""
KiwandaOne ERP — views
Role rules: ADMIN can do everything. GENERAL_MANAGER can read everything and run approvals.
Other roles get write access per module (`allowed_roles`), extra read access (`read_roles`),
and per-action overrides (`action_roles`). Non-admin users are scoped to their branch;
sales reps and drivers are further scoped to their own records.
"""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import SAFE_METHODS, AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from . import serializers as s
from .models import (
    Account, AuditLog, BillOfMaterials, Branch, Customer, CustomerVisit, Delivery, DeliveryTrip, DriverProfile,
    Expense, ExpenseCategory, FuelLog, GoodsReceivedNote, Invoice, JournalEntry, MachineDowntime,
    MpesaTransaction, Notification, Payment, PriceList, Product, ProductCategory, ProductionLine,
    ProductionOrder, ProductionPlan, PurchaseOrder, QualityCheck, Route, SalesOrder, SalesTarget,
    StockAdjustment, StockBatch, StockMovement, StockTransfer, Supplier, SupplierBill, SupplierPayment,
    UnitOfMeasure, User, Vehicle, VehicleMaintenance, Warehouse,
)
from .services import (
    AccountingService, DistributionService, ExpenseService, MpesaService, PaymentService, ProductionService,
    PurchaseService, ReportService, SalesService, ServiceError, StockService, audit,
)

R = User.Role
MANAGERS = [R.GENERAL_MANAGER, R.PRODUCTION_MANAGER, R.WAREHOUSE_MANAGER, R.PROCUREMENT_OFFICER,
            R.SALES_MANAGER, R.DISTRIBUTION_MANAGER, R.ACCOUNTANT, R.QUALITY_OFFICER]
EVERYONE = [r for r in R.values]


# ─────────────────────────────────────────────────────────────
# Permissions & base classes
# ─────────────────────────────────────────────────────────────
class RolePermission(BasePermission):
    message = "Your role does not have access to this action."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_admin:
            return True
        act = getattr(view, "action", None)
        action_roles = getattr(view, "action_roles", {})
        if act in action_roles:
            return user.role in action_roles[act]
        allowed = getattr(view, "allowed_roles", None)
        if allowed is None:
            return True
        if request.method in SAFE_METHODS:
            return user.role in set(allowed) | set(getattr(view, "read_roles", [])) | {R.GENERAL_MANAGER}
        return user.role in allowed


def sees_all_branches(user):
    return user.is_admin or user.role == R.GENERAL_MANAGER


class ScopedMixin:
    permission_classes = [IsAuthenticated, RolePermission]
    branch_field = None          # e.g. "branch" or "warehouse__branch"
    owner_field = None           # e.g. "sales_rep"
    owner_roles = ()
    allowed_roles = []
    read_roles = []
    action_roles = {}

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if self.branch_field:
            requested = self.request.query_params.get("branch")
            if sees_all_branches(user):
                if requested:
                    qs = qs.filter(**{self.branch_field: requested})
            elif user.branch_id:
                qs = qs.filter(**{self.branch_field: user.branch_id})
        if self.owner_field and user.role in self.owner_roles:
            qs = qs.filter(**{self.owner_field: user})
        return qs

    def handle_exception(self, exc):
        if isinstance(exc, ServiceError):
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return super().handle_exception(exc)

    def respond(self, obj, serializer_class=None, code=status.HTTP_200_OK):
        cls = serializer_class or self.get_serializer_class()
        return Response(cls(obj, context=self.get_serializer_context()).data, status=code)


class BaseModelViewSet(ScopedMixin, viewsets.ModelViewSet):
    editable_statuses = None     # e.g. ["DRAFT"] — blocks edits/deletes once a document moves on

    def create_kwargs(self):
        return {}

    def perform_create(self, serializer):
        obj = serializer.save(**self.create_kwargs())
        audit(self.request.user, "CREATE", obj, request=self.request)

    def _check_editable(self, instance):
        if self.editable_statuses and getattr(instance, "status", None) not in self.editable_statuses:
            raise ServiceError(f"This record is {instance.get_status_display().lower()} and can no longer be changed.")

    def perform_update(self, serializer):
        self._check_editable(serializer.instance)
        obj = serializer.save()
        audit(self.request.user, "UPDATE", obj, changes=self.request.data if isinstance(self.request.data, dict) else {},
              request=self.request)

    def perform_destroy(self, instance):
        self._check_editable(instance)
        instance.soft_delete()
        audit(self.request.user, "DELETE", instance, request=self.request)


class BaseReadOnlyViewSet(ScopedMixin, viewsets.ReadOnlyModelViewSet):
    pass


def report_range(request):
    end = parse_date(request.query_params.get("end") or "") or timezone.localdate()
    start = parse_date(request.query_params.get("start") or "") or end.replace(day=1)
    if start > end:
        raise ServiceError("Start date must be before end date.")
    return start, end


def report_branch(request):
    user = request.user
    if sees_all_branches(user):
        bid = request.query_params.get("branch")
        return Branch.objects.filter(pk=bid).first() if bid else None
    return user.branch


# ─────────────────────────────────────────────────────────────
# Auth
# ─────────────────────────────────────────────────────────────
class LoginView(TokenObtainPairView):
    serializer_class = s.LoginSerializer


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(s.UserSerializer(request.user).data)

    def patch(self, request):
        allowed = {k: v for k, v in request.data.items() if k in ("first_name", "last_name", "email", "phone")}
        ser = s.UserSerializer(request.user, data=allowed, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        return Response(ser.data)


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        ser = s.ChangePasswordSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        if not request.user.check_password(ser.validated_data["old_password"]):
            return Response({"old_password": ["Current password is incorrect."]}, status=400)
        request.user.set_password(ser.validated_data["new_password"])
        request.user.save(update_fields=["password"])
        return Response({"detail": "Password changed."})


# ─────────────────────────────────────────────────────────────
# Administration
# ─────────────────────────────────────────────────────────────
class UserViewSet(ScopedMixin, viewsets.ModelViewSet):
    queryset = User.objects.select_related("branch").all()
    serializer_class = s.UserSerializer
    allowed_roles = []                       # admin only for writes
    read_roles = MANAGERS
    branch_field = "branch"
    filterset_fields = ["role", "branch", "is_active"]
    search_fields = ["username", "first_name", "last_name", "email", "phone", "employee_no"]
    ordering_fields = ["first_name", "date_joined", "role"]

    def perform_destroy(self, instance):
        if instance == self.request.user:
            raise ServiceError("You cannot deactivate your own account.")
        instance.is_active = False
        instance.save(update_fields=["is_active"])
        audit(self.request.user, "DEACTIVATE", instance, request=self.request)

    @action(detail=True, methods=["post"])
    def reset_password(self, request, pk=None):
        user = self.get_object()
        password = request.data.get("password")
        if not password or len(password) < 8:
            raise ServiceError("Provide a new password of at least 8 characters.")
        user.set_password(password)
        user.save(update_fields=["password"])
        audit(request.user, "RESET_PASSWORD", user, request=request)
        return Response({"detail": f"Password reset for {user.full_name}."})

    @action(detail=False, methods=["get"])
    def roles(self, request):
        return Response([{"value": v, "label": l} for v, l in R.choices])


class BranchViewSet(BaseModelViewSet):
    queryset = Branch.objects.all()
    serializer_class = s.BranchSerializer
    allowed_roles = []
    read_roles = EVERYONE
    filterset_fields = ["branch_type", "is_active", "county"]
    search_fields = ["name", "code", "town", "county"]


class AuditLogViewSet(BaseReadOnlyViewSet):
    queryset = AuditLog.objects.select_related("user").all()
    serializer_class = s.AuditLogSerializer
    allowed_roles = []
    filterset_fields = ["action", "model_name", "user"]
    search_fields = ["object_repr", "model_name", "object_id"]


class NotificationViewSet(mixins.ListModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = s.NotificationSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ["is_read", "category"]

    def get_queryset(self):
        return Notification.objects.filter(user=self.request.user)

    def perform_destroy(self, instance):
        instance.soft_delete()

    @action(detail=True, methods=["post"])
    def mark_read(self, request, pk=None):
        n = self.get_object()
        n.is_read = True
        n.save(update_fields=["is_read", "updated_at"])
        return Response({"detail": "ok"})

    @action(detail=False, methods=["post"])
    def mark_all_read(self, request):
        count = self.get_queryset().filter(is_read=False).update(is_read=True)
        return Response({"updated": count})

    @action(detail=False, methods=["get"])
    def unread_count(self, request):
        return Response({"count": self.get_queryset().filter(is_read=False).count()})


# ─────────────────────────────────────────────────────────────
# Catalog
# ─────────────────────────────────────────────────────────────
CATALOG_WRITE = [R.PRODUCTION_MANAGER, R.WAREHOUSE_MANAGER, R.PROCUREMENT_OFFICER]


class UnitOfMeasureViewSet(BaseModelViewSet):
    queryset = UnitOfMeasure.objects.all()
    serializer_class = s.UnitOfMeasureSerializer
    allowed_roles = CATALOG_WRITE
    read_roles = EVERYONE
    search_fields = ["name", "code"]


class ProductCategoryViewSet(BaseModelViewSet):
    queryset = ProductCategory.objects.select_related("parent").all()
    serializer_class = s.ProductCategorySerializer
    allowed_roles = CATALOG_WRITE + [R.SALES_MANAGER]
    read_roles = EVERYONE
    filterset_fields = ["parent"]
    search_fields = ["name", "code"]


class ProductViewSet(BaseModelViewSet):
    queryset = Product.objects.select_related("category", "uom").all()
    serializer_class = s.ProductSerializer
    allowed_roles = CATALOG_WRITE
    read_roles = EVERYONE
    action_roles = {"update_price": [R.SALES_MANAGER, R.ACCOUNTANT]}
    filterset_fields = ["product_type", "category", "is_active", "is_returnable"]
    search_fields = ["sku", "name", "barcode", "pack_size"]
    ordering_fields = ["name", "sku", "selling_price", "standard_cost"]

    @action(detail=True, methods=["get"])
    def stock(self, request, pk=None):
        product = self.get_object()
        batches = StockBatch.objects.filter(product=product, quantity__gt=0).select_related("warehouse", "warehouse__branch")
        if not sees_all_branches(request.user) and request.user.branch_id:
            batches = batches.filter(warehouse__branch_id=request.user.branch_id)
        return Response({
            "on_hand": StockService.on_hand(product, branch=None if sees_all_branches(request.user) else request.user.branch),
            "batches": s.StockBatchSerializer(batches, many=True).data,
        })

    @action(detail=True, methods=["post"])
    def update_price(self, request, pk=None):
        product = self.get_object()
        old = str(product.selling_price)
        product.selling_price = request.data.get("selling_price", product.selling_price)
        product.save(update_fields=["selling_price", "updated_at"])
        audit(request.user, "PRICE_CHANGE", product, changes={"from": old, "to": str(product.selling_price)}, request=request)
        return self.respond(product)

    @action(detail=False, methods=["get"])
    def price_for(self, request):
        customer = Customer.objects.filter(pk=request.query_params.get("customer")).first()
        product = Product.objects.filter(pk=request.query_params.get("product")).first()
        if not customer or not product:
            raise ServiceError("Provide valid customer and product.")
        qty = request.query_params.get("quantity") or 1
        return Response({"price": SalesService.price_for(customer, product, qty)})


class PriceListViewSet(BaseModelViewSet):
    queryset = PriceList.objects.prefetch_related("items__product").all()
    serializer_class = s.PriceListSerializer
    allowed_roles = [R.SALES_MANAGER, R.ACCOUNTANT]
    read_roles = [R.SALES_REP]
    filterset_fields = ["is_active", "is_default", "customer_type"]
    search_fields = ["name", "code"]


# ─────────────────────────────────────────────────────────────
# Procurement
# ─────────────────────────────────────────────────────────────
PROCUREMENT = [R.PROCUREMENT_OFFICER]


class SupplierViewSet(BaseModelViewSet):
    queryset = Supplier.objects.all()
    serializer_class = s.SupplierSerializer
    allowed_roles = PROCUREMENT
    read_roles = [R.WAREHOUSE_MANAGER, R.ACCOUNTANT, R.PRODUCTION_MANAGER]
    filterset_fields = ["is_active"]
    search_fields = ["name", "code", "kra_pin", "phone", "contact_person"]

    @action(detail=True, methods=["get"])
    def statement(self, request, pk=None):
        supplier = self.get_object()
        bills = s.SupplierBillSerializer(supplier.bills.all()[:100], many=True).data
        payments = s.SupplierPaymentSerializer(supplier.payments.all()[:100], many=True).data
        return Response({"supplier": self.get_serializer(supplier).data, "bills": bills, "payments": payments})


class PurchaseOrderViewSet(BaseModelViewSet):
    queryset = PurchaseOrder.objects.select_related("supplier", "branch", "warehouse", "created_by", "approved_by") \
        .prefetch_related("items__product__uom").all()
    serializer_class = s.PurchaseOrderSerializer
    allowed_roles = PROCUREMENT
    read_roles = [R.WAREHOUSE_MANAGER, R.ACCOUNTANT, R.PRODUCTION_MANAGER]
    action_roles = {"approve": [R.GENERAL_MANAGER, R.ACCOUNTANT], "cancel": PROCUREMENT + [R.GENERAL_MANAGER]}
    branch_field = "branch"
    editable_statuses = ["DRAFT"]
    filterset_fields = ["status", "supplier", "branch", "warehouse"]
    search_fields = ["po_number", "supplier__name"]
    ordering_fields = ["order_date", "total", "created_at"]

    def create_kwargs(self):
        return {"created_by": self.request.user}

    def perform_create(self, serializer):
        super().perform_create(serializer)
        PurchaseService.calculate_totals(serializer.instance)

    def perform_update(self, serializer):
        super().perform_update(serializer)
        PurchaseService.calculate_totals(serializer.instance)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        po = PurchaseService.approve(self.get_object(), request.user)
        audit(request.user, "APPROVE", po, request=request)
        return self.respond(po)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self.respond(PurchaseService.cancel(self.get_object()))


class GoodsReceivedNoteViewSet(BaseModelViewSet):
    queryset = GoodsReceivedNote.objects.select_related("supplier", "warehouse", "purchase_order", "received_by") \
        .prefetch_related("items__product").all()
    serializer_class = s.GoodsReceivedNoteSerializer
    allowed_roles = [R.WAREHOUSE_MANAGER, R.PROCUREMENT_OFFICER]
    read_roles = [R.ACCOUNTANT, R.QUALITY_OFFICER]
    branch_field = "warehouse__branch"
    editable_statuses = ["DRAFT"]
    filterset_fields = ["status", "supplier", "warehouse", "purchase_order"]
    search_fields = ["grn_number", "supplier__name", "supplier_delivery_note", "supplier_invoice_no"]

    @action(detail=True, methods=["post"], url_path="post")
    def post_grn(self, request, pk=None):
        grn = PurchaseService.post_grn(self.get_object(), request.user)
        audit(request.user, "POST", grn, request=request)
        return self.respond(grn)


# ─────────────────────────────────────────────────────────────
# Inventory
# ─────────────────────────────────────────────────────────────
STORES = [R.WAREHOUSE_MANAGER]


class WarehouseViewSet(BaseModelViewSet):
    queryset = Warehouse.objects.select_related("branch", "manager").all()
    serializer_class = s.WarehouseSerializer
    allowed_roles = []
    read_roles = EVERYONE
    branch_field = "branch"
    filterset_fields = ["branch", "warehouse_type", "is_active"]
    search_fields = ["name", "code"]


class StockBatchViewSet(BaseReadOnlyViewSet):
    queryset = StockBatch.objects.select_related("product", "product__uom", "warehouse", "warehouse__branch").all()
    serializer_class = s.StockBatchSerializer
    allowed_roles = STORES + [R.QUALITY_OFFICER]
    read_roles = [R.PRODUCTION_MANAGER, R.SALES_MANAGER, R.DISTRIBUTION_MANAGER, R.ACCOUNTANT, R.PROCUREMENT_OFFICER]
    action_roles = {"quarantine": [R.QUALITY_OFFICER, R.WAREHOUSE_MANAGER], "release": [R.QUALITY_OFFICER]}
    branch_field = "warehouse__branch"
    filterset_fields = ["product", "warehouse", "status", "source", "product__product_type"]
    search_fields = ["batch_no", "product__name", "product__sku"]
    ordering_fields = ["expiry_date", "quantity", "created_at"]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get("in_stock") == "true":
            qs = qs.filter(quantity__gt=0)
        return qs

    @action(detail=False, methods=["get"])
    def expiring(self, request):
        days = int(request.query_params.get("days", 30))
        t = timezone.localdate()
        qs = self.get_queryset().filter(status="AVAILABLE", quantity__gt=0, expiry_date__range=(t, t + timedelta(days=days)))
        return Response(self.get_serializer(qs.order_by("expiry_date"), many=True).data)

    @action(detail=True, methods=["post"])
    def quarantine(self, request, pk=None):
        batch = self.get_object()
        batch.status = StockBatch.Status.QUARANTINE
        batch.save(update_fields=["status", "updated_at"])
        audit(request.user, "QUARANTINE", batch, changes={"reason": request.data.get("reason", "")}, request=request)
        return self.respond(batch)

    @action(detail=True, methods=["post"])
    def release(self, request, pk=None):
        batch = self.get_object()
        if batch.status != StockBatch.Status.QUARANTINE:
            raise ServiceError("Only quarantined batches can be released.")
        batch.status = StockBatch.Status.AVAILABLE
        batch.save(update_fields=["status", "updated_at"])
        audit(request.user, "RELEASE", batch, request=request)
        return self.respond(batch)

    @action(detail=False, methods=["post"])
    def mark_expired(self, request):
        return Response({"expired": StockService.mark_expired()})


class StockMovementViewSet(BaseReadOnlyViewSet):
    queryset = StockMovement.objects.select_related("product", "warehouse", "batch", "performed_by").all()
    serializer_class = s.StockMovementSerializer
    allowed_roles = STORES
    read_roles = [R.PRODUCTION_MANAGER, R.ACCOUNTANT, R.PROCUREMENT_OFFICER]
    branch_field = "warehouse__branch"
    filterset_fields = ["product", "warehouse", "movement_type", "reference_type"]
    search_fields = ["reference_no", "product__name", "product__sku", "batch__batch_no"]
    ordering_fields = ["created_at"]


class StockTransferViewSet(BaseModelViewSet):
    queryset = StockTransfer.objects.select_related("from_warehouse", "to_warehouse", "vehicle", "requested_by") \
        .prefetch_related("items__product").all()
    serializer_class = s.StockTransferSerializer
    allowed_roles = STORES
    read_roles = [R.DISTRIBUTION_MANAGER, R.PRODUCTION_MANAGER]
    editable_statuses = ["DRAFT"]
    filterset_fields = ["status", "from_warehouse", "to_warehouse"]
    search_fields = ["transfer_number"]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if not sees_all_branches(user) and user.branch_id:
            qs = qs.filter(Q(from_warehouse__branch_id=user.branch_id) | Q(to_warehouse__branch_id=user.branch_id))
        return qs

    def create_kwargs(self):
        return {"requested_by": self.request.user}

    @action(detail=True, methods=["post"], url_path="dispatch")
    def dispatch_transfer(self, request, pk=None):
        return self.respond(StockService.dispatch_transfer(self.get_object(), request.user))

    @action(detail=True, methods=["post"])
    def receive(self, request, pk=None):
        return self.respond(StockService.receive_transfer(self.get_object(), request.user, request.data.get("received")))

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        transfer = self.get_object()
        if transfer.status != StockTransfer.Status.DRAFT:
            raise ServiceError("Only draft transfers can be cancelled.")
        transfer.status = StockTransfer.Status.CANCELLED
        transfer.save(update_fields=["status", "updated_at"])
        return self.respond(transfer)


class StockAdjustmentViewSet(BaseModelViewSet):
    queryset = StockAdjustment.objects.select_related("product", "warehouse", "batch", "requested_by", "approved_by").all()
    serializer_class = s.StockAdjustmentSerializer
    allowed_roles = STORES
    read_roles = [R.ACCOUNTANT]
    action_roles = {"approve": [R.GENERAL_MANAGER, R.ACCOUNTANT], "reject": [R.GENERAL_MANAGER, R.ACCOUNTANT]}
    branch_field = "warehouse__branch"
    editable_statuses = ["PENDING"]
    filterset_fields = ["status", "reason", "warehouse", "product"]
    search_fields = ["adjustment_number", "product__name"]

    def create_kwargs(self):
        return {"requested_by": self.request.user}

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        adj = StockService.approve_adjustment(self.get_object(), request.user)
        audit(request.user, "APPROVE", adj, request=request)
        return self.respond(adj)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        adj = self.get_object()
        self._check_editable(adj)
        adj.status, adj.approved_by, adj.approved_at = StockAdjustment.Status.REJECTED, request.user, timezone.now()
        adj.save()
        return self.respond(adj)


class InventoryLevelsView(APIView):
    permission_classes = [IsAuthenticated, RolePermission]
    allowed_roles = STORES
    read_roles = [R.PRODUCTION_MANAGER, R.PROCUREMENT_OFFICER, R.SALES_MANAGER, R.SALES_REP, R.DISTRIBUTION_MANAGER, R.ACCOUNTANT]

    def get(self, request):
        p = request.query_params
        warehouse = Warehouse.objects.filter(pk=p.get("warehouse")).first() if p.get("warehouse") else None
        return Response(ReportService.stock_levels(branch=report_branch(request), warehouse=warehouse,
                                                   product_type=p.get("product_type"), low_only=p.get("low_only") == "true"))


# ─────────────────────────────────────────────────────────────
# Production
# ─────────────────────────────────────────────────────────────
PRODUCTION = [R.PRODUCTION_MANAGER]


class ProductionLineViewSet(BaseModelViewSet):
    queryset = ProductionLine.objects.select_related("branch", "supervisor").all()
    serializer_class = s.ProductionLineSerializer
    allowed_roles = PRODUCTION
    read_roles = [R.QUALITY_OFFICER, R.WAREHOUSE_MANAGER]
    branch_field = "branch"
    filterset_fields = ["branch", "line_type", "status"]
    search_fields = ["name", "code"]


class BillOfMaterialsViewSet(BaseModelViewSet):
    queryset = BillOfMaterials.objects.select_related("product").prefetch_related("items__component__uom").all()
    serializer_class = s.BillOfMaterialsSerializer
    allowed_roles = PRODUCTION
    read_roles = [R.QUALITY_OFFICER, R.WAREHOUSE_MANAGER, R.PROCUREMENT_OFFICER, R.ACCOUNTANT]
    filterset_fields = ["product", "is_active"]
    search_fields = ["code", "product__name", "product__sku"]

    @action(detail=True, methods=["get"])
    def requirements(self, request, pk=None):
        bom = self.get_object()
        warehouse = Warehouse.objects.filter(pk=request.query_params.get("warehouse")).first()
        quantity = request.query_params.get("quantity") or bom.output_quantity
        return Response(ProductionService.requirements(bom, quantity, warehouse))


class ProductionPlanViewSet(BaseModelViewSet):
    queryset = ProductionPlan.objects.select_related("branch", "created_by", "approved_by") \
        .prefetch_related("items__product", "items__production_line").all()
    serializer_class = s.ProductionPlanSerializer
    allowed_roles = PRODUCTION
    read_roles = [R.WAREHOUSE_MANAGER, R.PROCUREMENT_OFFICER, R.SALES_MANAGER, R.QUALITY_OFFICER]
    action_roles = {"approve": [R.GENERAL_MANAGER]}
    branch_field = "branch"
    editable_statuses = ["DRAFT"]
    filterset_fields = ["status", "branch"]
    search_fields = ["plan_number", "name"]

    def create_kwargs(self):
        return {"created_by": self.request.user}

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        plan = ProductionService.approve_plan(self.get_object(), request.user)
        audit(request.user, "APPROVE", plan, request=request)
        return self.respond(plan)

    @action(detail=True, methods=["post"])
    def generate_orders(self, request, pk=None):
        source = Warehouse.objects.filter(pk=request.data.get("source_warehouse")).first()
        output = Warehouse.objects.filter(pk=request.data.get("output_warehouse")).first()
        if not source or not output:
            raise ServiceError("Choose the raw-material and finished-goods warehouses.")
        orders = ProductionService.generate_orders(self.get_object(), request.user, source, output)
        return Response(s.ProductionOrderSerializer(orders, many=True).data, status=201)


class ProductionOrderViewSet(BaseModelViewSet):
    queryset = ProductionOrder.objects.select_related(
        "product", "bom", "production_line", "branch", "plan", "source_warehouse", "output_warehouse", "supervisor"
    ).prefetch_related("consumptions__product", "consumptions__batch").all()
    serializer_class = s.ProductionOrderSerializer
    allowed_roles = PRODUCTION
    read_roles = [R.QUALITY_OFFICER, R.WAREHOUSE_MANAGER, R.ACCOUNTANT]
    branch_field = "branch"
    editable_statuses = ["DRAFT"]
    filterset_fields = ["status", "branch", "product", "production_line", "plan", "priority"]
    search_fields = ["order_number", "product__name", "batch_no"]
    ordering_fields = ["scheduled_start", "created_at", "priority"]

    def create_kwargs(self):
        return {"created_by": self.request.user}

    @action(detail=True, methods=["get"])
    def check_materials(self, request, pk=None):
        return Response(ProductionService.check_materials(self.get_object()))

    @action(detail=True, methods=["post"])
    def release(self, request, pk=None):
        return self.respond(ProductionService.release(self.get_object(), request.user))

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        return self.respond(ProductionService.start(self.get_object(), request.user))

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        d = request.data
        order = ProductionService.complete(
            self.get_object(), request.user, produced=d.get("produced_quantity", 0), rejected=d.get("rejected_quantity", 0),
            batch_no=d.get("batch_no") or None, expiry_date=parse_date(d.get("expiry_date") or "") if d.get("expiry_date") else None,
        )
        audit(request.user, "COMPLETE", order, request=request)
        return self.respond(order)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self.respond(ProductionService.cancel(self.get_object()))


class QualityCheckViewSet(BaseModelViewSet):
    queryset = QualityCheck.objects.select_related("production_order", "batch", "batch__product", "checked_by").all()
    serializer_class = s.QualityCheckSerializer
    allowed_roles = [R.QUALITY_OFFICER]
    read_roles = [R.PRODUCTION_MANAGER, R.WAREHOUSE_MANAGER]
    filterset_fields = ["check_type", "result", "production_order", "batch"]
    search_fields = ["batch__batch_no", "production_order__order_number"]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if not sees_all_branches(user) and user.branch_id:
            qs = qs.filter(Q(production_order__branch_id=user.branch_id) | Q(batch__warehouse__branch_id=user.branch_id))
        return qs

    def perform_create(self, serializer):
        check = serializer.save(checked_by=self.request.user)
        ProductionService.apply_quality_result(check)

    def perform_update(self, serializer):
        check = serializer.save(checked_by=self.request.user, checked_at=timezone.now())
        ProductionService.apply_quality_result(check)
        audit(self.request.user, "QC_RESULT", check, changes={"result": check.result}, request=self.request)


class MachineDowntimeViewSet(BaseModelViewSet):
    queryset = MachineDowntime.objects.select_related("production_line", "production_order").all()
    serializer_class = s.MachineDowntimeSerializer
    allowed_roles = PRODUCTION + [R.QUALITY_OFFICER]
    branch_field = "production_line__branch"
    filterset_fields = ["production_line", "reason", "production_order"]

    def create_kwargs(self):
        return {"reported_by": self.request.user}

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        dt = self.get_object()
        dt.end_time = timezone.now()
        dt.save(update_fields=["end_time", "updated_at"])
        return self.respond(dt)


# ─────────────────────────────────────────────────────────────
# Customers & sales
# ─────────────────────────────────────────────────────────────
SALES = [R.SALES_MANAGER]


class RouteViewSet(BaseModelViewSet):
    queryset = Route.objects.select_related("branch", "sales_rep").all()
    serializer_class = s.RouteSerializer
    allowed_roles = SALES + [R.DISTRIBUTION_MANAGER]
    read_roles = [R.SALES_REP, R.DRIVER]
    branch_field = "branch"
    filterset_fields = ["branch", "sales_rep", "is_active"]
    search_fields = ["name", "code"]


class CustomerViewSet(BaseModelViewSet):
    queryset = Customer.objects.select_related("branch", "route", "sales_rep", "parent_distributor", "price_list").all()
    serializer_class = s.CustomerSerializer
    allowed_roles = SALES + [R.SALES_REP]
    read_roles = [R.ACCOUNTANT, R.DISTRIBUTION_MANAGER, R.DRIVER]
    action_roles = {"update_credit": [R.SALES_MANAGER, R.ACCOUNTANT, R.GENERAL_MANAGER]}
    branch_field = "branch"
    owner_field = "sales_rep"
    owner_roles = [R.SALES_REP]
    filterset_fields = ["customer_type", "branch", "route", "sales_rep", "is_active", "county", "parent_distributor"]
    search_fields = ["customer_code", "business_name", "phone", "contact_person", "kra_pin", "town"]
    ordering_fields = ["business_name", "current_balance", "created_at"]

    def create_kwargs(self):
        user = self.request.user
        return {"sales_rep": user} if user.role == R.SALES_REP else {}

    def perform_update(self, serializer):
        if self.request.user.role == R.SALES_REP:
            for f in ("credit_limit", "payment_terms_days", "price_list"):
                serializer.validated_data.pop(f, None)
        super().perform_update(serializer)

    @action(detail=True, methods=["post"])
    def update_credit(self, request, pk=None):
        c = self.get_object()
        old = {"credit_limit": str(c.credit_limit), "payment_terms_days": c.payment_terms_days}
        c.credit_limit = request.data.get("credit_limit", c.credit_limit)
        c.payment_terms_days = request.data.get("payment_terms_days", c.payment_terms_days)
        c.save(update_fields=["credit_limit", "payment_terms_days", "updated_at"])
        audit(request.user, "CREDIT_CHANGE", c, changes={"from": old, "to": request.data}, request=request)
        return self.respond(c)

    @action(detail=True, methods=["get"])
    def statement(self, request, pk=None):
        c = self.get_object()
        start, end = report_range(request) if request.query_params.get("start") else (None, None)
        invoices, payments = c.invoices.exclude(status="VOID"), c.payments.filter(status="CONFIRMED")
        if start:
            invoices = invoices.filter(issue_date__range=(start, end))
            payments = payments.filter(payment_date__range=(start, end))
        entries = [{"date": i.issue_date, "type": "INVOICE", "reference": i.invoice_number, "debit": i.total, "credit": 0} for i in invoices] + \
                  [{"date": p.payment_date, "type": "PAYMENT", "reference": p.receipt_number, "debit": 0, "credit": p.amount} for p in payments]
        entries.sort(key=lambda e: e["date"])
        running = 0
        for e in entries:
            running += e["debit"] - e["credit"]
            e["balance"] = running
        return Response({"customer": self.get_serializer(c).data, "entries": entries,
                         "credit_exposure": SalesService.credit_exposure(c)})


class SalesOrderViewSet(BaseModelViewSet):
    queryset = SalesOrder.objects.select_related("customer", "branch", "warehouse", "sales_rep", "approved_by") \
        .prefetch_related("items__product__uom").all()
    serializer_class = s.SalesOrderSerializer
    allowed_roles = SALES + [R.SALES_REP]
    read_roles = [R.DISTRIBUTION_MANAGER, R.WAREHOUSE_MANAGER, R.ACCOUNTANT]
    action_roles = {"approve": SALES + [R.GENERAL_MANAGER], "cancel": SALES + [R.SALES_REP, R.GENERAL_MANAGER]}
    branch_field = "branch"
    owner_field = "sales_rep"
    owner_roles = [R.SALES_REP]
    editable_statuses = ["DRAFT", "SUBMITTED"]
    filterset_fields = ["status", "customer", "branch", "sales_rep", "warehouse", "source", "order_date"]
    search_fields = ["order_number", "customer__business_name", "customer__customer_code"]
    ordering_fields = ["order_date", "total", "created_at"]

    def create_kwargs(self):
        user = self.request.user
        return {"sales_rep": user, "source": SalesOrder.Source.REP} if user.role == R.SALES_REP else {}

    def perform_create(self, serializer):
        super().perform_create(serializer)
        SalesService.calculate_totals(serializer.instance)

    def perform_update(self, serializer):
        super().perform_update(serializer)
        SalesService.calculate_totals(serializer.instance)

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        return self.respond(SalesService.submit(self.get_object(), request.user))

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        order = SalesService.approve(self.get_object(), request.user, override_credit=bool(request.data.get("override_credit")))
        audit(request.user, "APPROVE", order, request=request)
        return self.respond(order)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self.respond(SalesService.cancel(self.get_object()))

    @action(detail=False, methods=["get"])
    def ready_for_dispatch(self, request):
        qs = self.get_queryset().filter(status=SalesOrder.Status.APPROVED).exclude(deliveries__status="PENDING")
        return Response(self.get_serializer(qs, many=True).data)


class CustomerVisitViewSet(BaseModelViewSet):
    queryset = CustomerVisit.objects.select_related("customer", "sales_rep", "sales_order").all()
    serializer_class = s.CustomerVisitSerializer
    allowed_roles = SALES + [R.SALES_REP]
    branch_field = "customer__branch"
    owner_field = "sales_rep"
    owner_roles = [R.SALES_REP]
    filterset_fields = ["sales_rep", "customer", "outcome"]
    search_fields = ["customer__business_name"]

    def create_kwargs(self):
        return {"sales_rep": self.request.user} if self.request.user.role == R.SALES_REP else {}

    @action(detail=True, methods=["post"])
    def check_out(self, request, pk=None):
        visit = self.get_object()
        visit.check_out_time = timezone.now()
        for f in ("outcome", "notes"):
            if request.data.get(f):
                setattr(visit, f, request.data[f])
        visit.save()
        return self.respond(visit)


class SalesTargetViewSet(BaseModelViewSet):
    queryset = SalesTarget.objects.select_related("sales_rep", "branch", "category").all()
    serializer_class = s.SalesTargetSerializer
    allowed_roles = SALES
    read_roles = [R.SALES_REP]
    branch_field = "sales_rep__branch"
    owner_field = "sales_rep"
    owner_roles = [R.SALES_REP]
    filterset_fields = ["sales_rep", "branch"]


# ─────────────────────────────────────────────────────────────
# Distribution & fleet
# ─────────────────────────────────────────────────────────────
FLEET = [R.DISTRIBUTION_MANAGER]


class VehicleViewSet(BaseModelViewSet):
    queryset = Vehicle.objects.select_related("branch").all()
    serializer_class = s.VehicleSerializer
    allowed_roles = FLEET
    read_roles = [R.DRIVER, R.WAREHOUSE_MANAGER, R.ACCOUNTANT]
    branch_field = "branch"
    filterset_fields = ["branch", "status", "vehicle_type", "ownership"]
    search_fields = ["registration_number", "make", "model"]

    @action(detail=False, methods=["get"])
    def compliance(self, request):
        soon = timezone.localdate() + timedelta(days=30)
        qs = self.get_queryset().filter(Q(insurance_expiry__lte=soon) | Q(inspection_expiry__lte=soon))
        return Response(self.get_serializer(qs, many=True).data)


class DriverProfileViewSet(BaseModelViewSet):
    queryset = DriverProfile.objects.select_related("user", "user__branch").all()
    serializer_class = s.DriverProfileSerializer
    allowed_roles = FLEET
    read_roles = [R.DRIVER]
    branch_field = "user__branch"
    owner_field = "user"
    owner_roles = [R.DRIVER]
    filterset_fields = ["is_available"]
    search_fields = ["user__first_name", "user__last_name", "license_number"]


class DeliveryTripViewSet(BaseModelViewSet):
    queryset = DeliveryTrip.objects.select_related("vehicle", "driver", "route", "branch", "loaded_from") \
        .prefetch_related("deliveries__sales_order__customer", "deliveries__sales_order__items__product__uom").all()
    serializer_class = s.DeliveryTripSerializer
    allowed_roles = FLEET
    read_roles = [R.DRIVER, R.SALES_MANAGER, R.WAREHOUSE_MANAGER, R.ACCOUNTANT]
    action_roles = {"start": FLEET + [R.WAREHOUSE_MANAGER, R.DRIVER], "complete": FLEET + [R.DRIVER],
                    "add_orders": FLEET}
    branch_field = "branch"
    owner_field = "driver"
    owner_roles = [R.DRIVER]
    editable_statuses = ["PLANNED", "LOADING"]
    filterset_fields = ["status", "branch", "vehicle", "driver", "route", "trip_date"]
    search_fields = ["trip_number", "vehicle__registration_number"]
    ordering_fields = ["trip_date", "created_at"]

    def perform_create(self, serializer):
        order_ids = serializer.validated_data.pop("order_ids", [])
        trip = serializer.save(created_by=self.request.user)
        if order_ids:
            DistributionService.attach_orders(trip, order_ids)
        audit(self.request.user, "CREATE", trip, request=self.request)

    def perform_update(self, serializer):
        order_ids = serializer.validated_data.pop("order_ids", None)
        super().perform_update(serializer)
        if order_ids:
            DistributionService.attach_orders(serializer.instance, order_ids)

    @action(detail=True, methods=["post"])
    def add_orders(self, request, pk=None):
        trip = self.get_object()
        self._check_editable(trip)
        return self.respond(DistributionService.attach_orders(trip, request.data.get("order_ids", [])))

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        return self.respond(DistributionService.start_trip(self.get_object(), request.user, request.data.get("start_odometer")))

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        return self.respond(DistributionService.complete_trip(self.get_object(), request.user, request.data.get("end_odometer")))

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        trip = self.get_object()
        self._check_editable(trip)
        trip.status = DeliveryTrip.Status.CANCELLED
        trip.save(update_fields=["status", "updated_at"])
        trip.deliveries.all().delete()
        return self.respond(trip)


class DeliveryViewSet(BaseReadOnlyViewSet):
    queryset = Delivery.objects.select_related("trip", "sales_order", "sales_order__customer") \
        .prefetch_related("sales_order__items__product__uom").all()
    serializer_class = s.DeliverySerializer
    allowed_roles = FLEET + [R.DRIVER]
    read_roles = [R.SALES_MANAGER, R.ACCOUNTANT]
    branch_field = "trip__branch"
    owner_field = "trip__driver"
    owner_roles = [R.DRIVER]
    filterset_fields = ["trip", "status", "sales_order"]

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        return self.respond(DistributionService.complete_delivery(self.get_object(), request.user, request.data))

    @action(detail=True, methods=["post"])
    def fail(self, request, pk=None):
        return self.respond(DistributionService.fail_delivery(self.get_object(), request.data.get("reason", "")))


class FuelLogViewSet(BaseModelViewSet):
    queryset = FuelLog.objects.select_related("vehicle", "driver", "trip").all()
    serializer_class = s.FuelLogSerializer
    allowed_roles = FLEET + [R.DRIVER]
    read_roles = [R.ACCOUNTANT]
    branch_field = "vehicle__branch"
    owner_field = "driver"
    owner_roles = [R.DRIVER]
    filterset_fields = ["vehicle", "driver", "trip", "date"]
    search_fields = ["vehicle__registration_number", "station", "receipt_no"]

    def create_kwargs(self):
        return {"driver": self.request.user} if self.request.user.role == R.DRIVER else {}


class VehicleMaintenanceViewSet(BaseModelViewSet):
    queryset = VehicleMaintenance.objects.select_related("vehicle").all()
    serializer_class = s.VehicleMaintenanceSerializer
    allowed_roles = FLEET
    read_roles = [R.ACCOUNTANT]
    branch_field = "vehicle__branch"
    filterset_fields = ["vehicle", "maintenance_type", "status"]
    search_fields = ["vehicle__registration_number", "vendor", "description"]


# ─────────────────────────────────────────────────────────────
# Finance
# ─────────────────────────────────────────────────────────────
FINANCE = [R.ACCOUNTANT]


class AccountViewSet(BaseModelViewSet):
    queryset = Account.objects.select_related("parent").all()
    serializer_class = s.AccountSerializer
    allowed_roles = FINANCE
    filterset_fields = ["account_type", "is_active", "parent"]
    search_fields = ["code", "name"]

    def perform_destroy(self, instance):
        if instance.is_system or instance.lines.exists():
            raise ServiceError("System accounts and accounts with postings cannot be deleted.")
        super().perform_destroy(instance)

    @action(detail=True, methods=["get"])
    def ledger(self, request, pk=None):
        account = self.get_object()
        start, end = report_range(request)
        lines = account.lines.filter(entry__status="POSTED", entry__date__range=(start, end)).select_related("entry").order_by("entry__date", "created_at")
        running, rows = 0, []
        for l in lines:
            running += l.debit - l.credit
            rows.append({"date": l.entry.date, "entry_number": l.entry.entry_number, "description": l.entry.description,
                         "debit": l.debit, "credit": l.credit, "balance": running})
        return Response({"account": self.get_serializer(account).data, "rows": rows})


class JournalEntryViewSet(BaseModelViewSet):
    queryset = JournalEntry.objects.select_related("branch", "created_by").prefetch_related("items__account").all()
    serializer_class = s.JournalEntrySerializer
    allowed_roles = FINANCE
    editable_statuses = ["DRAFT"]
    filterset_fields = {"status": ["exact"], "branch": ["exact"], "reference_type": ["exact"], "is_automatic": ["exact"],
                        "date": ["exact", "gte", "lte"]}
    search_fields = ["entry_number", "description", "reference_no"]
    ordering_fields = ["date", "created_at"]

    def get_queryset(self):
        # Head-office entries (no branch) are visible to every branch's finance users
        qs = super().get_queryset()
        user = self.request.user
        if sees_all_branches(user):
            requested = self.request.query_params.get("branch")
            return qs.filter(branch=requested) if requested else qs
        return qs.filter(Q(branch_id=user.branch_id) | Q(branch__isnull=True)) if user.branch_id else qs

    def create_kwargs(self):
        return {"created_by": self.request.user}

    @action(detail=True, methods=["post"], url_path="post")
    def post_entry(self, request, pk=None):
        entry = AccountingService.post_manual(self.get_object(), request.user)
        audit(request.user, "POST", entry, request=request)
        return self.respond(entry)


class InvoiceViewSet(mixins.UpdateModelMixin, BaseReadOnlyViewSet):
    queryset = Invoice.objects.select_related("customer", "sales_order", "branch") \
        .prefetch_related("sales_order__items__product__uom").all()
    serializer_class = s.InvoiceSerializer
    allowed_roles = FINANCE
    read_roles = [R.SALES_MANAGER, R.SALES_REP]
    branch_field = "branch"
    owner_field = "customer__sales_rep"
    owner_roles = [R.SALES_REP]
    filterset_fields = {"status": ["exact"], "customer": ["exact"], "branch": ["exact"], "etims_status": ["exact"],
                        "issue_date": ["exact", "gte", "lte"], "due_date": ["gte", "lte"]}
    search_fields = ["invoice_number", "customer__business_name", "etims_invoice_number"]
    ordering_fields = ["issue_date", "due_date", "total"]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get("overdue") == "true":
            qs = qs.filter(status__in=["UNPAID", "PARTIAL"], due_date__lt=timezone.localdate())
        return qs


class PaymentViewSet(ScopedMixin, mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    queryset = Payment.objects.select_related("customer", "invoice", "branch", "received_by").all()
    serializer_class = s.PaymentSerializer
    allowed_roles = FINANCE + [R.SALES_REP, R.DRIVER]
    read_roles = [R.SALES_MANAGER]
    branch_field = "branch"
    owner_field = "received_by"
    owner_roles = [R.SALES_REP, R.DRIVER]
    filterset_fields = {"method": ["exact"], "status": ["exact"], "customer": ["exact"], "branch": ["exact"],
                        "invoice": ["exact"], "payment_date": ["exact", "gte", "lte"]}
    search_fields = ["receipt_number", "reference", "mpesa_receipt", "customer__business_name"]
    ordering_fields = ["payment_date", "amount"]

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        payment = PaymentService.record(d["customer"], d["amount"], d.get("method", "CASH"), branch=d["branch"],
                                        user=request.user, invoice=d.get("invoice"), reference=d.get("reference", ""),
                                        mpesa_receipt=d.get("mpesa_receipt", ""), phone=d.get("phone", ""),
                                        notes=d.get("notes", ""), payment_date=d.get("payment_date"))
        return self.respond(payment, code=201)


class MpesaStkPushView(APIView):
    permission_classes = [IsAuthenticated, RolePermission]
    allowed_roles = FINANCE + [R.SALES_REP, R.DRIVER, R.SALES_MANAGER]

    def post(self, request):
        ser = s.StkPushSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        ref = d["invoice"].invoice_number if d.get("invoice") else d["customer"].customer_code
        try:
            txn = MpesaService.stk_push(d["phone"], d["amount"], ref, customer=d["customer"], invoice=d.get("invoice"), user=request.user)
        except ServiceError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(s.MpesaTransactionSerializer(txn).data, status=201)


class MpesaStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, checkout_id):
        txn = MpesaTransaction.objects.filter(checkout_request_id=checkout_id).first()
        if not txn:
            return Response({"detail": "Transaction not found."}, status=404)
        return Response(s.MpesaTransactionSerializer(txn).data)


class MpesaCallbackView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        MpesaService.handle_callback(request.data)
        return Response({"ResultCode": 0, "ResultDesc": "Accepted"})


class SupplierBillViewSet(BaseModelViewSet):
    queryset = SupplierBill.objects.select_related("supplier", "purchase_order", "grn", "branch").all()
    serializer_class = s.SupplierBillSerializer
    allowed_roles = FINANCE
    read_roles = [R.PROCUREMENT_OFFICER]
    branch_field = "branch"
    http_method_names = ["get", "post", "head", "options"]   # bills are posted to the ledger; no edits/deletes
    filterset_fields = {"status": ["exact"], "supplier": ["exact"], "branch": ["exact"], "bill_date": ["gte", "lte"], "due_date": ["gte", "lte"]}
    search_fields = ["bill_number", "supplier__name", "supplier_invoice_no"]
    ordering_fields = ["bill_date", "due_date", "total"]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get("overdue") == "true":
            qs = qs.filter(status__in=["UNPAID", "PARTIAL"], due_date__lt=timezone.localdate())
        return qs

    def perform_create(self, serializer):
        from django.db import transaction
        account = Account.objects.filter(pk=self.request.data.get("expense_account"), account_type="EXPENSE").first()
        with transaction.atomic():
            bill = serializer.save()
            PurchaseService.record_manual_bill(bill, self.request.user, account.code if account else None)
        audit(self.request.user, "CREATE", bill, request=self.request)


class SupplierPaymentViewSet(ScopedMixin, mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    queryset = SupplierPayment.objects.select_related("supplier", "bill", "branch", "paid_by").all()
    serializer_class = s.SupplierPaymentSerializer
    allowed_roles = FINANCE
    read_roles = [R.PROCUREMENT_OFFICER]
    branch_field = "branch"
    filterset_fields = {"supplier": ["exact"], "bill": ["exact"], "method": ["exact"], "branch": ["exact"], "payment_date": ["gte", "lte"]}
    search_fields = ["payment_number", "reference", "supplier__name"]

    def perform_create(self, serializer):
        payment = serializer.save(paid_by=self.request.user)
        PurchaseService.record_supplier_payment(payment, self.request.user)

    def create(self, request, *args, **kwargs):
        from django.db import transaction
        with transaction.atomic():
            return super().create(request, *args, **kwargs)


class ExpenseCategoryViewSet(BaseModelViewSet):
    queryset = ExpenseCategory.objects.select_related("account").all()
    serializer_class = s.ExpenseCategorySerializer
    allowed_roles = FINANCE
    read_roles = MANAGERS
    search_fields = ["name"]


class ExpenseViewSet(BaseModelViewSet):
    queryset = Expense.objects.select_related("category", "category__account", "branch", "recorded_by", "approved_by").all()
    serializer_class = s.ExpenseSerializer
    allowed_roles = FINANCE + [R.DISTRIBUTION_MANAGER, R.PRODUCTION_MANAGER, R.WAREHOUSE_MANAGER]
    action_roles = {"approve": [R.GENERAL_MANAGER, R.ACCOUNTANT], "reject": [R.GENERAL_MANAGER, R.ACCOUNTANT], "pay": FINANCE}
    branch_field = "branch"
    editable_statuses = ["PENDING"]
    filterset_fields = {"status": ["exact"], "category": ["exact"], "branch": ["exact"], "payment_method": ["exact"],
                        "expense_date": ["exact", "gte", "lte"]}
    search_fields = ["expense_number", "payee", "description", "reference"]
    ordering_fields = ["expense_date", "amount"]

    def create_kwargs(self):
        return {"recorded_by": self.request.user}

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self.respond(ExpenseService.approve(self.get_object(), request.user))

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self.respond(ExpenseService.reject(self.get_object(), request.user))

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        return self.respond(ExpenseService.pay(self.get_object(), request.user))


# ─────────────────────────────────────────────────────────────
# Reports
# ─────────────────────────────────────────────────────────────
class BaseReportView(APIView):
    permission_classes = [IsAuthenticated, RolePermission]
    allowed_roles = []

    def handle_exception(self, exc):
        if isinstance(exc, ServiceError):
            return Response({"detail": str(exc)}, status=400)
        return super().handle_exception(exc)


class DashboardView(BaseReportView):
    allowed_roles = EVERYONE

    def get(self, request):
        return Response(ReportService.dashboard(report_branch(request)))


class SalesReportView(BaseReportView):
    allowed_roles = [R.SALES_MANAGER, R.ACCOUNTANT]

    def get(self, request):
        start, end = report_range(request)
        return Response(ReportService.sales(start, end, report_branch(request)))


class ProductionReportView(BaseReportView):
    allowed_roles = [R.PRODUCTION_MANAGER, R.QUALITY_OFFICER, R.ACCOUNTANT]

    def get(self, request):
        start, end = report_range(request)
        return Response(ReportService.production(start, end, report_branch(request)))


class InventoryReportView(BaseReportView):
    allowed_roles = [R.WAREHOUSE_MANAGER, R.PROCUREMENT_OFFICER, R.PRODUCTION_MANAGER, R.ACCOUNTANT]

    def get(self, request):
        wh = Warehouse.objects.filter(pk=request.query_params.get("warehouse")).first() if request.query_params.get("warehouse") else None
        return Response(ReportService.inventory(report_branch(request), wh))


class ARAgingReportView(BaseReportView):
    allowed_roles = [R.ACCOUNTANT, R.SALES_MANAGER]

    def get(self, request):
        return Response(ReportService.ar_aging(report_branch(request)))


class BranchPerformanceView(BaseReportView):
    allowed_roles = [R.GENERAL_MANAGER]

    def get(self, request):
        start, end = report_range(request)
        return Response(ReportService.branches(start, end))


class RepPerformanceView(BaseReportView):
    allowed_roles = [R.SALES_MANAGER]

    def get(self, request):
        start, end = report_range(request)
        return Response(ReportService.reps(start, end, report_branch(request)))


class TrialBalanceView(BaseReportView):
    allowed_roles = FINANCE

    def get(self, request):
        start, end = report_range(request)
        return Response(ReportService.trial_balance(start, end, report_branch(request)))


class ProfitLossView(BaseReportView):
    allowed_roles = FINANCE

    def get(self, request):
        start, end = report_range(request)
        return Response(ReportService.profit_loss(start, end, report_branch(request)))
