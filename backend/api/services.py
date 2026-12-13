"""
KiwandaOne ERP — services (business logic)

Everything that changes stock, money or status lives here, so views stay thin.
All monetary amounts are KES; selling prices are VAT-exclusive (VAT added per line).
"""
import base64
import uuid
from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP

import requests
from django.conf import settings
from django.db import transaction
from django.db.models import Count, DecimalField, F, Q, Sum, Value
from django.db.models.functions import Coalesce, TruncDate, TruncMonth
from django.db.models.signals import pre_save
from django.dispatch import receiver
from django.utils import timezone

from .models import (
    Account, Branch, BillOfMaterials, Customer, CustomerVisit, Delivery, DeliveryTrip,
    DocumentSequence, Expense, GoodsReceivedNote, Invoice, JournalEntry, JournalLine,
    MachineDowntime, MaterialConsumption, MpesaTransaction, Notification, Payment, PriceListItem,
    PriceList, Product, ProductionOrder, ProductionPlan, PurchaseOrder, QualityCheck, SalesOrder,
    SalesTarget, StockAdjustment, StockBatch, StockMovement, StockTransfer, Supplier, SupplierBill,
    SupplierPayment, User, Vehicle,
)

D0 = Decimal("0")
DEC = DecimalField(max_digits=18, decimal_places=3)


class ServiceError(Exception):
    """Business-rule violation; views turn it into HTTP 400."""


def q2(value):
    return Decimal(value or 0).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def dsum(qs, expr):
    return qs.aggregate(t=Coalesce(Sum(expr), Value(D0), output_field=DEC))["t"]


def today():
    return timezone.localdate()


# ─────────────────────────────────────────────────────────────
# Document numbering  (PO-2026-00001 …)
# ─────────────────────────────────────────────────────────────
NUMBERING = {
    PurchaseOrder: ("po_number", "PO"),
    GoodsReceivedNote: ("grn_number", "GRN"),
    StockTransfer: ("transfer_number", "TRF"),
    StockAdjustment: ("adjustment_number", "ADJ"),
    ProductionPlan: ("plan_number", "PLN"),
    ProductionOrder: ("order_number", "PRD"),
    Customer: ("customer_code", "CUS"),
    SalesOrder: ("order_number", "SO"),
    DeliveryTrip: ("trip_number", "TRP"),
    JournalEntry: ("entry_number", "JE"),
    Invoice: ("invoice_number", "INV"),
    Payment: ("receipt_number", "RCT"),
    SupplierBill: ("bill_number", "BILL"),
    SupplierPayment: ("payment_number", "SPY"),
    Expense: ("expense_number", "EXP"),
}


def next_number(prefix):
    year = today().year
    with transaction.atomic():
        DocumentSequence.objects.get_or_create(prefix=prefix, year=year)
        seq = DocumentSequence.objects.select_for_update().get(prefix=prefix, year=year)
        seq.last_number += 1
        seq.save(update_fields=["last_number"])
    return f"{prefix}-{year}-{seq.last_number:05d}"


def _assign_number(sender, instance, **kwargs):
    field, prefix = NUMBERING[sender]
    if not getattr(instance, field):
        setattr(instance, field, next_number(prefix))


for _model in NUMBERING:
    pre_save.connect(_assign_number, sender=_model, dispatch_uid=f"number_{_model.__name__}")


# ─────────────────────────────────────────────────────────────
# Audit & notifications
# ─────────────────────────────────────────────────────────────
def audit(user, action, instance, changes=None, request=None):
    from .models import AuditLog
    ip = None
    if request is not None:
        ip = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0] or request.META.get("REMOTE_ADDR")
    AuditLog.objects.create(
        user=user if user and user.is_authenticated else None,
        action=action,
        model_name=instance.__class__.__name__,
        object_id=str(getattr(instance, "pk", "")),
        object_repr=str(instance)[:255],
        changes=changes or {},
        ip_address=ip or None,
    )


def notify_roles(roles, title, message, category="INFO", link="", branch=None):
    users = User.objects.filter(Q(role__in=roles) | Q(role=User.Role.ADMIN), is_active=True)
    if branch is not None:
        users = users.filter(Q(branch=branch) | Q(role=User.Role.ADMIN))
    Notification.objects.bulk_create([
        Notification(user=u, title=title, message=message, category=category, link=link) for u in users
    ])


# ─────────────────────────────────────────────────────────────
# Accounting
# ─────────────────────────────────────────────────────────────
ACC = {
    "CASH": "1000", "MPESA": "1010", "BANK": "1020", "AR": "1100",
    "INV_RAW": "1200", "INV_FG": "1210", "VAT_INPUT": "1300",
    "AP": "2000", "VAT_OUTPUT": "2100", "CAPITAL": "3000",
    "SALES": "4000", "COGS": "5000", "STOCK_LOSS": "5200", "OPEX": "6000",
}

SYSTEM_ACCOUNTS = [
    ("1000", "Cash on Hand", "ASSET"), ("1010", "M-Pesa Paybill", "ASSET"), ("1020", "Bank", "ASSET"),
    ("1100", "Accounts Receivable", "ASSET"), ("1200", "Inventory — Raw & Packaging", "ASSET"),
    ("1210", "Inventory — Finished Goods", "ASSET"), ("1300", "VAT Input", "ASSET"),
    ("2000", "Accounts Payable", "LIABILITY"), ("2100", "VAT Output", "LIABILITY"),
    ("3000", "Owner's Capital", "EQUITY"), ("4000", "Sales Revenue", "INCOME"),
    ("5000", "Cost of Goods Sold", "EXPENSE"), ("5200", "Stock Losses & Write-offs", "EXPENSE"),
    ("6000", "Operating Expenses", "EXPENSE"),
]

METHOD_ACCOUNT = {"CASH": "CASH", "MPESA": "MPESA", "BANK": "BANK", "CHEQUE": "BANK"}


def ensure_system_accounts():
    for code, name, typ in SYSTEM_ACCOUNTS:
        Account.objects.get_or_create(code=code, defaults={"name": name, "account_type": typ, "is_system": True})


def inventory_account(product):
    return "INV_FG" if product.product_type in (Product.Type.FINISHED, Product.Type.SEMI) else "INV_RAW"


class AccountingService:
    @staticmethod
    @transaction.atomic
    def post(description, lines, *, branch=None, user=None, ref_type="", ref_no="", date=None):
        """lines: [(ACC key or account code, debit, credit, memo)]"""
        lines = [(ACC.get(k, k), q2(d), q2(c), m) for k, d, c, m in lines if q2(d) or q2(c)]
        if not lines:
            return None
        debit = sum(l[1] for l in lines)
        credit = sum(l[2] for l in lines)
        if debit != credit:
            raise ServiceError(f"Journal not balanced: debit {debit} ≠ credit {credit}")
        ensure_system_accounts()
        entry = JournalEntry.objects.create(
            date=date or today(), branch=branch, description=description[:255],
            reference_type=ref_type, reference_no=ref_no, status=JournalEntry.Status.POSTED,
            is_automatic=True, created_by=user, posted_at=timezone.now(),
        )
        accounts = {a.code: a for a in Account.objects.filter(code__in=[l[0] for l in lines])}
        JournalLine.objects.bulk_create([
            JournalLine(entry=entry, account=accounts[code], debit=d, credit=c, description=m)
            for code, d, c, m in lines
        ])
        return entry

    @staticmethod
    @transaction.atomic
    def post_manual(entry, user):
        if entry.status != JournalEntry.Status.DRAFT:
            raise ServiceError("Only draft entries can be posted.")
        totals = entry.items.aggregate(
            d=Coalesce(Sum("debit"), Value(D0), output_field=DEC),
            c=Coalesce(Sum("credit"), Value(D0), output_field=DEC),
        )
        if totals["d"] == 0 or totals["d"] != totals["c"]:
            raise ServiceError(f"Entry not balanced: debit {totals['d']} ≠ credit {totals['c']}")
        entry.status = JournalEntry.Status.POSTED
        entry.posted_at = timezone.now()
        entry.save(update_fields=["status", "posted_at", "updated_at"])
        return entry


