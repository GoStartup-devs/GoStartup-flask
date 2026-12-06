####################################################################################
# CSC 3326                       Database Systems                        Fall 2026 #
#                                                                                  #
# One-step setup of GoStartup on a Windows PC.                                     #
#   1. Python virtual environment (.venv) + packages from requirements.txt         #
#   2. Connection test to the local PostgreSQL server                              #
#   3. Database "gostartup" (sample data) + matching functions and triggers        #
#   4. Copy "gostartup_dev" used by the test suites                                #
#   5. Local settings file .env                                                    #
#                                                                                  #
# Team 11, last updated: Dec 6, 2026                                               #
# Usage: double-click setup.cmd, or                                                #
#        powershell -ExecutionPolicy Bypass -File .\setup.ps1 [-PgUser postgres]   #
#        Options: -PgHost -PgPort -PgUser -DbName -Python -Psql                    #
#                 -SkipPython -SkipDatabase -NoDevCopy -Force                      #
####################################################################################

[CmdletBinding()]
param(
    [string]$PgHost = "localhost",
    [int]$PgPort = 5432,
    [string]$PgUser = "",
    [string]$DbName = "gostartup",
    [string]$Python = "",
    [string]$Psql = "",
    [switch]$SkipPython,
    [switch]$SkipDatabase,
    [switch]$NoDevCopy,
    [switch]$Force
)

# Native programs (python, psql) report problems through their exit code, which is
# checked after every call, so PowerShell itself must not stop on their messages.
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$SetupSql   = Join-Path $Root "database\ziad_belcadi_team_11_database_setup.sql"
$TriggerSql = Join-Path $Root "database\team_11_triggers_and_functions.sql"
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
$EnvFile    = Join-Path $Root ".env"
$script:PasswordWasSet = $false

# ---------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------

function Write-Step([string]$Number, [string]$Text) {
    Write-Host ""
    Write-Host "[$Number/5] $Text" -ForegroundColor Magenta
}

function Write-Ok([string]$Text)   { Write-Host "      OK   $Text" -ForegroundColor Green }
function Write-Info([string]$Text) { Write-Host "      $Text" }
function Write-Warn([string]$Text) { Write-Host "      NOTE $Text" -ForegroundColor Yellow }

function Clear-Password {
    if ($script:PasswordWasSet) { Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue }
}

function Stop-Setup([string]$Text) {
    Write-Host ""
    Write-Host "SETUP STOPPED: $Text" -ForegroundColor Red
    Clear-Password
    exit 1
}

function Confirm-Choice([string]$Question) {
    if ($Force) { return $true }
    $answer = Read-Host "      $Question [y/N]"
    return ($answer -match '^\s*(y|yes)\s*$')
}

function Find-Python {
    # Returns @(exe, extra args...) for the first Python 3.10+ found.
    $candidates = @()
    if ($Python) { $candidates += ,@($Python) }
    $candidates += ,@("python")
    $candidates += ,@("py", "-3")
    foreach ($candidate in $candidates) {
        $exe = $candidate[0]
        $extra = @()
        if ($candidate.Count -gt 1) { $extra = $candidate[1..($candidate.Count - 1)] }
        if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
        $version = & $exe @extra -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $version) { continue }
        if ([version]"$version" -ge [version]"3.10") { return ,$candidate }
        Write-Warn "$exe is Python $version; GoStartup needs 3.10 or newer."
    }
    return $null
}

function Find-Psql {
    if ($Psql) {
        if (Test-Path $Psql) { return (Resolve-Path $Psql).Path }
        Stop-Setup "psql was not found at '$Psql'."
    }
    $command = Get-Command psql -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    # Default install folders, newest PostgreSQL version first
    $folders = Get-ChildItem (Join-Path $env:ProgramFiles "PostgreSQL") -Directory -ErrorAction SilentlyContinue |
               Sort-Object { [int](($_.Name -replace '[^0-9]', '') + '0') } -Descending
    foreach ($folder in $folders) {
        $candidate = Join-Path $folder.FullName "bin\psql.exe"
        if (Test-Path $candidate) { return $candidate }
    }
    return $null
}

function Invoke-Psql([string]$Database, [string[]]$Arguments) {
    # -X: ignore any psqlrc, -w: never prompt (the password comes from PGPASSWORD)
    & $script:PsqlExe -X -w -h $PgHost -p $PgPort -U $PgUser -d $Database @Arguments
}

function Get-PsqlValue([string]$Database, [string]$Query) {
    $value = Invoke-Psql $Database @("-tAc", $Query)
    if ($LASTEXITCODE -ne 0) { return $null }
    return ("$value").Trim()
}

function Test-Database([string]$Name) {
    return ((Get-PsqlValue "postgres" "SELECT 1 FROM pg_database WHERE datname = '$Name'") -eq "1")
}

# ---------------------------------------------------------------------------------
# Checks on the arguments
# ---------------------------------------------------------------------------------

if ($DbName -notmatch '^[a-z_][a-z0-9_]*$') {
    Stop-Setup "-DbName must use lowercase letters, digits and underscores only."
}
if ($DbName -eq "gostartup") { $DevDbName = "gostartup_dev" } else { $DevDbName = "${DbName}_dev" }

