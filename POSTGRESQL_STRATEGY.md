# DivyaSeva — Commercial PostgreSQL Architecture, Concurrency & Backup Strategy
**Document Version:** 1.0  
**Phase:** Phase 2 — Development Foundation (PostgreSQL Architecture Mandate)  
**Date:** November 20, 2026  
**Auditor / Architect:** Antigravity Engineering Team  

---

## 1. Commercial Database Architecture Mandate

DivyaSeva is a genuine commercial business owned and operated by the business founder (client's uncle) handling sacred religious bookings and real-money financial transactions. To ensure enterprise-grade data durability, ACID compliance, referential integrity, and rigorous audit trails, **PostgreSQL is the exclusive database across all environments**.

- **Local Development:** PostgreSQL 18.6 on Windows (`localhost:5432`).
- **Production Environment:** Managed PostgreSQL service (e.g., Render Managed PostgreSQL, Supabase, or AWS RDS) with SSL termination, automated daily point-in-time recovery, and connection health checks.
- **Strict Configuration Enforcement:** `config/settings.py` strictly mandates `django.db.backends.postgresql`. SQLite fallback has been completely disabled; Django will throw an explicit `ImproperlyConfigured` exception if `DATABASE_URL` is missing or configured with any non-PostgreSQL engine.

---

## 2. Environment Configuration Matrix

Database connection parameters are strictly loaded from environment variables and never committed to source control:

| Parameter | Local Development (`.env`) | Production (`Render Environment`) |
| :--- | :--- | :--- |
| **Engine** | `django.db.backends.postgresql` | `django.db.backends.postgresql` |
| **Connection URL** | `postgresql://postgres:<password>@localhost:5432/divyaseva` | `postgresql://<user>:<secret>@<host>:<port>/<dbname>?sslmode=require` |
| **Connection Pooling** | `conn_max_age = 600` | `conn_max_age = 600` |
| **Health Checks** | `conn_health_checks = True` | `conn_health_checks = True` |
| **SSL Mode** | `prefer` (local) | `require` (strictly enforced HTTPS/SSL) |

---

## 3. High-Concurrency Transactions & Row-Level Locking

In a commercial devotional platform, multiple devotees may simultaneously attempt to book the last remaining Archana slot on an auspicious festival day, or book the same priest for a morning Griha Pravesha. 

To eliminate race conditions, double-bookings, and quota violations, DivyaSeva employs **PostgreSQL Row-Level Locking (`FOR UPDATE`)** inside atomic transactions.

### 3.1 Division A: Temple Seva Availability Lock Pattern
```python
from django.db import transaction
from django.core.exceptions import ValidationError
from datetime import timedelta
from django.utils import timezone
from .models import TempleSevaAvailability, Booking, TempleSevaBookingDetail

@transaction.atomic
def reserve_temple_seva(temple_seva, devotee_user, selected_date, sankalpa_data):
    """
    Acquires an exclusive row-level lock on the daily availability quota record.
    Other concurrent transactions attempting to read this specific row must wait
    until this transaction commits, guaranteeing zero overselling.
    """
    # PostgreSQL 'SELECT ... FOR UPDATE' row lock:
    availability = TempleSevaAvailability.objects.select_for_update().get(
        temple_seva=temple_seva,
        date=selected_date
    )

    if not availability.is_open or availability.booked_count >= availability.max_bookings:
        raise ValidationError("This Seva is fully booked for the selected date.")

    # Temporarily increment quota hold
    availability.booked_count += 1
    availability.save()

    # Create master booking with 15-minute temporary reservation lock
    booking = Booking.objects.create(
        customer=devotee_user,
        division='TEMPLE_SEVA',
        city=temple_seva.temple.city,
        service_date=selected_date,
        base_amount=temple_seva.base_price,
        total_amount=temple_seva.base_price,
        payment_status='PENDING',
        fulfilment_status='CONFIRMED',
        reservation_expires_at=timezone.now() + timedelta(minutes=15)
    )

    TempleSevaBookingDetail.objects.create(
        booking=booking,
        temple_seva=temple_seva,
        primary_devotee_name=sankalpa_data['primary_devotee_name'],
        gotra=sankalpa_data['gotra'],
        nakshatra=sankalpa_data['nakshatra'],
        rashi=sankalpa_data['rashi']
    )

    return booking
```

### 3.2 Division B: Priest Availability Anti-Collision Lock Pattern
```python
@transaction.atomic
def assign_priest_to_booking(booking, priest, date, start_time):
    """
    Locks the priest's schedule slot using row-level locking to prevent
    duplicate assignments across simultaneous booking requests.
    """
    slot = PriestAvailability.objects.select_for_update().get(
        priest=priest,
        date=date,
        start_time=start_time
    )

    if slot.is_booked:
        raise ValidationError("Priest is already assigned or unavailable for this slot.")

    slot.is_booked = True
    slot.save()

    BookingAssignment.objects.create(
        booking=booking,
        priest=priest,
        status='ASSIGNED'
    )
```

---

## 4. Referential Integrity & Historical Record Protection

1. **Strict `on_delete=models.PROTECT` Enforcement:**
   - Deleting a `Temple`, `TempleSeva`, `HomePooja`, `Priest`, `City`, or `User` will be blocked by PostgreSQL foreign key constraints if associated with historical `Booking` or `Payment` records.
   - Commercial history is legally and financially permanent.
2. **Immutable Price Snapshots:**
   - Catalog prices may change periodically as temple trusts or priest councils revise dakshina.
   - Every `Booking` records `base_amount`, `extra_amount`, and `total_amount` as literal decimals at checkout time, preserving original receipts permanently.
3. **Audit Logging:**
   - All critical administrative actions (status changes, refunds, cancellations, manual reassignments) write an immutable entry to `AuditLog`.

---

## 5. Automated Database Backups & Disaster Recovery

### 5.1 Backup Strategy Overview
- **Frequency:** Automated daily full backups; point-in-time transaction log (WAL) archiving in production.
- **Format:** Custom compressed binary format (`-F c`), enabling parallel restore and flexible object filtering.
- **Storage:** Local encrypted backup directory in development; off-site cloud bucket (AWS S3 / Cloudflare R2) in production with a 30-day retention policy.

### 5.2 PowerShell Automated Backup Script (`scripts/backup_db.ps1`)
```powershell
# DivyaSeva Automated PostgreSQL Backup Script
param(
    [string]$DbName = "divyaseva",
    [string]$DbUser = "postgres",
    [string]$DbHost = "localhost",
    [string]$DbPort = "5432",
    [string]$BackupDir = "C:\NEW DIVYASEVA\backups"
)

if (-not (Test-Path $BackupDir)) {
    New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
}

$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$BackupFile = "$BackupDir\${DbName}_backup_$Timestamp.dump"

Write-Host "Initiating PostgreSQL backup for $DbName..." -ForegroundColor Cyan

& "C:\Program Files\PostgreSQL\18\bin\pg_dump.exe" `
    -h $DbHost `
    -p $DbPort `
    -U $DbUser `
    -F c `
    -b `
    -v `
    -f $BackupFile $DbName

if ($LASTEXITCODE -eq 0) {
    Write-Host "Backup completed successfully: $BackupFile" -ForegroundColor Green
} else {
    Write-Host "Backup failed with exit code $LASTEXITCODE" -ForegroundColor Red
}
```

### 5.3 Disaster Recovery & Restoration Procedure (`scripts/restore_db.ps1`)
```powershell
# DivyaSeva Database Restoration Script
param(
    [Parameter(Mandatory=$true)]
    [string]$BackupFile,
    [string]$DbName = "divyaseva",
    [string]$DbUser = "postgres",
    [string]$DbHost = "localhost",
    [string]$DbPort = "5432"
)

if (-not (Test-Path $BackupFile)) {
    Write-Error "Backup file not found: $BackupFile"
    exit 1
}

Write-Host "WARNING: Restoring $BackupFile to database $DbName..." -ForegroundColor Yellow

& "C:\Program Files\PostgreSQL\18\bin\pg_restore.exe" `
    -h $DbHost `
    -p $DbPort `
    -U $DbUser `
    -d $DbName `
    -v `
    --clean `
    --if-exists `
    $BackupFile

if ($LASTEXITCODE -eq 0) {
    Write-Host "Database restoration completed successfully." -ForegroundColor Green
} else {
    Write-Host "Restoration encountered issues (exit code $LASTEXITCODE). Check logs." -ForegroundColor Red
}
```

### 5.4 Pre-Production Restoration Rehearsal Requirement
Before the commercial website goes live, the engineering team must:
1. Generate a test backup of the staging database.
2. Drop and recreate a clean rehearsal database (`divyaseva_rehearsal`).
3. Restore the backup using `pg_restore`.
4. Run `python manage.py test` against the restored database to verify schema and data integrity.

---

## 6. Current Local Status & Blocker Report

### 6.1 Audit Findings on This Machine
1. **PostgreSQL Installation:** Installed at `C:\Program Files\PostgreSQL\18\bin` (Version: `PostgreSQL 18.6`).
2. **Cluster Directory:** Initialized at `C:\Program Files\PostgreSQL\18\data`.
3. **Windows Service:** Registered in the system registry as `postgresql-x64-18`.
4. **Current Status:** **STOPPED**.
5. **Exact Blocker:**
   - Attempting to start the PostgreSQL server reveals a stale lock file left over from a previous shutdown:
     `FATAL: could not remove old lock file "postmaster.pid": Permission denied`
     `HINT: The file seems accidentally left over, but it could not be removed. Please remove the file by hand and try again.`
   - Because `C:\Program Files\PostgreSQL\18\data\postmaster.pid` is owned by the Windows Service Account / Administrator, non-elevated terminal processes cannot delete it or start the Windows service.

### 6.2 Action Required to Start Local PostgreSQL
To unblock the local PostgreSQL service, run the following commands in **Windows PowerShell (Run as Administrator)**:

```powershell
# Step 1: Remove the stale lock file left over from previous shutdown
Remove-Item "C:\Program Files\PostgreSQL\18\data\postmaster.pid" -Force -ErrorAction SilentlyContinue

# Step 2: Start the PostgreSQL 18 Windows service
Start-Service -Name "postgresql-x64-18"

# Step 3: Verify the service is running
Get-Service -Name "postgresql-x64-18"

# Step 4: Create the divyaseva database (if not already created)
& "C:\Program Files\PostgreSQL\18\bin\createdb.exe" -U postgres -h localhost -p 5432 divyaseva
```

Once the service is started and the database created, the local `.env` file should be updated with your actual local PostgreSQL password:
```text
DATABASE_URL=postgresql://postgres:<your_password>@localhost:5432/divyaseva
```
Then running `python manage.py migrate` will apply all migrations directly to PostgreSQL.