# ─────────────────────────────────────────────────────────────
# Stock (FEFO)
# ─────────────────────────────────────────────────────────────
class StockService:
    @staticmethod
    def on_hand(product, warehouse=None, branch=None):
        qs = StockBatch.objects.filter(product=product, status=StockBatch.Status.AVAILABLE)
        if warehouse is not None:
            qs = qs.filter(warehouse=warehouse)
        if branch is not None:
            qs = qs.filter(warehouse__branch=branch)
        return dsum(qs, "quantity")

    @staticmethod
    def _log(movement_type, batch, quantity, unit_cost, ref_type, ref_no, user, notes=""):
        StockMovement.objects.create(
            movement_type=movement_type, product=batch.product, warehouse=batch.warehouse, batch=batch,
            quantity=quantity, unit_cost=unit_cost,
            balance_after=StockService.on_hand(batch.product, batch.warehouse),
            reference_type=ref_type, reference_no=ref_no, notes=notes[:255], performed_by=user,
        )

    @staticmethod
    @transaction.atomic
    def receive(product, warehouse, quantity, unit_cost, *, movement_type, source, ref_type="", ref_no="",
                user=None, batch_no=None, manufacture_date=None, expiry_date=None, production_order=None,
                status=StockBatch.Status.AVAILABLE):
        quantity = Decimal(quantity)
        if quantity <= 0:
            raise ServiceError("Quantity received must be greater than zero.")
        batch_no = batch_no or f"{source[:3]}-{today():%y%m%d}-{uuid.uuid4().hex[:4].upper()}"
        if expiry_date is None and product.shelf_life_days:
            expiry_date = (manufacture_date or today()) + timedelta(days=product.shelf_life_days)
        batch, created = StockBatch.objects.select_for_update().get_or_create(
            product=product, warehouse=warehouse, batch_no=batch_no,
            defaults=dict(quantity=D0, unit_cost=unit_cost, manufacture_date=manufacture_date,
                          expiry_date=expiry_date, status=status, source=source, production_order=production_order),
        )
        if not created and batch.quantity + quantity > 0:   # weighted average cost within the batch
            batch.unit_cost = q2((batch.quantity * batch.unit_cost + quantity * Decimal(unit_cost)) / (batch.quantity + quantity))
        batch.quantity += quantity
        if batch.status == StockBatch.Status.DEPLETED:
            batch.status = StockBatch.Status.AVAILABLE
        batch.save()
        StockService._log(movement_type, batch, quantity, unit_cost, ref_type, ref_no, user)
        StockService._check_reorder(product, warehouse)
        return batch

    @staticmethod
    @transaction.atomic
    def issue_fefo(product, warehouse, quantity, *, movement_type, ref_type="", ref_no="", user=None, notes=""):
        """First-Expiry-First-Out. Returns [{batch, batch_no, quantity, unit_cost, expiry_date, manufacture_date}]."""
        quantity = Decimal(quantity)
        if quantity <= 0:
            return []
        batches = list(
            StockBatch.objects.select_for_update()
            .filter(product=product, warehouse=warehouse, status=StockBatch.Status.AVAILABLE, quantity__gt=0)
            .filter(Q(expiry_date__isnull=True) | Q(expiry_date__gte=today()))
            .order_by(F("expiry_date").asc(nulls_last=True), "created_at")
        )
        available = sum((b.quantity for b in batches), D0)
        if available < quantity:
            raise ServiceError(
                f"Insufficient stock for {product.name} in {warehouse.name}: need {quantity:,.2f}, available {available:,.2f}."
            )
        remaining, allocations = quantity, []
        for b in batches:
            if remaining <= 0:
                break
            take = min(b.quantity, remaining)
            b.quantity -= take
            if b.quantity == 0:
                b.status = StockBatch.Status.DEPLETED
            b.save(update_fields=["quantity", "status", "updated_at"])
            StockService._log(movement_type, b, -take, b.unit_cost, ref_type, ref_no, user, notes)
            allocations.append(dict(batch=b, batch_no=b.batch_no, quantity=take, unit_cost=b.unit_cost,
                                    expiry_date=b.expiry_date, manufacture_date=b.manufacture_date))
            remaining -= take
        StockService._check_reorder(product, warehouse)
        return allocations

    @staticmethod
    def cost_of(allocations):
        return q2(sum((a["quantity"] * a["unit_cost"] for a in allocations), D0))

    @staticmethod
    def _check_reorder(product, warehouse):
        if product.reorder_level and StockService.on_hand(product, warehouse) < product.reorder_level:
            already = Notification.objects.filter(
                category="STOCK", title__contains=product.sku, is_read=False,
                created_at__gte=timezone.now() - timedelta(hours=12),
            ).exists()
            if not already:
                notify_roles(
                    [User.Role.WAREHOUSE_MANAGER, User.Role.PROCUREMENT_OFFICER],
                    f"Low stock: {product.sku}",
                    f"{product.name} in {warehouse.name} is below its reorder level of {product.reorder_level:,.0f}.",
                    category="STOCK", link="/inventory/stock", branch=warehouse.branch,
                )

    @staticmethod
    def mark_expired():
        return StockBatch.objects.filter(
            status=StockBatch.Status.AVAILABLE, expiry_date__lt=today(), quantity__gt=0
        ).update(status=StockBatch.Status.EXPIRED)

    # ── transfers ──
    @staticmethod
    @transaction.atomic
    def dispatch_transfer(transfer, user):
        if transfer.status != StockTransfer.Status.DRAFT:
            raise ServiceError("Only draft transfers can be dispatched.")
        if transfer.from_warehouse_id == transfer.to_warehouse_id:
            raise ServiceError("Source and destination warehouses must differ.")
        for item in transfer.items.select_related("product"):
            allocs = StockService.issue_fefo(item.product, transfer.from_warehouse, item.quantity,
                                             movement_type=StockMovement.Type.TRANSFER_OUT,
                                             ref_type="StockTransfer", ref_no=transfer.transfer_number, user=user)
            item.batch_allocations = [
                dict(batch_no=a["batch_no"], quantity=str(a["quantity"]), unit_cost=str(a["unit_cost"]),
                     expiry_date=a["expiry_date"].isoformat() if a["expiry_date"] else None,
                     manufacture_date=a["manufacture_date"].isoformat() if a["manufacture_date"] else None)
                for a in allocs
            ]
            item.save(update_fields=["batch_allocations", "updated_at"])
        transfer.status = StockTransfer.Status.IN_TRANSIT
        transfer.dispatched_by, transfer.dispatched_at = user, timezone.now()
        transfer.save()
        return transfer

    @staticmethod
    @transaction.atomic
    def receive_transfer(transfer, user, received=None):
        """received: {item_id: quantity}; omitted items are received in full. Shortages are written off."""
        from datetime import date as _date
        if transfer.status != StockTransfer.Status.IN_TRANSIT:
            raise ServiceError("Only in-transit transfers can be received.")
        received = {str(k): Decimal(str(v)) for k, v in (received or {}).items()}
        loss = D0
        for item in transfer.items.select_related("product"):
            to_receive = received.get(str(item.id), item.quantity)
            if to_receive > item.quantity:
                raise ServiceError(f"Cannot receive more {item.product.name} than was dispatched.")
            left = to_receive
            for a in item.batch_allocations:
                a_qty, a_cost = Decimal(a["quantity"]), Decimal(a["unit_cost"])
                take = min(a_qty, left)
                if take > 0:
                    StockService.receive(
                        item.product, transfer.to_warehouse, take, a_cost,
                        movement_type=StockMovement.Type.TRANSFER_IN, source=StockBatch.Source.TRANSFER,
                        ref_type="StockTransfer", ref_no=transfer.transfer_number, user=user, batch_no=a["batch_no"],
                        expiry_date=_date.fromisoformat(a["expiry_date"]) if a["expiry_date"] else None,
                        manufacture_date=_date.fromisoformat(a["manufacture_date"]) if a.get("manufacture_date") else None,
                    )
                loss += (a_qty - take) * a_cost
                left -= take
            item.received_quantity = to_receive
            item.save(update_fields=["received_quantity", "updated_at"])
            if loss:
                AccountingService.post(
                    f"Transfer shortage {transfer.transfer_number}",
                    [("STOCK_LOSS", loss, 0, item.product.name), (inventory_account(item.product), 0, loss, "")],
                    branch=transfer.to_warehouse.branch, user=user, ref_type="StockTransfer", ref_no=transfer.transfer_number,
                )
                loss = D0
        transfer.status = StockTransfer.Status.RECEIVED
        transfer.received_by, transfer.received_at = user, timezone.now()
        transfer.save()
        return transfer

    # ── adjustments ──
    @staticmethod
    @transaction.atomic
    def approve_adjustment(adj, user):
        if adj.status != StockAdjustment.Status.PENDING:
            raise ServiceError("Adjustment already processed.")
        product, wh, ref = adj.product, adj.warehouse, adj.adjustment_number
        inv_acc = inventory_account(product)
        if adj.quantity < 0:
            need = -adj.quantity
            if adj.batch_id:
                batch = StockBatch.objects.select_for_update().get(pk=adj.batch_id)
                if batch.quantity < need:
                    raise ServiceError(f"Batch {batch.batch_no} only has {batch.quantity:,.2f}.")
                batch.quantity -= need
                if batch.quantity == 0:
                    batch.status = StockBatch.Status.DEPLETED
                batch.save()
                StockService._log(StockMovement.Type.ADJUSTMENT, batch, -need, batch.unit_cost, "StockAdjustment", ref, user, adj.reason)
                value = q2(need * batch.unit_cost)
            else:
                allocs = StockService.issue_fefo(product, wh, need, movement_type=StockMovement.Type.ADJUSTMENT,
                                                 ref_type="StockAdjustment", ref_no=ref, user=user, notes=adj.reason)
                value = StockService.cost_of(allocs)
            AccountingService.post(f"Stock write-off {ref} ({adj.get_reason_display()})",
                                   [("STOCK_LOSS", value, 0, product.name), (inv_acc, 0, value, "")],
                                   branch=wh.branch, user=user, ref_type="StockAdjustment", ref_no=ref)
        elif adj.quantity > 0:
            cost = adj.unit_cost or product.standard_cost
            StockService.receive(product, wh, adj.quantity, cost, movement_type=StockMovement.Type.ADJUSTMENT,
                                 source=StockBatch.Source.ADJUSTMENT, ref_type="StockAdjustment", ref_no=ref,
                                 user=user, batch_no=adj.batch_no or None)
            value = q2(adj.quantity * cost)
            contra = "CAPITAL" if adj.reason == StockAdjustment.Reason.OPENING else "STOCK_LOSS"
            AccountingService.post(f"Stock gain {ref} ({adj.get_reason_display()})",
                                   [(inv_acc, value, 0, product.name), (contra, 0, value, "")],
                                   branch=wh.branch, user=user, ref_type="StockAdjustment", ref_no=ref)
        else:
            raise ServiceError("Adjustment quantity cannot be zero.")
        adj.status, adj.approved_by, adj.approved_at = StockAdjustment.Status.APPROVED, user, timezone.now()
        adj.save()
        return adj


