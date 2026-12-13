# KiwandaOne ERP

**Manufacturing & Distribution ERP for beverage, food and FMCG manufacturers in Kenya and East Africa.**

KiwandaOne ("one factory system") covers the full value chain of a Coca-Cola-type bottler or FMCG producer:

| Module | What it covers |
|---|---|
| Production | Production lines, Bills of Materials (BOM), production plans, production orders, material consumption (FEFO), quality checks, machine downtime |
| Materials & Products | Raw materials, packaging, semi-finished and finished goods, units of measure, categories, price lists |
| Warehouse & Inventory | Multi-warehouse stock, batches with expiry, FEFO issuing, stock movements, inter-branch transfers, adjustments |
| Procurement | Suppliers, purchase orders, goods received notes (GRN), supplier bills & payments |
| Distribution & Fleet | Vehicles, drivers, delivery trips, proof of delivery, empties (crates/bottles) collection, fuel logs, maintenance |
| Sales | Routes, sales reps, customer visits (GPS check-in), sales orders with credit-limit checks, sales targets |
| Customers | Distributors, wholesalers, supermarkets, retailers, HORECA, key accounts; credit limits, statements, empties balance |
| Finance | Chart of accounts, double-entry journals (auto-posted), invoices (KRA eTIMS-ready), receipts (Cash / M-Pesa / Bank / Cheque), M-Pesa STK Push, expenses |
| Reporting | Dashboard KPIs, sales, production efficiency, inventory valuation, AR aging, branch performance, rep performance, trial balance, P&L |

Target: Kenyan / East African market — KES currency, 16% VAT, M-Pesa (Daraja), KRA PIN, Africa/Nairobi timezone.

---

## Tech stack

| Layer | Stack |
|---|---|
| Backend | Django 5, Django REST Framework, SimpleJWT, django-filter, django-cors-headers, PostgreSQL |
| Frontend | React 18 + Vite, React Router v6, Axios, Bootstrap Icons (CDN), custom CSS design system (no Bootstrap classes) |
| Architecture | Single Django app `api`, UUID primary keys (`BaseModel`), soft delete (`SoftDeleteManager`), business logic in `services.py` |

---

## Roles

Role-based system. **ADMIN can do everything.** Non-admin users are scoped to their branch; sales reps and drivers are further scoped to their own records.

| Role | Main access |
|---|---|
| `ADMIN` | Everything, all branches, user management, settings |
| `GENERAL_MANAGER` | Read everything, approve plans/orders/expenses, all reports |
| `PRODUCTION_MANAGER` | Production lines, BOMs, plans, production orders, downtime |
| `QUALITY_OFFICER` | Quality checks, batch quarantine/release |
| `WAREHOUSE_MANAGER` | Warehouses, stock, transfers, adjustments, GRNs |
| `PROCUREMENT_OFFICER` | Suppliers, purchase orders, GRNs |
| `SALES_MANAGER` | Customers, routes, all sales orders, targets, sales reports |
| `SALES_REP` | Own customers, own orders, own visits, own targets |
| `DISTRIBUTION_MANAGER` | Vehicles, drivers, trips, deliveries, fuel, maintenance |
| `DRIVER` | Own trips and deliveries (proof of delivery, empties, cash collected) |
| `ACCOUNTANT` | Chart of accounts, journals, invoices, payments, supplier bills, expenses, financial reports |

---

## Full project structure

