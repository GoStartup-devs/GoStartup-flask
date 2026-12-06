####################################################################################
# CSC 3326                       Database Systems                        Fall 2026 #
#                                                                                  #
# One-step setup of GoStartup on a Windows PC.                                     #
#   1. Requirements: Python 3.10+ and PostgreSQL. If they are missing, the script  #
#      explains what it would install and asks for permission first (winget).      #
#   2. Python virtual environment (.venv) + packages from requirements.txt         #
#   3. Connection test to the PostgreSQL server                                    #
#   4. Database "gostartup" (sample data) + matching functions and triggers        #
#   5. Copy "gostartup_dev" used by the test suites                                #
#   6. Local settings file .env                                                    #
#                                                                                  #
# Team 11, last updated: Dec 6, 2026                                               #
# Usage: double-click setup.cmd, or                                                #
#        powershell -ExecutionPolicy Bypass -File .\setup.ps1 [-PgUser postgres]   #
#        Options: -PgHost -PgPort -PgUser -DbName -Python -Psql -CheckOnly         #
#                 -SkipPython -SkipDatabase -NoDevCopy -Force -InstallMissing      #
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
    [switch]$Force,           # "yes" to re-creating databases and .env (never installs programs)
    [switch]$InstallMissing,  # "yes" to installing missing Python/PostgreSQL without asking
    [switch]$CheckOnly        # only report what is installed, change nothing
)

# Native programs (python, psql, winget) report problems through their exit code,
# which is checked after every call, so PowerShell must not stop on their messages.
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$SetupSql   = Join-Path $Root "database\ziad_belcadi_team_11_database_setup.sql"
$TriggerSql = Join-Path $Root "database\team_11_triggers_and_functions.sql"
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
$EnvFile    = Join-Path $Root ".env"
$script:PasswordWasSet = $false

# Programs installed through winget when they are missing
$PythonPackage   = "Python.Python.3.13"
$PostgresPackage = "PostgreSQL.PostgreSQL.18"
$PythonUrl       = "https://www.python.org/downloads/windows/"
$PostgresUrl     = "https://www.postgresql.org/download/windows/"
$TotalSteps      = 6

# ---------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------

function Write-Step([string]$Number, [string]$Text) {
    Write-Host ""
    Write-Host "[$Number/$TotalSteps] $Text" -ForegroundColor Magenta
}

function Write-Ok([string]$Text)   { Write-Host "      OK   $Text" -ForegroundColor Green }
function Write-Info([string]$Text) { Write-Host "      $Text" }
function Write-Warn([string]$Text) { Write-Host "      NOTE $Text" -ForegroundColor Yellow }
function Write-Miss([string]$Text) { Write-Host "      MISSING $Text" -ForegroundColor Yellow }

function Clear-Password {
    if ($script:PasswordWasSet) { Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue }
}

function Stop-Setup([string]$Text) {
    Write-Host ""
    Write-Host "SETUP STOPPED: $Text" -ForegroundColor Red
    Clear-Password
    exit 1
}

function Test-Unattended {
    # CI services (GitHub Actions, Azure Pipelines, ...) set one of these; nobody can answer there
    return [bool]($env:CI -or $env:GITHUB_ACTIONS -or $env:TF_BUILD)
}

function Assert-CanAsk([string]$What) {
    if (Test-Unattended) {
        Stop-Setup "Setup would have to ask for $What, but it runs unattended (CI), where nobody can answer. Pass it as an option instead."
    }
}

function Confirm-Choice([string]$Question) {
    if ($Force) { return $true }
    Assert-CanAsk "an answer to: $Question (use -Force)"
    $answer = Read-Host "      $Question [y/N]"
    return ($answer -match '^\s*(y|yes)\s*$')
}

function Update-SessionPath {
    # Programs installed a moment ago are on the saved PATH, not yet on this window's PATH.
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$machine;$user"
}