# ─────────────────────────────────────────────────────────────
# Procurement
# ─────────────────────────────────────────────────────────────
class PurchaseService:
    @staticmethod
    def calculate_totals(po):
        subtotal = vat = D0
        for item in po.items.all():
            item.line_total = q2(item.quantity * item.unit_price)
            item.save(update_fields=["line_total", "updated_at"])
            subtotal += item.line_total
            vat += q2(item.line_total * item.vat_rate / 100)
        po.subtotal, po.vat_amount, po.total = subtotal, vat, subtotal + vat
        po.save(update_fields=["subtotal", "vat_amount", "total", "updated_at"])
        return po

    @staticmethod
    def approve(po, user):
        if po.status != PurchaseOrder.Status.DRAFT:
            raise ServiceError("Only draft purchase orders can be approved.")
        if not po.items.exists():
            raise ServiceError("Add at least one item before approving.")
        PurchaseService.calculate_totals(po)
        po.status, po.approved_by, po.approved_at = PurchaseOrder.Status.APPROVED, user, timezone.now()
        po.save()
        return po

    @staticmethod
    def cancel(po):
        if po.status in (PurchaseOrder.Status.PARTIAL, PurchaseOrder.Status.RECEIVED):
            raise ServiceError("Received purchase orders cannot be cancelled.")
        po.status = PurchaseOrder.Status.CANCELLED
        po.save(update_fields=["status", "updated_at"])
        return po

    @staticmethod
    @transaction.atomic
    def post_grn(grn, user):
        if grn.status != GoodsReceivedNote.Status.DRAFT:
            raise ServiceError("GRN already posted.")
        items = list(grn.items.select_related("product", "po_item"))
        if not items:
            raise ServiceError("GRN has no items.")
        po = grn.purchase_order
        if po and po.status not in (PurchaseOrder.Status.APPROVED, PurchaseOrder.Status.PARTIAL):
            raise ServiceError("The purchase order must be approved before receiving.")
        subtotal = vat = D0
        inv_totals = {}
        for item in items:
            StockService.receive(item.product, grn.warehouse, item.quantity, item.unit_cost,
                                 movement_type=StockMovement.Type.RECEIPT, source=StockBatch.Source.PURCHASE,
                                 ref_type="GRN", ref_no=grn.grn_number, user=user, batch_no=item.batch_no or None,
                                 manufacture_date=item.manufacture_date, expiry_date=item.expiry_date)
            line = q2(item.quantity * item.unit_cost)
            rate = item.po_item.vat_rate if item.po_item else item.product.vat_rate
            subtotal += line
            vat += q2(line * rate / 100)
            acc = inventory_account(item.product)
            inv_totals[acc] = inv_totals.get(acc, D0) + line
            if item.po_item:
                item.po_item.received_quantity += item.quantity
                item.po_item.save(update_fields=["received_quantity", "updated_at"])
        if po:
            fully = all(i.received_quantity >= i.quantity for i in po.items.all())
            po.status = PurchaseOrder.Status.RECEIVED if fully else PurchaseOrder.Status.PARTIAL
            po.save(update_fields=["status", "updated_at"])
        supplier = grn.supplier
        bill = SupplierBill.objects.create(
            supplier=supplier, purchase_order=po, grn=grn, branch=grn.warehouse.branch,
            supplier_invoice_no=grn.supplier_invoice_no, due_date=today() + timedelta(days=supplier.payment_terms_days),
            subtotal=subtotal, vat_amount=vat, total=subtotal + vat,
        )
        Supplier.objects.filter(pk=supplier.pk).update(current_balance=F("current_balance") + bill.total)
        lines = [(acc, amt, 0, "Stock received") for acc, amt in inv_totals.items()]
        lines += [("VAT_INPUT", vat, 0, "Input VAT"), ("AP", 0, subtotal + vat, supplier.name)]
        AccountingService.post(f"GRN {grn.grn_number} — {supplier.name}", lines, branch=grn.warehouse.branch,
                               user=user, ref_type="GRN", ref_no=grn.grn_number)
        grn.status, grn.received_by, grn.posted_at = GoodsReceivedNote.Status.POSTED, user, timezone.now()
        grn.save()
        return grn

    @staticmethod
    @transaction.atomic
    def record_manual_bill(bill, user, account_code=None):
        """A bill not raised from a GRN (services, utilities, transport): Dr expense / VAT input, Cr payables."""
        bill.total = q2(bill.subtotal) + q2(bill.vat_amount)
        bill.save(update_fields=["total", "updated_at"])
        Supplier.objects.filter(pk=bill.supplier_id).update(current_balance=F("current_balance") + bill.total)
        AccountingService.post(
            f"Bill {bill.bill_number} — {bill.supplier.name}",
            [(account_code or "OPEX", bill.subtotal, 0, bill.supplier_invoice_no), ("VAT_INPUT", bill.vat_amount, 0, ""),
             ("AP", 0, bill.total, bill.supplier.name)],
            branch=bill.branch, user=user, ref_type="SupplierBill", ref_no=bill.bill_number, date=bill.bill_date,
        )
        return bill

    @staticmethod
    @transaction.atomic
    def record_supplier_payment(payment, user):
        bill = payment.bill
        if bill:
            if payment.amount > bill.balance:
                raise ServiceError(f"Payment exceeds bill balance of KES {bill.balance:,.2f}.")
            bill.amount_paid += payment.amount
            bill.status = SupplierBill.Status.PAID if bill.amount_paid >= bill.total else SupplierBill.Status.PARTIAL
            bill.save(update_fields=["amount_paid", "status", "updated_at"])
        Supplier.objects.filter(pk=payment.supplier_id).update(current_balance=F("current_balance") - payment.amount)
        AccountingService.post(
            f"Supplier payment {payment.payment_number} — {payment.supplier.name}",
            [("AP", payment.amount, 0, ""), (METHOD_ACCOUNT[payment.method], 0, payment.amount, payment.reference)],
            branch=payment.branch, user=user, ref_type="SupplierPayment", ref_no=payment.payment_number,
        )
        return payment


