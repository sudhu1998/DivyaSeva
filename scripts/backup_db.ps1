# DivyaSeva Commercial Automated Backup Script
# Usage: .\scripts\backup_db.ps1 [-DbName divyaseva] [-DbUser postgres]

param(
    [string]$DbName = "divyaseva",
    [string]$DbUser = "postgres",
    [string]$DbHost = "localhost",
    [string]$DbPort = "5432",
    [string]$BackupDir = "C:\NEW DIVYASEVA\backups"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $BackupDir)) {
    New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
}

$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$BackupFile = "$BackupDir\${DbName}_backup_$Timestamp.dump"

Write-Host "==========================================" -ForegroundColor Cyan
Write-Host " DIVYASEVA — POSTGRESQL DATABASE BACKUP   " -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host "Database: $DbName" -ForegroundColor Yellow
Write-Host "Host:     $DbHost:$DbPort" -ForegroundColor Yellow
Write-Host "User:     $DbUser" -ForegroundColor Yellow
Write-Host "Output:   $BackupFile" -ForegroundColor Yellow

$pgDumpPath = "C:\Program Files\PostgreSQL\18\bin\pg_dump.exe"
if (-not (Test-Path $pgDumpPath)) {
    $cmd = Get-Command pg_dump -ErrorAction SilentlyContinue
    if ($cmd) {
        $pgDumpPath = $cmd.Source
    } else {
        Write-Error "pg_dump.exe not found. Please verify PostgreSQL 18 installation."
        exit 1
    }
}

& $pgDumpPath `
    -h $DbHost `
    -p $DbPort `
    -U $DbUser `
    -F c `
    -b `
    -v `
    -f $BackupFile `
    $DbName

if ($LASTEXITCODE -eq 0) {
    $fileSize = (Get-Item $BackupFile).Length / 1KB
    Write-Host "[SUCCESS] Backup completed successfully! ($([math]::Round($fileSize, 2)) KB)" -ForegroundColor Green
    Write-Host "Backup Path: $BackupFile" -ForegroundColor Green
} else {
    Write-Host "[ERROR] pg_dump failed with exit code $LASTEXITCODE" -ForegroundColor Red
    exit $LASTEXITCODE
}