```
kiwandaone/
├── README.md
│
├── backend/
│   ├── manage.py
│   ├── requirements.txt
│   ├── .env                          # SECRET_KEY, DB_*, MPESA_* (not committed)
│   ├── kiwanda/                      # Django project
│   │   ├── __init__.py
│   │   ├── settings.py
│   │   ├── urls.py                   # main urls → /api/ + /admin/
│   │   ├── asgi.py
│   │   └── wsgi.py
│   └── api/                          # the ONE application
│       ├── __init__.py
│       ├── admin.py
│       ├── apps.py
│       ├── models.py                 # all models (users, branches, products, stock, production,
│       │                             #   procurement, sales, distribution, finance, notifications)
│       ├── services.py               # business logic: numbering, FEFO stock, production,
│       │                             #   sales, distribution, invoicing, payments, M-Pesa, reports
│       ├── serializers.py            # DRF serializers (nested writable line items)
│       ├── views.py                  # ViewSets, role permissions, report endpoints
│       ├── pagination.py             # StandardPagination (?page_size=)
│       ├── urls.py                   # app urls (DefaultRouter + auth + reports + M-Pesa)
│       ├── management/
│       │   └── commands/
│       │       └── seed_data.py      # Kenyan seed data (branches, products, customers, accounts)
│       └── migrations/
│
└── frontend/
    ├── index.html                    # Bootstrap Icons CDN + Google Fonts
    ├── package.json
    ├── vite.config.js
    ├── .env                          # VITE_API_URL=http://127.0.0.1:8000/api
    └── src/
        ├── main.jsx
        ├── App.jsx                   # AuthProvider, routes, role guards
        ├── styles/
        │   └── main.css              # design tokens + layout + shared UI classes
        ├── services/
        │   └── api.js                # Axios instance, JWT refresh, ALL endpoints, normalizeList
        ├── components/
        │   ├── AppLayout.jsx
        │   ├── Sidebar.jsx             # NAV_GROUPS + role rules (App.jsx routes use the same list)
        │   ├── Navbar.jsx
        │   └── PagePlaceholder.jsx     # temporary body for pages not built yet
        └── pages/
            ├── auth/Login.jsx
            ├── Dashboard.jsx
            ├── Profile.jsx
            ├── NotFound.jsx
            ├── NoAccess.jsx
            ├── production/   ProductionOrders, ProductionPlans, BOMs, ProductionLines, QualityChecks, Downtime
            ├── inventory/    StockLevels, Batches, StockMovements, StockTransfers, StockAdjustments,
            │                 Warehouses, Products, Categories
            ├── procurement/  PurchaseOrders, GRNs, Suppliers
            ├── sales/        SalesOrders, Customers, SalesRoutes, CustomerVisits, SalesTargets, PriceLists
            ├── distribution/ Trips, Deliveries, Vehicles, Drivers, FuelLogs, Maintenance
            ├── finance/      Invoices, Payments, Expenses, SupplierBills, SupplierPayments,
            │                 JournalEntries, Accounts
            ├── reports/      SalesReport, ProductionReport, InventoryReport, ARAging,
            │                 RepPerformance, BranchPerformance, ProfitLoss, TrialBalance
            └── admin/        Users, Branches, AuditLog
```

---

## API overview (`/api/`)

| Area | Endpoints |
|---|---|
| Auth | `auth/login/`, `auth/refresh/`, `auth/me/`, `auth/change-password/` |
| Admin | `users/`, `branches/`, `audit-logs/`, `notifications/` |
| Catalog | `uoms/`, `categories/`, `products/`, `price-lists/` |
| Procurement | `suppliers/`, `purchase-orders/` (`approve`, `cancel`), `grns/` (`post`) |
| Inventory | `warehouses/`, `stock-batches/` (`expiring`, `quarantine`, `release`), `stock-movements/`, `stock-transfers/` (`dispatch`, `receive`), `stock-adjustments/` (`approve`, `reject`), `inventory/levels/` |
| Production | `production-lines/`, `boms/` (`requirements`), `production-plans/` (`approve`, `generate_orders`), `production-orders/` (`check_materials`, `release`, `start`, `complete`, `cancel`), `quality-checks/`, `downtime/` |
| Sales | `routes/`, `customers/` (`statement`), `sales-orders/` (`submit`, `approve`, `cancel`), `customer-visits/` (`check_out`), `sales-targets/` |
| Distribution | `vehicles/`, `drivers/`, `trips/` (`start`, `complete`), `deliveries/` (`complete`, `fail`), `fuel-logs/`, `maintenance/` |
| Finance | `accounts/`, `journal-entries/` (`post`), `invoices/`, `payments/`, `supplier-bills/`, `supplier-payments/`, `expense-categories/`, `expenses/` (`approve`, `reject`, `pay`), `mpesa/stk-push/`, `mpesa/callback/` |
| Reports | `reports/dashboard/`, `reports/sales/`, `reports/production/`, `reports/inventory/`, `reports/ar-aging/`, `reports/branches/`, `reports/reps/`, `reports/trial-balance/`, `reports/profit-loss/` |