# ─────────────────────────────────────────────────────────────
# Production
# ─────────────────────────────────────────────────────────────
class ProductionService:
    @staticmethod
    def requirements(bom, quantity, warehouse=None):
        quantity = Decimal(quantity)
        factor = quantity / bom.output_quantity if bom.output_quantity else D0
        rows = []
        for item in bom.items.select_related("component", "component__uom"):
            need = (item.quantity * factor * (1 + item.wastage_percent / 100)).quantize(Decimal("0.001"))
            available = StockService.on_hand(item.component, warehouse) if warehouse else None
            rows.append(dict(
                component_id=str(item.component_id), sku=item.component.sku, name=item.component.name,
                uom=item.component.uom.code, required=need, available=available,
                shortage=max(D0, need - available) if available is not None else None,
                estimated_cost=q2(need * item.component.standard_cost),
            ))
        return rows

    @staticmethod
    def check_materials(order):
        return ProductionService.requirements(order.bom, order.planned_quantity, order.source_warehouse)

    @staticmethod
    def release(order, user):
        if order.status != ProductionOrder.Status.DRAFT:
            raise ServiceError("Only draft production orders can be released.")
        short = [r for r in ProductionService.check_materials(order) if r["shortage"]]
        if short:
            names = ", ".join(f"{r['name']} (short {r['shortage']:,.2f} {r['uom']})" for r in short)
            raise ServiceError(f"Material shortage: {names}")
        order.status = ProductionOrder.Status.RELEASED
        order.save(update_fields=["status", "updated_at"])
        return order

    @staticmethod
    def start(order, user):
        if order.status != ProductionOrder.Status.RELEASED:
            raise ServiceError("Release the order before starting production.")
        order.status, order.actual_start = ProductionOrder.Status.IN_PROGRESS, timezone.now()
        order.supervisor = order.supervisor or user
        order.save()
        if order.production_line:
            order.production_line.status = "ACTIVE"
            order.production_line.save(update_fields=["status", "updated_at"])
        return order

    @staticmethod
    @transaction.atomic
    def complete(order, user, produced, rejected=0, batch_no=None, expiry_date=None):
        if order.status != ProductionOrder.Status.IN_PROGRESS:
            raise ServiceError("Only orders in progress can be completed.")
        produced, rejected = Decimal(str(produced)), Decimal(str(rejected or 0))
        if produced < 0 or rejected < 0 or produced + rejected <= 0:
            raise ServiceError("Enter the quantities produced and rejected.")
        ref = order.order_number
        total_cost = D0
        for row in ProductionService.requirements(order.bom, produced + rejected):
            component = Product.objects.get(pk=row["component_id"])
            allocs = StockService.issue_fefo(component, order.source_warehouse, row["required"],
                                             movement_type=StockMovement.Type.PRODUCTION_OUT,
                                             ref_type="ProductionOrder", ref_no=ref, user=user)
            for a in allocs:
                MaterialConsumption.objects.create(production_order=order, product=component, batch=a["batch"],
                                                   quantity=a["quantity"], unit_cost=a["unit_cost"])
            total_cost += StockService.cost_of(allocs)
        unit_cost = q2(total_cost / produced) if produced else D0
        batch_no = batch_no or f"{order.product.sku}-{today():%y%m%d}-{ref[-3:]}"
        if produced:
            batch = StockService.receive(order.product, order.output_warehouse, produced, unit_cost,
                                         movement_type=StockMovement.Type.PRODUCTION_IN, source=StockBatch.Source.PRODUCTION,
                                         ref_type="ProductionOrder", ref_no=ref, user=user, batch_no=batch_no,
                                         manufacture_date=today(), expiry_date=expiry_date, production_order=order)
            QualityCheck.objects.create(check_type=QualityCheck.Type.FINISHED, production_order=order, batch=batch)
        AccountingService.post(f"Production {ref} — {order.product.name}",
                               [("INV_FG", total_cost, 0, f"{produced:,.0f} units"), ("INV_RAW", 0, total_cost, "Materials consumed")],
                               branch=order.branch, user=user, ref_type="ProductionOrder", ref_no=ref)
        order.produced_quantity, order.rejected_quantity = produced, rejected
        order.total_material_cost, order.unit_cost, order.batch_no = total_cost, unit_cost, batch_no
        order.status, order.actual_end = ProductionOrder.Status.COMPLETED, timezone.now()
        order.save()
        if order.production_line:
            order.production_line.status = "IDLE"
            order.production_line.save(update_fields=["status", "updated_at"])
        if order.plan and not order.plan.orders.exclude(status__in=["COMPLETED", "CANCELLED"]).exists():
            order.plan.status = ProductionPlan.Status.COMPLETED
            order.plan.save(update_fields=["status", "updated_at"])
        notify_roles([User.Role.QUALITY_OFFICER], f"QC needed: {batch_no}",
                     f"{order.product.name} batch {batch_no} ({produced:,.0f} units) is awaiting a finished-product check.",
                     category="PRODUCTION", link="/production/quality", branch=order.branch)
        return order

    @staticmethod
    def cancel(order):
        if order.status not in (ProductionOrder.Status.DRAFT, ProductionOrder.Status.RELEASED):
            raise ServiceError("Orders already in progress cannot be cancelled.")
        order.status = ProductionOrder.Status.CANCELLED
        order.save(update_fields=["status", "updated_at"])
        return order

    @staticmethod
    def approve_plan(plan, user):
        if plan.status != ProductionPlan.Status.DRAFT:
            raise ServiceError("Only draft plans can be approved.")
        if not plan.items.exists():
            raise ServiceError("Add products to the plan first.")
        plan.status, plan.approved_by, plan.approved_at = ProductionPlan.Status.APPROVED, user, timezone.now()
        plan.save()
        return plan

    @staticmethod
    @transaction.atomic
    def generate_orders(plan, user, source_warehouse, output_warehouse):
        if plan.status != ProductionPlan.Status.APPROVED:
            raise ServiceError("Approve the plan before generating production orders.")
        created = []
        for item in plan.items.select_related("product"):
            bom = BillOfMaterials.objects.filter(product=item.product, is_active=True).order_by("-version").first()
            if not bom:
                raise ServiceError(f"No active BOM for {item.product.name}.")
            start = timezone.make_aware(datetime.combine(item.scheduled_date or plan.period_start, time(6, 0)))
            created.append(ProductionOrder.objects.create(
                plan=plan, branch=plan.branch, product=item.product, bom=bom, production_line=item.production_line,
                source_warehouse=source_warehouse, output_warehouse=output_warehouse,
                planned_quantity=item.planned_quantity, scheduled_start=start, created_by=user,
            ))
        plan.status = ProductionPlan.Status.IN_PROGRESS
        plan.save(update_fields=["status", "updated_at"])
        return created

    @staticmethod
    def apply_quality_result(check):
        batch = check.batch
        if not batch:
            return
        if check.result == QualityCheck.Result.FAIL and batch.status == StockBatch.Status.AVAILABLE:
            batch.status = StockBatch.Status.QUARANTINE
            batch.save(update_fields=["status", "updated_at"])
        elif check.result in (QualityCheck.Result.PASS, QualityCheck.Result.CONDITIONAL) and batch.status == StockBatch.Status.QUARANTINE:
            batch.status = StockBatch.Status.AVAILABLE
            batch.save(update_fields=["status", "updated_at"])


# ─────────────────────────────────────────────────────────────
# Sales
# ─────────────────────────────────────────────────────────────
OPEN_ORDER_STATUSES = [SalesOrder.Status.APPROVED, SalesOrder.Status.DISPATCHED]