Write-Host ""
Write-Host "GoStartup setup" -ForegroundColor Magenta
Write-Host "Folder: $Root"

# ---------------------------------------------------------------------------------
# 1. Python virtual environment
# ---------------------------------------------------------------------------------

Write-Step 1 "Python environment"
if ($SkipPython) {
    Write-Info "Skipped (-SkipPython)."
} else {
    if (-not (Test-Path $VenvPython)) {
        $py = Find-Python
        if (-not $py) {
            Stop-Setup "Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then run setup again."
        }
        $pyExe = $py[0]
        $pyExtra = @()
        if ($py.Count -gt 1) { $pyExtra = $py[1..($py.Count - 1)] }
        Write-Info "Creating .venv with: $($py -join ' ')"
        & $pyExe @pyExtra -m venv (Join-Path $Root ".venv")
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPython)) { Stop-Setup "Could not create the virtual environment .venv." }
    } else {
        Write-Info ".venv already exists, reusing it."
    }
    Write-Info "Installing packages from requirements.txt (Flask, psycopg, python-dotenv)..."
    & $VenvPython -m pip install --disable-pip-version-check -q -r (Join-Path $Root "requirements.txt")
    if ($LASTEXITCODE -ne 0) { Stop-Setup "pip could not install the packages (check your internet connection)." }
    $pyVersion = & $VenvPython -c "import sys; print(sys.version.split()[0])"
    Write-Ok "Python $pyVersion with the GoStartup packages is ready in .venv"
}

# ---------------------------------------------------------------------------------
# 2. PostgreSQL connection
# ---------------------------------------------------------------------------------

Write-Step 2 "PostgreSQL connection"
$script:PsqlExe = Find-Psql
if (-not $script:PsqlExe) {
    Stop-Setup "psql was not found. Install PostgreSQL from https://www.postgresql.org/download/windows/ or pass -Psql 'C:\path\to\psql.exe'."
}
Write-Info "psql: $script:PsqlExe"

