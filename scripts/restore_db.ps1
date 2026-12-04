# DivyaSeva Commercial Automated Database Restoration Script
# Usage: .\scripts\restore_db.ps1 -BackupFile "C:\NEW DIVYASEVA\backups\divyaseva_backup_....dump"

param(
    [Parameter(Mandatory=$true)]
    [string]$BackupFile,
    [string]$DbName = "divyaseva",
    [string]$DbUser = "postgres",
    [string]$DbHost = "localhost",
    [string]$DbPort = "5432"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $BackupFile)) {
    Write-Error "Backup file does not exist: $BackupFile"
    exit 1
}

Write-Host "==========================================" -ForegroundColor Red
Write-Host " DIVYASEVA — DATABASE RESTORATION         " -ForegroundColor Red
Write-Host "==========================================" -ForegroundColor Red
Write-Host "Target Database: $DbName" -ForegroundColor Yellow
Write-Host "Target Host:     $DbHost:$DbPort" -ForegroundColor Yellow
Write-Host "Source Backup:   $BackupFile" -ForegroundColor Yellow
Write-Host ""
Write-Host "WARNING: This will clean existing database tables in $DbName and restore from backup." -ForegroundColor Yellow

$pgRestorePath = "C:\Program Files\PostgreSQL\18\bin\pg_restore.exe"
if (-not (Test-Path $pgRestorePath)) {
    $cmd = Get-Command pg_restore -ErrorAction SilentlyContinue
    if ($cmd) {
        $pgRestorePath = $cmd.Source
    } else {
        Write-Error "pg_restore.exe not found. Please verify PostgreSQL 18 installation."
        exit 1
    }
}

& $pgRestorePath `
    -h $DbHost `
    -p $DbPort `
    -U $DbUser `
    -d $DbName `
    -v `
    --clean `
    --if-exists `
    $BackupFile

if ($LASTEXITCODE -eq 0) {
    Write-Host "[SUCCESS] Database restoration completed successfully!" -ForegroundColor Green
} else {
    Write-Host "[WARNING] pg_restore exited with code $LASTEXITCODE. Check error messages above." -ForegroundColor Yellow
}