class SalesService:
    @staticmethod
    def price_for(customer, product, quantity=1):
        lists = [customer.price_list] if customer.price_list_id else []
        lists += list(PriceList.objects.filter(is_default=True, is_active=True))
        for pl in lists:
            item = (PriceListItem.objects.filter(price_list=pl, product=product, min_quantity__lte=quantity)
                    .order_by("-min_quantity").first())
            if item:
                return item.price
        return product.selling_price

    @staticmethod
    def calculate_totals(order):
        subtotal = discount = vat = total = D0
        for item in order.items.select_related("product"):
            if not item.unit_price:
                item.unit_price = SalesService.price_for(order.customer, item.product, item.quantity)
            gross = q2(item.quantity * item.unit_price)
            disc = q2(gross * item.discount_percent / 100)
            item.vat_amount = q2((gross - disc) * item.vat_rate / 100)
            item.line_total = gross - disc + item.vat_amount
            item.save(update_fields=["unit_price", "vat_amount", "line_total", "updated_at"])
            subtotal, discount, vat, total = subtotal + gross, discount + disc, vat + item.vat_amount, total + item.line_total
        order.subtotal, order.discount_amount, order.vat_amount, order.total = subtotal, discount, vat, total
        order.save(update_fields=["subtotal", "discount_amount", "vat_amount", "total", "updated_at"])
        return order

    @staticmethod
    def credit_exposure(customer, exclude_order=None):
        open_orders = SalesOrder.objects.filter(customer=customer, status__in=OPEN_ORDER_STATUSES)
        if exclude_order is not None:
            open_orders = open_orders.exclude(pk=exclude_order.pk)
        return customer.current_balance + dsum(open_orders, "total")

    @staticmethod
    def submit(order, user):
        if order.status != SalesOrder.Status.DRAFT:
            raise ServiceError("Only draft orders can be submitted.")
        if not order.items.exists():
            raise ServiceError("Add at least one product to the order.")
        SalesService.calculate_totals(order)
        order.status = SalesOrder.Status.SUBMITTED
        order.save(update_fields=["status", "updated_at"])
        notify_roles([User.Role.SALES_MANAGER], f"Order {order.order_number} awaiting approval",
                     f"{order.customer.business_name} — KES {order.total:,.2f}", category="SALES",
                     link="/sales/orders", branch=order.branch)
        return order

    @staticmethod
    def approve(order, user, override_credit=False):
        if order.status not in (SalesOrder.Status.DRAFT, SalesOrder.Status.SUBMITTED):
            raise ServiceError("Only draft or submitted orders can be approved.")
        SalesService.calculate_totals(order)
        customer = order.customer
        if customer.payment_terms_days > 0 and customer.credit_limit > 0:
            exposure = SalesService.credit_exposure(customer, exclude_order=order) + order.total
            if exposure > customer.credit_limit and not (override_credit and user.is_admin):
                raise ServiceError(
                    f"Credit limit exceeded: exposure KES {exposure:,.2f} vs limit KES {customer.credit_limit:,.2f}. "
                    "Collect payment or ask an administrator to override."
                )
        short = []
        for item in order.items.select_related("product"):
            available = StockService.on_hand(item.product, order.warehouse)
            if available < item.quantity:
                short.append(f"{item.product.name} (available {available:,.0f})")
        if short:
            raise ServiceError("Not enough stock: " + ", ".join(short))
        order.status, order.approved_by, order.approved_at = SalesOrder.Status.APPROVED, user, timezone.now()
        order.save()
        return order

    @staticmethod
    def cancel(order):
        if order.status in (SalesOrder.Status.DISPATCHED, SalesOrder.Status.DELIVERED, SalesOrder.Status.PARTIAL):
            raise ServiceError("Dispatched orders cannot be cancelled.")
        order.status = SalesOrder.Status.CANCELLED
        order.save(update_fields=["status", "updated_at"])
        return order


# ─────────────────────────────────────────────────────────────
# Invoicing & payments
# ─────────────────────────────────────────────────────────────
class InvoiceService:
    @staticmethod
    @transaction.atomic
    def create_from_delivery(order, user):
        subtotal = discount = vat = D0
        for item in order.items.all():
            if not item.delivered_quantity:
                continue
            gross = q2(item.delivered_quantity * item.unit_price)
            disc = q2(gross * item.discount_percent / 100)
            subtotal += gross
            discount += disc
            vat += q2((gross - disc) * item.vat_rate / 100)
        if not subtotal:
            return None
        total = subtotal - discount + vat
        customer = order.customer
        invoice = Invoice.objects.create(
            customer=customer, sales_order=order, branch=order.branch,
            due_date=today() + timedelta(days=customer.payment_terms_days),
            subtotal=subtotal, discount_amount=discount, vat_amount=vat, total=total,
        )
        Customer.objects.filter(pk=customer.pk).update(current_balance=F("current_balance") + total)
        AccountingService.post(
            f"Invoice {invoice.invoice_number} — {customer.business_name}",
            [("AR", total, 0, customer.business_name), ("SALES", 0, subtotal - discount, ""), ("VAT_OUTPUT", 0, vat, "")],
            branch=order.branch, user=user, ref_type="Invoice", ref_no=invoice.invoice_number,
        )
        return invoice


class PaymentService:
    @staticmethod
    @transaction.atomic
    def record(customer, amount, method, *, branch, user=None, invoice=None, reference="", mpesa_receipt="",
               phone="", notes="", payment_date=None):
        amount = q2(amount)
        if amount <= 0:
            raise ServiceError("Payment amount must be greater than zero.")
        payment = Payment.objects.create(
            customer=customer, invoice=invoice, branch=branch, amount=amount, method=method, reference=reference,
            mpesa_receipt=mpesa_receipt, phone=phone, notes=notes, received_by=user,
            payment_date=payment_date or today(), status=Payment.Status.CONFIRMED,
        )
        open_invoices = [invoice] if invoice else list(
            Invoice.objects.select_for_update().filter(customer=customer, status__in=["UNPAID", "PARTIAL"]).order_by("issue_date", "created_at")
        )
        remaining, allocations = amount, []
        for inv in open_invoices:
            if remaining <= 0:
                break
            apply = min(remaining, inv.balance)
            if apply <= 0:
                continue
            inv.amount_paid += apply
            inv.status = Invoice.Status.PAID if inv.amount_paid >= inv.total else Invoice.Status.PARTIAL
            inv.save(update_fields=["amount_paid", "status", "updated_at"])
            allocations.append({"invoice_number": inv.invoice_number, "amount": str(apply)})
            remaining -= apply
        payment.allocations = allocations
        payment.save(update_fields=["allocations", "updated_at"])
        Customer.objects.filter(pk=customer.pk).update(current_balance=F("current_balance") - amount)
        AccountingService.post(
            f"Receipt {payment.receipt_number} — {customer.business_name}",
            [(METHOD_ACCOUNT[method], amount, 0, reference or mpesa_receipt), ("AR", 0, amount, customer.business_name)],
            branch=branch, user=user, ref_type="Payment", ref_no=payment.receipt_number,
        )
        return payment


class MpesaService:
    BASE = {"sandbox": "https://sandbox.safaricom.co.ke", "production": "https://api.safaricom.co.ke"}

    @classmethod
    def _base(cls):
        return cls.BASE.get(getattr(settings, "MPESA_ENV", "sandbox"), cls.BASE["sandbox"])

    @staticmethod
    def normalize_phone(phone):
        p = "".join(ch for ch in str(phone) if ch.isdigit())
        if p.startswith("0"):
            p = "254" + p[1:]
        elif p.startswith(("7", "1")) and len(p) == 9:
            p = "254" + p
        if not (p.startswith("254") and len(p) == 12):
            raise ServiceError("Enter a valid Safaricom number, e.g. 0712345678.")
        return p

    @classmethod
    def access_token(cls):
        key, secret = settings.MPESA_CONSUMER_KEY, settings.MPESA_CONSUMER_SECRET
        auth = base64.b64encode(f"{key}:{secret}".encode()).decode()
        r = requests.get(f"{cls._base()}/oauth/v1/generate?grant_type=client_credentials",
                         headers={"Authorization": f"Basic {auth}"}, timeout=30)
        r.raise_for_status()
        return r.json()["access_token"]

    @classmethod
    def stk_push(cls, phone, amount, account_reference, *, customer=None, invoice=None, user=None):
        phone = cls.normalize_phone(phone)
        amount = int(Decimal(amount).to_integral_value(rounding=ROUND_HALF_UP))
        stamp = timezone.localtime().strftime("%Y%m%d%H%M%S")
        shortcode = settings.MPESA_SHORTCODE
        password = base64.b64encode(f"{shortcode}{settings.MPESA_PASSKEY}{stamp}".encode()).decode()
        txn = MpesaTransaction.objects.create(customer=customer, invoice=invoice, phone=phone, amount=amount,
                                              account_reference=account_reference[:12], initiated_by=user)
        try:
            r = requests.post(
                f"{cls._base()}/mpesa/stkpush/v1/processrequest",
                headers={"Authorization": f"Bearer {cls.access_token()}"},
                json={
                    "BusinessShortCode": shortcode, "Password": password, "Timestamp": stamp,
                    "TransactionType": "CustomerPayBillOnline", "Amount": amount, "PartyA": phone,
                    "PartyB": shortcode, "PhoneNumber": phone, "CallBackURL": settings.MPESA_CALLBACK_URL,
                    "AccountReference": account_reference[:12], "TransactionDesc": "Payment",
                },
                timeout=30,
            )
            data = r.json()
        except (requests.RequestException, ValueError, KeyError) as exc:
            txn.status, txn.result_desc = MpesaTransaction.Status.FAILED, str(exc)[:255]
            txn.save()
            raise ServiceError("Could not reach M-Pesa. Try again or record the payment manually.")
        if str(data.get("ResponseCode")) != "0":
            txn.status, txn.result_desc = MpesaTransaction.Status.FAILED, data.get("errorMessage") or data.get("ResponseDescription", "")
            txn.save()
            raise ServiceError(f"M-Pesa rejected the request: {txn.result_desc}")
        txn.merchant_request_id = data.get("MerchantRequestID", "")
        txn.checkout_request_id = data.get("CheckoutRequestID", "")
        txn.save()
        return txn

    @staticmethod
    @transaction.atomic
    def handle_callback(payload):
        cb = payload.get("Body", {}).get("stkCallback", {})
        txn = MpesaTransaction.objects.select_for_update().filter(checkout_request_id=cb.get("CheckoutRequestID")).first()
        if not txn or txn.status != MpesaTransaction.Status.PENDING:
            return txn
        txn.raw_callback, txn.result_code, txn.result_desc = payload, str(cb.get("ResultCode")), cb.get("ResultDesc", "")[:255]
        if txn.result_code == "0":
            meta = {i["Name"]: i.get("Value") for i in cb.get("CallbackMetadata", {}).get("Item", [])}
            txn.mpesa_receipt, txn.status = meta.get("MpesaReceiptNumber", ""), MpesaTransaction.Status.SUCCESS
            if txn.customer:
                txn.payment = PaymentService.record(
                    txn.customer, meta.get("Amount", txn.amount), Payment.Method.MPESA, branch=txn.customer.branch,
                    user=txn.initiated_by, invoice=txn.invoice, mpesa_receipt=txn.mpesa_receipt,
                    reference=txn.mpesa_receipt, phone=txn.phone,
                )
        else:
            txn.status = MpesaTransaction.Status.FAILED
        txn.save()
        return txn