if (-not $PgUser) {
    $typed = Read-Host "      PostgreSQL user name (press Enter for 'postgres')"
    if ($typed) { $PgUser = $typed.Trim() } else { $PgUser = "postgres" }
}
if ($env:PGPASSWORD) {
    Write-Info "Using the password already set in the PGPASSWORD environment variable."
} else {
    $secure = Read-Host "      PostgreSQL password for user '$PgUser'" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { $env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
    $script:PasswordWasSet = $true
}
$env:PGCLIENTENCODING = "UTF8"
$env:PGOPTIONS = "-c client_min_messages=warning"   # hide harmless NOTICE lines

$serverVersion = Get-PsqlValue "postgres" "SHOW server_version"
if (-not $serverVersion) {
    Stop-Setup "Could not connect to PostgreSQL at ${PgHost}:$PgPort as '$PgUser'. Check that the server is running and the user name and password are right."
}
Write-Ok "Connected to PostgreSQL $serverVersion at ${PgHost}:$PgPort as '$PgUser'"

$canCreate = Get-PsqlValue "postgres" "SELECT rolcreatedb OR rolsuper FROM pg_roles WHERE rolname = current_user"
if ($canCreate -ne "t" -and -not $SkipDatabase) {
    Stop-Setup "User '$PgUser' is not allowed to create databases. Run setup with -PgUser postgres, or ask for the CREATEDB privilege."
}

# ---------------------------------------------------------------------------------
# 3. Database + matching functions and triggers
# ---------------------------------------------------------------------------------

Write-Step 3 "Database '$DbName'"
if ($SkipDatabase) {
    Write-Info "Skipped (-SkipDatabase)."
} else {
    $createDb = $true
    if (Test-Database $DbName) {
        Write-Warn "Database '$DbName' already exists."
        $createDb = Confirm-Choice "Re-create it? This DELETES everything in it and reloads the sample data."
        if (-not $createDb) { Write-Info "Keeping the existing database; only the functions and triggers are (re)installed." }
    }

    if ($createDb) {
        $sqlToRun = $SetupSql
        $tempSql = $null
        if ($DbName -ne "gostartup") {
            # Same script, pointed at another database name
            $text = [IO.File]::ReadAllText($SetupSql)
            $text = $text.Replace("DROP DATABASE IF EXISTS gostartup;", "DROP DATABASE IF EXISTS $DbName;")
            $text = $text.Replace("CREATE DATABASE gostartup;", "CREATE DATABASE $DbName;")
            $text = $text.Replace("\c gostartup", "\c $DbName")
            $tempSql = Join-Path ([IO.Path]::GetTempPath()) "gostartup_setup_$DbName.sql"
            [IO.File]::WriteAllText($tempSql, $text, (New-Object Text.UTF8Encoding $false))
            $sqlToRun = $tempSql
        }
        Write-Info "Creating '$DbName' and loading the sample data (about 33,000 rows, takes a few seconds)..."
        Invoke-Psql "postgres" @("-q", "-v", "ON_ERROR_STOP=1", "-f", $sqlToRun)
        $code = $LASTEXITCODE
        if ($tempSql) { Remove-Item $tempSql -ErrorAction SilentlyContinue }
        if ($code -ne 0) {
            Stop-Setup "The database script failed (see the message above). If it says the database is being accessed by other users, stop the GoStartup server and close pgAdmin/psql sessions on '$DbName', then run setup again."
        }
        $students = Get-PsqlValue $DbName "SELECT count(*) FROM student"
        Write-Ok "Database '$DbName' created with $students students"
    }

    Write-Info "Installing the matching functions, triggers and indexes..."
    Invoke-Psql $DbName @("-q", "-v", "ON_ERROR_STOP=1", "-f", $TriggerSql)
    if ($LASTEXITCODE -ne 0) { Stop-Setup "The triggers script failed (see the message above)." }
    $triggers = Get-PsqlValue $DbName "SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal"
    Write-Ok "$triggers triggers installed in '$DbName'"
}

# ---------------------------------------------------------------------------------
# 4. Copy used by the test suites
# ---------------------------------------------------------------------------------

Write-Step 4 "Test copy '$DevDbName'"
if ($SkipDatabase -or $NoDevCopy) {
    Write-Info "Skipped."
} else {
    $makeCopy = $true
    if (Test-Database $DevDbName) {
        $makeCopy = Confirm-Choice "Database '$DevDbName' already exists. Replace it with a fresh copy of '$DbName'?"
    }
    if ($makeCopy) {
        Invoke-Psql "postgres" @("-q", "-c", "DROP DATABASE IF EXISTS $DevDbName")
        if ($LASTEXITCODE -eq 0) { Invoke-Psql "postgres" @("-q", "-c", "CREATE DATABASE $DevDbName TEMPLATE $DbName") }
        if ($LASTEXITCODE -ne 0) {
            Write-Warn "Could not create '$DevDbName' (is someone connected to '$DbName'?). The app works without it; only the test suites need it."
        } else {
            Write-Ok "'$DevDbName' created (the test suites only ever write to this copy)"
        }
    } else {
        Write-Info "Keeping the existing '$DevDbName'."
    }
}

# ---------------------------------------------------------------------------------
# 5. Settings file .env
# ---------------------------------------------------------------------------------

Write-Step 5 "Settings file .env"
$writeEnv = $true
if (Test-Path $EnvFile) {
    $writeEnv = Confirm-Choice ".env already exists. Overwrite it with the settings used now?"
}
if ($writeEnv) {
    $bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $secretKey = -join ($bytes | ForEach-Object { $_.ToString("x2") })
    # Double-quoted value: escape backslashes and double quotes for python-dotenv
    $passwordValue = ("$env:PGPASSWORD").Replace('\', '\\').Replace('"', '\"')
    $lines = @(
        "# Local settings written by setup.ps1. This file is ignored by git: never commit it.",
        "DB_HOST=$PgHost",
        "DB_PORT=$PgPort",
        "DB_NAME=$DbName",
        "DB_USER=$PgUser",
        "DB_PASSWORD=`"$passwordValue`"",
        "SECRET_KEY=$secretKey"
    )
    # UTF-8 without BOM, so python-dotenv reads the first key correctly
    [IO.File]::WriteAllText($EnvFile, (($lines -join "`r`n") + "`r`n"), (New-Object Text.UTF8Encoding $false))
    Write-Ok ".env written (DB_NAME=$DbName, DB_USER=$PgUser)"
} else {
    Write-Info "Keeping the existing .env."
}

# ---------------------------------------------------------------------------------
# Final check: connect the way the app does (settings from .env)
# ---------------------------------------------------------------------------------

Clear-Password
Write-Host ""
Write-Host "Final check" -ForegroundColor Magenta
if (Test-Path $VenvPython) {
    # Only single quotes inside: Windows PowerShell 5.1 does not escape double quotes
    # in arguments passed to programs.
    $check = @'
import psycopg, config
c = config.Config
try:
    with psycopg.connect(host=c.DB_HOST, port=c.DB_PORT, dbname=c.DB_NAME, user=c.DB_USER,
                         password=c.DB_PASSWORD, connect_timeout=5) as conn:
        students = conn.execute('SELECT count(*) FROM student').fetchone()[0]
        triggers = conn.execute('SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal').fetchone()[0]
    print('      OK   the app connects to %s as %s: %d students, %d triggers' % (c.DB_NAME, c.DB_USER, students, triggers))
except Exception as e:
    print('      FAIL the app could not connect with the settings in .env: %s' % e)
    raise SystemExit(1)
'@
    & $VenvPython -c $check
    if ($LASTEXITCODE -ne 0) { Stop-Setup "Fix the values in .env (notepad .env), then run setup again." }
} else {
    Write-Warn "No .venv found, so the connection check was skipped."
}

Write-Host ""
Write-Host "GoStartup is ready." -ForegroundColor Green
Write-Host "Start it with:   .\.venv\Scripts\python.exe run.py"
Write-Host "Then open:       http://127.0.0.1:5000   (demo accounts are listed on the sign-in page)"
Write-Host "Phone on Wi-Fi:  .\.venv\Scripts\python.exe run.py --lan"
exit 0