function Find-Python {
    # Returns @(exe, extra args...) for the first Python 3.10+ found, or $null.
    $candidates = @()
    if ($Python) { $candidates += ,@($Python) }
    $candidates += ,@("python")
    $candidates += ,@("py", "-3")
    # Default install folders (per user, then all users), newest first
    $installed = @(Get-ChildItem (Join-Path $env:LOCALAPPDATA "Programs\Python\Python3*\python.exe") -ErrorAction SilentlyContinue) +
                 @(Get-ChildItem (Join-Path $env:ProgramFiles "Python3*\python.exe") -ErrorAction SilentlyContinue)
    foreach ($file in ($installed | Sort-Object { [int](($_.Directory.Name -replace '[^0-9]', '') + '0') } -Descending)) {
        $candidates += ,@($file.FullName)
    }
    foreach ($candidate in $candidates) {
        $exe = $candidate[0]
        $extra = @()
        if ($candidate.Count -gt 1) { $extra = $candidate[1..($candidate.Count - 1)] }
        if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
        # The Microsoft Store "python" shortcut exits with 9009 when Python is not installed
        $version = & $exe @extra -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $version) { continue }
        if ([version]"$version" -ge [version]"3.10") { return ,$candidate }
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

function Test-PortInUse([int]$Port) {
    $listening = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    return [bool]$listening
}

function Read-NewPostgresPassword {
    Write-Host ""
    Write-Info "Choose a password for the PostgreSQL administrator account 'postgres'."
    Write-Info "Write it down: you need it for pgAdmin/psql, and setup stores it in .env."
    Write-Info "Use 4-64 characters: letters, digits and  _ . - ! @ # + =  (no spaces or quotes)."
    Assert-CanAsk "a new PostgreSQL password (set PGPASSWORD and use -InstallMissing)"
    for ($try = 1; $try -le 3; $try++) {
        $first = Read-Host "      New 'postgres' password" -AsSecureString
        $second = Read-Host "      Type it again" -AsSecureString
        $plainFirst = ConvertTo-PlainText $first
        $plainSecond = ConvertTo-PlainText $second
        if ($plainFirst -ne $plainSecond) { Write-Warn "The two passwords are different. Try again."; continue }
        if ($plainFirst -notmatch '^[A-Za-z0-9_.!@#+=-]{4,64}$') { Write-Warn "That password uses characters that are not allowed. Try again."; continue }
        return $plainFirst
    }
    Stop-Setup "No valid password was chosen for PostgreSQL."
}

function ConvertTo-PlainText([Security.SecureString]$Secure) {
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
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
$IsLocalServer = @("localhost", "127.0.0.1", "::1") -contains $PgHost.ToLower()

Write-Host ""
Write-Host "GoStartup setup" -ForegroundColor Magenta
Write-Host "Folder: $Root"

# ---------------------------------------------------------------------------------
# 1. Requirements (and, with permission, installation of what is missing)
# ---------------------------------------------------------------------------------

Write-Step 1 "Requirements"
$needPython = $false
if ($SkipPython) {
    Write-Info "Python ......... not checked (-SkipPython)"
} elseif (Test-Path $VenvPython) {
    Write-Ok "Python ......... .venv already exists"
} else {
    $py = Find-Python
    if ($py) {
        $pyExtra = @()
        if ($py.Count -gt 1) { $pyExtra = $py[1..($py.Count - 1)] }
        $pyFound = & $py[0] @pyExtra -c "import sys; print(sys.version.split()[0])"
        Write-Ok "Python ......... $pyFound ($($py -join ' '))"
    } else {
        Write-Miss "Python 3.10 or newer"
        $needPython = $true
    }
}

$script:PsqlExe = Find-Psql
$needPostgres = $false
if ($script:PsqlExe) {
    Write-Ok "PostgreSQL ..... $script:PsqlExe"
} else {
    Write-Miss "PostgreSQL (psql was not found)"
    $needPostgres = $true
}

$winget = Get-Command winget -ErrorAction SilentlyContinue
if ($needPython -or $needPostgres) {
    if ($winget) {
        $wingetVersion = (& winget --version 2>$null | Select-Object -First 1)
        Write-Info "winget ......... $wingetVersion (Windows Package Manager, used to install what is missing)"
    } else {
        Write-Miss "winget (Windows Package Manager), needed to install programs automatically"
    }
}

if ($CheckOnly) {
    Write-Host ""
    if ($needPython -or $needPostgres) { Write-Host "Some requirements are missing; run setup without -CheckOnly to install them." -ForegroundColor Yellow }
    else { Write-Host "All requirements are installed." -ForegroundColor Green }
    exit 0
}

if ($needPostgres -and -not $IsLocalServer) {
    Stop-Setup "psql is needed to reach the server '$PgHost'. Install PostgreSQL (it includes psql) from $PostgresUrl, or pass -Psql 'C:\path\to\psql.exe'."
}

if ($needPython -or $needPostgres) {
    if (-not $winget) {
        Write-Host ""
        Write-Info "Install the missing programs by hand, then run setup again:"
        if ($needPython)   { Write-Info "  Python 3.13      $PythonUrl  (tick 'Add python.exe to PATH')" }
        if ($needPostgres) { Write-Info "  PostgreSQL 18    $PostgresUrl  (remember the password you choose for 'postgres')" }
        Write-Info "winget comes with the 'App Installer' app from the Microsoft Store."
        Stop-Setup "Python and/or PostgreSQL are missing."
    }

    $postgresPort = $PgPort
    if ($needPostgres -and (Test-PortInUse $PgPort)) {
        # Another program already uses the port, so the new server gets the next free one
        for ($candidatePort = $PgPort + 1; $candidatePort -lt $PgPort + 10; $candidatePort++) {
            if (-not (Test-PortInUse $candidatePort)) { $postgresPort = $candidatePort; break }
        }
    }

    Write-Host ""
    Write-Host "      GoStartup needs programs that are not installed on this PC:" -ForegroundColor Cyan
    if ($needPython) {
        Write-Host "      - Python 3.13 ($PythonPackage)" -ForegroundColor Cyan
        Write-Info "          about 30 MB, installed for your Windows user only (no administrator rights),"
        Write-Info "          added to your PATH. License: PSF License 2.0."
    }
    if ($needPostgres) {
        Write-Host "      - PostgreSQL 18 database server ($PostgresPackage)" -ForegroundColor Cyan
        Write-Info "          about 400 MB download and 1 GB on disk, installed for all users as a Windows"
        Write-Info "          service that starts with Windows, listening on port $postgresPort (this PC only),"
        Write-Info "          with the psql command line tools and pgAdmin. License: PostgreSQL License."
        Write-Info "          Needs administrator rights: Windows will show a User Account Control prompt."
        Write-Info "          You will choose the password of its 'postgres' administrator account."
    }
    Write-Info "They are downloaded from their official publishers through winget, the Windows"
    Write-Info "Package Manager. Installing them means you accept their license terms."
    Write-Host ""
    if ($InstallMissing) {
        Write-Info "-InstallMissing was given: installing without asking."
        $approved = $true
    } else {
        Assert-CanAsk "permission to install programs (use -InstallMissing)"
        $answer = Read-Host "      Install them now? [y/N]"
        $approved = ($answer -match '^\s*(y|yes)\s*$')
    }
    if (-not $approved) {
        Write-Host ""
        Write-Info "Nothing was installed. To install by hand instead:"
        if ($needPython)   { Write-Info "  Python 3.13      $PythonUrl  (tick 'Add python.exe to PATH')" }
        if ($needPostgres) { Write-Info "  PostgreSQL 18    $PostgresUrl" }
        Stop-Setup "Python and/or PostgreSQL are missing. Run setup again once they are installed."
    }

    if ($needPython) {
        Write-Host ""
        Write-Info "Installing Python 3.13 with winget..."
        & winget install --id $PythonPackage --exact --source winget --scope user --silent `
            --accept-package-agreements --accept-source-agreements --disable-interactivity `
            --override "/quiet InstallAllUsers=0 InstallLauncherAllUsers=0 PrependPath=1 Include_test=0"
        if ($LASTEXITCODE -ne 0) {
            Stop-Setup "winget could not install Python (exit code $LASTEXITCODE). Install it by hand from $PythonUrl, then run setup again."
        }
        Update-SessionPath
        if (-not (Find-Python)) {
            Stop-Setup "Python was installed but this window cannot see it yet. Close this window and run setup again."
        }
        Write-Ok "Python installed"
    }

    if ($needPostgres) {
        if ($InstallMissing -and ("$env:PGPASSWORD" -match '^[A-Za-z0-9_.!@#+=-]{4,64}$')) {
            Write-Info "Using the password in PGPASSWORD for the new 'postgres' account."
            $newPassword = $env:PGPASSWORD
        } else {
            $newPassword = Read-NewPostgresPassword
        }
        Write-Host ""
        Write-Info "Installing PostgreSQL 18 with winget. This can take several minutes;"
        Write-Info "approve the Windows administrator prompt when it appears..."
        $installerArgs = "--mode unattended --unattendedmodeui minimal --superpassword $newPassword " +
                         "--serverport $postgresPort --disable-components stackbuilder"
        & winget install --id $PostgresPackage --exact --source winget --silent `
            --accept-package-agreements --accept-source-agreements --disable-interactivity `
            --override $installerArgs
        $wingetCode = $LASTEXITCODE
        $installerArgs = $null
        if ($wingetCode -ne 0) {
            Stop-Setup "winget could not install PostgreSQL (exit code $wingetCode). If you declined the administrator prompt, run setup again; otherwise install it by hand from $PostgresUrl."
        }
        Update-SessionPath
        $script:PsqlExe = Find-Psql
        if (-not $script:PsqlExe) {
            Stop-Setup "PostgreSQL was installed but psql was not found. Close this window and run setup again."
        }
        # From here on, connect as the new administrator account
        $PgUser = "postgres"
        $PgPort = $postgresPort
        $env:PGPASSWORD = $newPassword
        $script:PasswordWasSet = $true
        $newPassword = $null
        Write-Ok "PostgreSQL installed (port $PgPort, user 'postgres')"
    }
}

# ---------------------------------------------------------------------------------
# 2. Python virtual environment
# ---------------------------------------------------------------------------------

Write-Step 2 "Python environment"
if ($SkipPython) {
    Write-Info "Skipped (-SkipPython)."
} else {
    if (-not (Test-Path $VenvPython)) {
        $py = Find-Python
        if (-not $py) {
            Stop-Setup "Python 3.10 or newer was not found. Install it from $PythonUrl (tick 'Add python.exe to PATH'), then run setup again."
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
# 3. PostgreSQL connection
# ---------------------------------------------------------------------------------

Write-Step 3 "PostgreSQL connection"
if (-not $script:PsqlExe) {
    Stop-Setup "psql was not found. Install PostgreSQL from $PostgresUrl or pass -Psql 'C:\path\to\psql.exe'."
}
Write-Info "psql: $script:PsqlExe"

if (-not $PgUser) {
    Assert-CanAsk "the PostgreSQL user name (use -PgUser)"
    $typed = Read-Host "      PostgreSQL user name (press Enter for 'postgres')"
    if ($typed) { $PgUser = $typed.Trim() } else { $PgUser = "postgres" }
}
if ($env:PGPASSWORD) {
    if (-not $script:PasswordWasSet) { Write-Info "Using the password already set in the PGPASSWORD environment variable." }
} else {
    Assert-CanAsk "the PostgreSQL password (set the PGPASSWORD environment variable)"
    $secure = Read-Host "      PostgreSQL password for user '$PgUser'" -AsSecureString
    $env:PGPASSWORD = ConvertTo-PlainText $secure
    $script:PasswordWasSet = $true
}
$env:PGCLIENTENCODING = "UTF8"
$env:PGOPTIONS = "-c client_min_messages=warning"   # hide harmless NOTICE lines

$serverVersion = $null
for ($attempt = 1; $attempt -le 10 -and -not $serverVersion; $attempt++) {
    $serverVersion = Get-PsqlValue "postgres" "SHOW server_version"
    # A server installed a moment ago may need a few seconds before it accepts connections
    if (-not $serverVersion -and $needPostgres) { Start-Sleep -Seconds 3 } else { break }
}
if (-not $serverVersion) {
    Stop-Setup "Could not connect to PostgreSQL at ${PgHost}:$PgPort as '$PgUser'. Check that the server is running and the user name and password are right."
}
Write-Ok "Connected to PostgreSQL $serverVersion at ${PgHost}:$PgPort as '$PgUser'"

$canCreate = Get-PsqlValue "postgres" "SELECT rolcreatedb OR rolsuper FROM pg_roles WHERE rolname = current_user"
if ($canCreate -ne "t" -and -not $SkipDatabase) {
    Stop-Setup "User '$PgUser' is not allowed to create databases. Run setup with -PgUser postgres, or ask for the CREATEDB privilege."
}

# ---------------------------------------------------------------------------------
# 4. Database + matching functions and triggers
# ---------------------------------------------------------------------------------

Write-Step 4 "Database '$DbName'"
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
# 5. Copy used by the test suites
# ---------------------------------------------------------------------------------

Write-Step 5 "Test copy '$DevDbName'"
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
# 6. Settings file .env
# ---------------------------------------------------------------------------------

Write-Step 6 "Settings file .env"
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
    Write-Ok ".env written (DB_NAME=$DbName, DB_USER=$PgUser, DB_PORT=$PgPort)"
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