# ─────────────────────────────────────────────────────────────
# Distribution
# ─────────────────────────────────────────────────────────────
class DistributionService:
    @staticmethod
    @transaction.atomic
    def attach_orders(trip, order_ids):
        orders = list(SalesOrder.objects.filter(pk__in=order_ids))
        if len(orders) != len(set(map(str, order_ids))):
            raise ServiceError("Some selected orders were not found.")
        start = trip.deliveries.count()
        for i, order in enumerate(orders, start=1):
            if order.status != SalesOrder.Status.APPROVED:
                raise ServiceError(f"Order {order.order_number} is not approved.")
            if order.deliveries.filter(status=Delivery.Status.PENDING).exists():
                raise ServiceError(f"Order {order.order_number} is already on a trip.")
            Delivery.objects.create(trip=trip, sales_order=order, sequence=start + i)
        trip.total_cases = int(sum(dsum(o.items.all(), "quantity") for o in SalesOrder.objects.filter(deliveries__trip=trip).distinct()))
        trip.save(update_fields=["total_cases", "updated_at"])
        return trip

    @staticmethod
    @transaction.atomic
    def start_trip(trip, user, start_odometer=None):
        if trip.status not in (DeliveryTrip.Status.PLANNED, DeliveryTrip.Status.LOADING):
            raise ServiceError("This trip has already left.")
        if not trip.deliveries.exists():
            raise ServiceError("Add orders to the trip before dispatching.")
        vehicle = Vehicle.objects.select_for_update().get(pk=trip.vehicle_id)
        if vehicle.status != Vehicle.Status.AVAILABLE:
            raise ServiceError(f"Vehicle {vehicle.registration_number} is {vehicle.get_status_display().lower()}.")
        cogs = D0
        for delivery in trip.deliveries.select_related("sales_order"):
            order = delivery.sales_order
            order_cost = D0
            for item in order.items.select_related("product"):
                allocs = StockService.issue_fefo(item.product, trip.loaded_from, item.quantity,
                                                 movement_type=StockMovement.Type.SALE, ref_type="SalesOrder",
                                                 ref_no=order.order_number, user=user, notes=trip.trip_number)
                order_cost += StockService.cost_of(allocs)
            order.cost_of_goods, order.status = order_cost, SalesOrder.Status.DISPATCHED
            order.save(update_fields=["cost_of_goods", "status", "updated_at"])
            cogs += order_cost
        AccountingService.post(f"Dispatch {trip.trip_number}", [("COGS", cogs, 0, ""), ("INV_FG", 0, cogs, "")],
                               branch=trip.branch, user=user, ref_type="DeliveryTrip", ref_no=trip.trip_number)
        trip.status, trip.departed_at = DeliveryTrip.Status.IN_TRANSIT, timezone.now()
        trip.start_odometer = start_odometer if start_odometer is not None else vehicle.odometer
        trip.save()
        vehicle.status = Vehicle.Status.ON_TRIP
        vehicle.save(update_fields=["status", "updated_at"])
        return trip

    @staticmethod
    @transaction.atomic
    def complete_delivery(delivery, user, data):
        """data: status DELIVERED|PARTIAL, items [{id, delivered_quantity}], received_by_name, received_by_phone,
        latitude, longitude, empties_collected, cash_collected, cash_method (CASH|MPESA), notes"""
        if delivery.trip.status != DeliveryTrip.Status.IN_TRANSIT:
            raise ServiceError("The trip must be in transit.")
        if delivery.status != Delivery.Status.PENDING:
            raise ServiceError("This delivery has already been closed.")
        order = delivery.sales_order
        status = data.get("status", Delivery.Status.DELIVERED)
        given = {str(i["id"]): Decimal(str(i["delivered_quantity"])) for i in data.get("items", [])}
        empties_issued = 0
        for item in order.items.select_related("product"):
            dq = item.quantity if status == Delivery.Status.DELIVERED else given.get(str(item.id), D0)
            if dq < 0 or dq > item.quantity:
                raise ServiceError(f"Invalid delivered quantity for {item.product.name}.")
            item.delivered_quantity = dq
            item.save(update_fields=["delivered_quantity", "updated_at"])
            if item.product.is_returnable:
                empties_issued += int(dq)
        fully = all(i.delivered_quantity == i.quantity for i in order.items.all())
        delivery.status = Delivery.Status.DELIVERED if fully else Delivery.Status.PARTIAL
        for f in ("received_by_name", "received_by_phone", "latitude", "longitude", "notes"):
            if data.get(f) not in (None, ""):
                setattr(delivery, f, data[f])
        delivery.empties_collected = int(data.get("empties_collected") or 0)
        delivery.cash_collected = q2(data.get("cash_collected") or 0)
        delivery.delivered_at = timezone.now()
        delivery.save()
        order.status = SalesOrder.Status.DELIVERED if fully else SalesOrder.Status.PARTIAL
        order.save(update_fields=["status", "updated_at"])
        Customer.objects.filter(pk=order.customer_id).update(
            empties_balance=F("empties_balance") + empties_issued - delivery.empties_collected)
        invoice = InvoiceService.create_from_delivery(order, user)
        if delivery.cash_collected > 0:
            PaymentService.record(order.customer, delivery.cash_collected, data.get("cash_method", Payment.Method.CASH),
                                  branch=order.branch, user=user, invoice=invoice,
                                  reference=f"{delivery.trip.trip_number}", notes="Collected on delivery")
        return delivery

    @staticmethod
    def fail_delivery(delivery, reason):
        if delivery.status != Delivery.Status.PENDING:
            raise ServiceError("This delivery has already been closed.")
        delivery.status, delivery.failure_reason = Delivery.Status.FAILED, reason or "Not specified"
        delivery.save(update_fields=["status", "failure_reason", "updated_at"])
        return delivery

    @staticmethod
    def _avg_issue_cost(order, product):
        mv = StockMovement.objects.filter(reference_type="SalesOrder", reference_no=order.order_number,
                                          product=product, movement_type=StockMovement.Type.SALE)
        qty_out = -dsum(mv, "quantity")
        value = -dsum(mv, F("quantity") * F("unit_cost"))
        return q2(value / qty_out) if qty_out else product.standard_cost

    @staticmethod
    @transaction.atomic
    def complete_trip(trip, user, end_odometer=None):
        if trip.status != DeliveryTrip.Status.IN_TRANSIT:
            raise ServiceError("Only trips in transit can be closed.")
        if trip.deliveries.filter(status=Delivery.Status.PENDING).exists():
            raise ServiceError("Close every delivery (delivered, partial or failed) before ending the trip.")
        returned_value = D0
        for delivery in trip.deliveries.select_related("sales_order"):
            order = delivery.sales_order
            for item in order.items.select_related("product"):
                back = item.quantity - (item.delivered_quantity if delivery.status != Delivery.Status.FAILED else D0)
                if back > 0:
                    cost = DistributionService._avg_issue_cost(order, item.product)
                    StockService.receive(item.product, trip.loaded_from, back, cost, movement_type=StockMovement.Type.RETURN,
                                         source=StockBatch.Source.RETURN, ref_type="DeliveryTrip", ref_no=trip.trip_number,
                                         user=user, batch_no=f"RET-{trip.trip_number}")
                    returned_value += q2(back * cost)
            if delivery.status == Delivery.Status.FAILED:
                order.status = SalesOrder.Status.APPROVED  # can be loaded on another trip
                order.save(update_fields=["status", "updated_at"])
        if returned_value:
            AccountingService.post(f"Returns {trip.trip_number}", [("INV_FG", returned_value, 0, ""), ("COGS", 0, returned_value, "")],
                                   branch=trip.branch, user=user, ref_type="DeliveryTrip", ref_no=trip.trip_number)
        agg = trip.deliveries.aggregate(cash=Coalesce(Sum("cash_collected"), Value(D0), output_field=DEC),
                                        empties=Coalesce(Sum("empties_collected"), 0))
        trip.cash_collected, trip.empties_collected = agg["cash"], agg["empties"]
        vehicle = trip.vehicle
        if end_odometer is not None:
            if trip.start_odometer is not None and int(end_odometer) < trip.start_odometer:
                raise ServiceError("End odometer cannot be lower than the start reading.")
            trip.end_odometer = int(end_odometer)
            vehicle.odometer = max(vehicle.odometer, trip.end_odometer)
        trip.status, trip.returned_at = DeliveryTrip.Status.COMPLETED, timezone.now()
        trip.save()
        vehicle.status = Vehicle.Status.AVAILABLE
        vehicle.save(update_fields=["status", "odometer", "updated_at"])
        return trip