All list endpoints are paginated (`{count, next, previous, results}`); the frontend's `normalizeList()` unwraps them. Most lists support `?search=`, `?ordering=` and field filters (e.g. `?status=APPROVED&branch=<uuid>`).

---

## Core business flows

1. **Procure → Receive**: PO (draft → approved) → GRN posted → stock batches created → supplier bill + journal (Dr Inventory / Cr Accounts Payable).
2. **Plan → Produce**: Production plan approved → production orders generated → materials checked → released → started → completed: raw materials consumed FEFO, finished-goods batch created at actual cost, journal (Dr FG Inventory / Cr Raw Materials).
3. **Sell → Deliver → Bill**: Sales order (rep/office) → submitted → approved (credit-limit check) → loaded on a delivery trip → trip started (stock issued FEFO, COGS posted) → delivery completed (POD, empties, cash) → invoice raised (Dr AR / Cr Sales / Cr VAT).
4. **Collect**: Payment (Cash / M-Pesa STK / Bank / Cheque) → allocated to oldest unpaid invoices → journal (Dr Cash|M-Pesa|Bank / Cr AR).

---

## Backend setup (Windows / PostgreSQL)

```bash
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

`requirements.txt`
```
Django>=5.0
djangorestframework>=3.15
djangorestframework-simplejwt>=5.3
django-filter>=24.2
django-cors-headers>=4.3
psycopg[binary]>=3.1
python-dotenv>=1.0
requests>=2.31
```

Create the database in SQL Shell (psql):
```sql
CREATE DATABASE kiwandaone_db;
```

Key `settings.py` entries:
```python
INSTALLED_APPS += ["rest_framework", "rest_framework_simplejwt", "django_filters", "corsheaders", "api"]
MIDDLEWARE.insert(0, "corsheaders.middleware.CorsMiddleware")
AUTH_USER_MODEL = "api.User"
TIME_ZONE = "Africa/Nairobi"
CORS_ALLOWED_ORIGINS = ["http://localhost:5173"]

DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": os.getenv("DB_NAME", "kiwandaone_db"),
    "USER": os.getenv("DB_USER", "postgres"),
    "PASSWORD": os.getenv("DB_PASSWORD", ""),
    "HOST": os.getenv("DB_HOST", "localhost"),
    "PORT": os.getenv("DB_PORT", "5432"),
}}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "api.pagination.StandardPagination",   # supports ?page_size=
}

from datetime import timedelta
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(hours=8),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
}

# M-Pesa (Daraja)
MPESA_ENV = os.getenv("MPESA_ENV", "sandbox")
MPESA_CONSUMER_KEY = os.getenv("MPESA_CONSUMER_KEY", "")
MPESA_CONSUMER_SECRET = os.getenv("MPESA_CONSUMER_SECRET", "")
MPESA_SHORTCODE = os.getenv("MPESA_SHORTCODE", "174379")
MPESA_PASSKEY = os.getenv("MPESA_PASSKEY", "")
MPESA_CALLBACK_URL = os.getenv("MPESA_CALLBACK_URL", "")
```

```bash
python manage.py makemigrations api
python manage.py migrate
python manage.py createsuperuser      # then set role=ADMIN in /admin or shell
python manage.py runserver
```

## Frontend setup

```bash
npm create vite@latest frontend -- --template react
cd frontend
npm install axios react-router-dom
npm run dev
```

`.env`
```
VITE_API_URL=http://127.0.0.1:8000/api
```