# ─────────────────────────────────────────────────────────────
# Expenses
# ─────────────────────────────────────────────────────────────
class ExpenseService:
    @staticmethod
    def approve(expense, user):
        if expense.status != Expense.Status.PENDING:
            raise ServiceError("Only pending expenses can be approved.")
        expense.status, expense.approved_by, expense.approved_at = Expense.Status.APPROVED, user, timezone.now()
        expense.save()
        return expense

    @staticmethod
    def reject(expense, user):
        if expense.status != Expense.Status.PENDING:
            raise ServiceError("Only pending expenses can be rejected.")
        expense.status, expense.approved_by, expense.approved_at = Expense.Status.REJECTED, user, timezone.now()
        expense.save()
        return expense

    @staticmethod
    @transaction.atomic
    def pay(expense, user):
        if expense.status != Expense.Status.APPROVED:
            raise ServiceError("Approve the expense before paying it.")
        net = expense.amount - expense.vat_amount
        AccountingService.post(
            f"Expense {expense.expense_number} — {expense.payee}",
            [(expense.category.account.code, net, 0, expense.description[:255]), ("VAT_INPUT", expense.vat_amount, 0, ""),
             (METHOD_ACCOUNT[expense.payment_method], 0, expense.amount, expense.reference)],
            branch=expense.branch, user=user, ref_type="Expense", ref_no=expense.expense_number, date=expense.expense_date,
        )
        expense.status = Expense.Status.PAID
        expense.save(update_fields=["status", "updated_at"])
        return expense


# ─────────────────────────────────────────────────────────────
# Reports
# ─────────────────────────────────────────────────────────────
def _branch(qs, branch, field="branch"):
    return qs.filter(**{field: branch}) if branch else qs


class ReportService:
    @staticmethod
    def stock_levels(branch=None, warehouse=None, product_type=None, low_only=False):
        batch_filter = Q(batches__status=StockBatch.Status.AVAILABLE, batches__is_deleted=False)
        if branch:
            batch_filter &= Q(batches__warehouse__branch=branch)
        if warehouse:
            batch_filter &= Q(batches__warehouse=warehouse)
        qs = Product.objects.filter(is_active=True).annotate(
            on_hand=Coalesce(Sum("batches__quantity", filter=batch_filter), Value(D0), output_field=DEC),
            stock_value=Coalesce(Sum(F("batches__quantity") * F("batches__unit_cost"), filter=batch_filter), Value(D0), output_field=DEC),
        )
        if product_type:
            qs = qs.filter(product_type=product_type)
        if low_only:
            qs = qs.filter(reorder_level__gt=0, on_hand__lt=F("reorder_level"))
        return [dict(id=str(p.id), sku=p.sku, name=p.name, product_type=p.product_type, uom=p.uom.code,
                     on_hand=p.on_hand, reorder_level=p.reorder_level, stock_value=q2(p.stock_value),
                     is_low=bool(p.reorder_level and p.on_hand < p.reorder_level))
                for p in qs.select_related("uom").order_by("name")]

    @staticmethod
    def dashboard(branch=None):
        t = today()
        month_start = t.replace(day=1)
        invoices = _branch(Invoice.objects.exclude(status=Invoice.Status.VOID), branch)
        payments = _branch(Payment.objects.filter(status=Payment.Status.CONFIRMED), branch)
        orders = _branch(SalesOrder.objects.all(), branch)
        prod = _branch(ProductionOrder.objects.all(), branch)
        batches = StockBatch.objects.filter(status=StockBatch.Status.AVAILABLE, quantity__gt=0)
        if branch:
            batches = batches.filter(warehouse__branch=branch)
        six_months = (month_start - timedelta(days=160)).replace(day=1)
        trend = (invoices.filter(issue_date__gte=six_months).annotate(m=TruncMonth("issue_date")).values("m")
                 .annotate(sales=Sum("total")).order_by("m"))
        coll_trend = {r["m"]: r["c"] for r in payments.filter(payment_date__gte=six_months)
                      .annotate(m=TruncMonth("payment_date")).values("m").annotate(c=Sum("amount"))}
        top_products = (_branch(SalesOrder.objects.filter(status__in=["DELIVERED", "PARTIAL"], order_date__gte=month_start), branch)
                        .values("items__product__name").annotate(qty=Sum("items__delivered_quantity"), value=Sum("items__line_total"))
                        .order_by("-value")[:5])
        return {
            "sales_today": dsum(invoices.filter(issue_date=t), "total"),
            "sales_month": dsum(invoices.filter(issue_date__gte=month_start), "total"),
            "collections_month": dsum(payments.filter(payment_date__gte=month_start), "amount"),
            "receivables": dsum(invoices.filter(status__in=["UNPAID", "PARTIAL"]), F("total") - F("amount_paid")),
            "overdue_invoices": invoices.filter(status__in=["UNPAID", "PARTIAL"], due_date__lt=t).count(),
            "orders_pending_approval": orders.filter(status=SalesOrder.Status.SUBMITTED).count(),
            "orders_awaiting_dispatch": orders.filter(status=SalesOrder.Status.APPROVED).count(),
            "production_in_progress": prod.filter(status=ProductionOrder.Status.IN_PROGRESS).count(),
            "units_produced_month": dsum(prod.filter(status="COMPLETED", actual_end__date__gte=month_start), "produced_quantity"),
            "active_trips": _branch(DeliveryTrip.objects.filter(status=DeliveryTrip.Status.IN_TRANSIT), branch).count(),
            "low_stock_items": len(ReportService.stock_levels(branch=branch, low_only=True)),
            "expiring_batches_30d": batches.filter(expiry_date__range=(t, t + timedelta(days=30))).count(),
            "inventory_value": q2(dsum(batches, F("quantity") * F("unit_cost"))),
            "sales_trend": [{"month": r["m"].strftime("%b %Y"), "sales": r["sales"], "collections": coll_trend.get(r["m"], D0)} for r in trend],
            "top_products": [{"name": r["items__product__name"], "quantity": r["qty"], "value": r["value"]} for r in top_products if r["items__product__name"]],
        }

    @staticmethod
    def sales(start, end, branch=None):
        inv = _branch(Invoice.objects.exclude(status=Invoice.Status.VOID).filter(issue_date__range=(start, end)), branch)
        orders = _branch(SalesOrder.objects.filter(status__in=["DELIVERED", "PARTIAL"], order_date__range=(start, end)), branch)
        return {
            "period": {"start": start, "end": end},
            "invoiced": dsum(inv, "total"), "net_sales": dsum(inv, F("subtotal") - F("discount_amount")),
            "vat": dsum(inv, "vat_amount"), "invoice_count": inv.count(),
            "cost_of_goods": dsum(orders, "cost_of_goods"),
            "by_day": list(inv.annotate(d=TruncDate("issue_date")).values("d").annotate(total=Sum("total")).order_by("d")),
            "by_customer_type": list(inv.values("customer__customer_type").annotate(total=Sum("total"), count=Count("id")).order_by("-total")),
            "by_product": list(orders.values("items__product__sku", "items__product__name")
                               .annotate(quantity=Sum("items__delivered_quantity"), value=Sum("items__line_total")).order_by("-value")[:20]),
            "top_customers": list(inv.values("customer__customer_code", "customer__business_name").annotate(total=Sum("total")).order_by("-total")[:10]),
        }

    @staticmethod
    def production(start, end, branch=None):
        orders = _branch(ProductionOrder.objects.filter(status="COMPLETED", actual_end__date__range=(start, end)), branch)
        downtime = MachineDowntime.objects.filter(start_time__date__range=(start, end))
        if branch:
            downtime = downtime.filter(production_line__branch=branch)
        by_line = []
        for row in orders.values("production_line__code", "production_line__name").annotate(
                planned=Sum("planned_quantity"), produced=Sum("produced_quantity"), rejected=Sum("rejected_quantity"),
                cost=Sum("total_material_cost"), runs=Count("id")):
            mins = sum(d.duration_minutes for d in downtime.filter(production_line__code=row["production_line__code"]))
            total = (row["produced"] or 0) + (row["rejected"] or 0)
            row.update(downtime_minutes=round(mins, 1),
                       yield_percent=round(float(row["produced"] / total * 100), 2) if total else 0,
                       plan_attainment=round(float(row["produced"] / row["planned"] * 100), 2) if row["planned"] else 0)
            by_line.append(row)
        planned, produced, rejected = dsum(orders, "planned_quantity"), dsum(orders, "produced_quantity"), dsum(orders, "rejected_quantity")
        return {
            "period": {"start": start, "end": end}, "orders_completed": orders.count(),
            "planned": planned, "produced": produced, "rejected": rejected,
            "yield_percent": round(float(produced / (produced + rejected) * 100), 2) if produced + rejected else 0,
            "plan_attainment": round(float(produced / planned * 100), 2) if planned else 0,
            "material_cost": dsum(orders, "total_material_cost"),
            "by_line": by_line,
            "by_product": list(orders.values("product__sku", "product__name").annotate(produced=Sum("produced_quantity"), cost=Sum("total_material_cost")).order_by("-produced")),
            "downtime_by_reason": [{"reason": r, "minutes": round(sum(d.duration_minutes for d in downtime.filter(reason=r)), 1)}
                                   for r in downtime.values_list("reason", flat=True).distinct()],
        }

    @staticmethod
    def inventory(branch=None, warehouse=None):
        rows = ReportService.stock_levels(branch=branch, warehouse=warehouse)
        by_type = {}
        for r in rows:
            by_type[r["product_type"]] = by_type.get(r["product_type"], D0) + r["stock_value"]
        t = today()
        batches = StockBatch.objects.filter(status=StockBatch.Status.AVAILABLE, quantity__gt=0, expiry_date__lte=t + timedelta(days=60))
        if branch:
            batches = batches.filter(warehouse__branch=branch)
        if warehouse:
            batches = batches.filter(warehouse=warehouse)
        return {
            "total_value": q2(sum((r["stock_value"] for r in rows), D0)),
            "by_type": [{"product_type": k, "value": v} for k, v in by_type.items()],
            "items": [r for r in rows if r["on_hand"]],
            "low_stock": [r for r in rows if r["is_low"]],
            "expiring_soon": list(batches.order_by("expiry_date").values("batch_no", "product__name", "warehouse__name", "quantity", "expiry_date")[:50]),
        }

    @staticmethod
    def ar_aging(branch=None):
        t = today()
        result = {}
        for inv in _branch(Invoice.objects.filter(status__in=["UNPAID", "PARTIAL"]), branch).select_related("customer"):
            c = result.setdefault(inv.customer_id, {"customer_id": str(inv.customer_id), "customer_code": inv.customer.customer_code,
                                                    "customer": inv.customer.business_name, "current": D0, "d1_30": D0,
                                                    "d31_60": D0, "d61_90": D0, "d90_plus": D0, "total": D0})
            days = (t - inv.due_date).days
            bucket = "current" if days <= 0 else "d1_30" if days <= 30 else "d31_60" if days <= 60 else "d61_90" if days <= 90 else "d90_plus"
            c[bucket] += inv.balance
            c["total"] += inv.balance
        rows = sorted(result.values(), key=lambda r: r["total"], reverse=True)
        totals = {k: sum((r[k] for r in rows), D0) for k in ("current", "d1_30", "d31_60", "d61_90", "d90_plus", "total")}
        return {"rows": rows, "totals": totals}

    @staticmethod
    def branches(start, end):
        out = []
        for b in Branch.objects.filter(is_active=True):
            out.append({
                "branch_id": str(b.id), "code": b.code, "name": b.name, "type": b.branch_type,
                "sales": dsum(Invoice.objects.exclude(status="VOID").filter(branch=b, issue_date__range=(start, end)), "total"),
                "collections": dsum(Payment.objects.filter(branch=b, status="CONFIRMED", payment_date__range=(start, end)), "amount"),
                "units_produced": dsum(ProductionOrder.objects.filter(branch=b, status="COMPLETED", actual_end__date__range=(start, end)), "produced_quantity"),
                "expenses": dsum(Expense.objects.filter(branch=b, status="PAID", expense_date__range=(start, end)), "amount"),
                "receivables": dsum(Invoice.objects.filter(branch=b, status__in=["UNPAID", "PARTIAL"]), F("total") - F("amount_paid")),
                "trips": DeliveryTrip.objects.filter(branch=b, trip_date__range=(start, end)).count(),
                "stock_value": q2(dsum(StockBatch.objects.filter(warehouse__branch=b, status="AVAILABLE"), F("quantity") * F("unit_cost"))),
            })
        return out

    @staticmethod
    def reps(start, end, branch=None):
        reps = User.objects.filter(role=User.Role.SALES_REP, is_active=True)
        if branch:
            reps = reps.filter(branch=branch)
        out = []
        for rep in reps:
            orders = SalesOrder.objects.filter(sales_rep=rep, order_date__range=(start, end)).exclude(status="CANCELLED")
            delivered = orders.filter(status__in=["DELIVERED", "PARTIAL"])
            target = dsum(SalesTarget.objects.filter(sales_rep=rep, period_start__lte=end, period_end__gte=start), "target_amount")
            achieved = dsum(Invoice.objects.filter(sales_order__sales_rep=rep, issue_date__range=(start, end)).exclude(status="VOID"), "total")
            visits = CustomerVisit.objects.filter(sales_rep=rep, check_in_time__date__range=(start, end))
            out.append({
                "rep_id": str(rep.id), "name": rep.full_name, "branch": rep.branch.name if rep.branch else "",
                "orders": orders.count(), "delivered_orders": delivered.count(), "order_value": dsum(orders, "total"),
                "invoiced": achieved, "target": target,
                "achievement_percent": round(float(achieved / target * 100), 2) if target else None,
                "visits": visits.count(), "productive_visits": visits.filter(outcome="ORDER_TAKEN").count(),
                "customers": rep.customers.filter(is_active=True).count(),
            })
        return sorted(out, key=lambda r: r["invoiced"], reverse=True)

    @staticmethod
    def trial_balance(start, end, branch=None):
        lines = JournalLine.objects.filter(entry__status="POSTED", entry__date__range=(start, end))
        if branch:
            lines = lines.filter(entry__branch=branch)
        rows = list(lines.values("account__code", "account__name", "account__account_type")
                    .annotate(debit=Sum("debit"), credit=Sum("credit")).order_by("account__code"))
        for r in rows:
            r["balance"] = r["debit"] - r["credit"]
        return {"rows": rows, "total_debit": sum((r["debit"] for r in rows), D0), "total_credit": sum((r["credit"] for r in rows), D0)}

    @staticmethod
    def profit_loss(start, end, branch=None):
        lines = JournalLine.objects.filter(entry__status="POSTED", entry__date__range=(start, end))
        if branch:
            lines = lines.filter(entry__branch=branch)
        income = list(lines.filter(account__account_type="INCOME").values("account__code", "account__name")
                      .annotate(amount=Sum(F("credit") - F("debit"))).order_by("account__code"))
        expenses = list(lines.filter(account__account_type="EXPENSE").values("account__code", "account__name")
                        .annotate(amount=Sum(F("debit") - F("credit"))).order_by("account__code"))
        revenue = sum((r["amount"] for r in income), D0)
        cogs = sum((r["amount"] for r in expenses if r["account__code"] == ACC["COGS"]), D0)
        opex = sum((r["amount"] for r in expenses if r["account__code"] != ACC["COGS"]), D0)
        gross = revenue - cogs
        return {"period": {"start": start, "end": end}, "income": income, "expenses": expenses, "revenue": revenue,
                "cost_of_sales": cogs, "gross_profit": gross,
                "gross_margin_percent": round(float(gross / revenue * 100), 2) if revenue else 0,
                "operating_expenses": opex, "net_profit": gross - opex}
