# =====================================================================================
#  compilar_exe.ps1  v1.2.1 - Genera LectorLicencias.exe (un solo archivo) con Tesseract OCR + Español
#
#  Fuentes de Tesseract, en este orden (usa la primera que funcione):
#    1. Carpeta "tesseract_manual" (aquí puede poner tesseract.exe o el instalador .exe a mano)
#    2. Tesseract ya instalado en esta PC
#    3. Instalador oficial de github.com/tesseract-ocr/tesseract (Releases, Windows 64 bits)
#    4. Instalador de UB Mannheim (github.com/UB-Mannheim/tesseract)
#    5. winget / Chocolatey
#  Todo queda registrado en compilar_log.txt
# =====================================================================================
param([string]$CarpetaOriginal = "")
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Set-Location $PSScriptRoot

# ---------- 0. Rutas con espacios, tildes o guiones especiales rompen instaladores y PyInstaller:
#               se copia el proyecto a C:\LectorLicencias_compilar y se compila allí.
if ($PSScriptRoot -match '[^A-Za-z0-9_\\:\.\-]') {
    $corta = Join-Path $env:SystemDrive "LectorLicencias_compilar"
    Write-Host "La carpeta actual tiene espacios o caracteres especiales:" -ForegroundColor Yellow
    Write-Host "  $PSScriptRoot"
    Write-Host "Se compilará en $corta y el .exe se copiará de vuelta aquí.`n" -ForegroundColor Yellow
    New-Item -ItemType Directory $corta -Force | Out-Null
    Get-ChildItem $corta -Force | Where-Object { $_.Name -ne ".venv_build" } | Remove-Item -Recurse -Force
    Get-ChildItem $PSScriptRoot -Force | Where-Object { $_.Name -notin @("dist", "build", ".venv_build") } |
        Copy-Item -Destination $corta -Recurse -Force
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $corta "compilar_exe.ps1") -CarpetaOriginal $PSScriptRoot
    exit $LASTEXITCODE
}

Start-Transcript -Path (Join-Path $PSScriptRoot "compilar_log.txt") -Force | Out-Null
# Ejecuta programas externos sin que sus mensajes en stderr (pip, PyInstaller) se tomen como error
function Nativo([scriptblock]$bloque) {
    $previo = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    try { & $bloque } finally { $ErrorActionPreference = $previo }
}
function Paso($t) { Write-Host "`n=== $t ===" -ForegroundColor Cyan }
function Info($t) { Write-Host "  $t" }
$UA = @{ "User-Agent" = "LectorLicencias-compilador" }
$GH = @{ "User-Agent" = "LectorLicencias-compilador"; "Accept" = "application/vnd.github+json" }
if ($env:GITHUB_TOKEN) { $GH["Authorization"] = "Bearer $env:GITHUB_TOKEN" }

function Descargar($url, $destino) {
    for ($i = 1; $i -le 3; $i++) {
        try {
            Info "Descargando: $url"
            Invoke-WebRequest -Uri $url -OutFile $destino -Headers $UA -UseBasicParsing -TimeoutSec 600
            if ((Test-Path $destino) -and (Get-Item $destino).Length -gt 10000) { return $true }
        } catch { Info "  intento $i falló: $($_.Exception.Message)" }
        Start-Sleep -Seconds (3 * $i)
    }
    if (Test-Path $destino) { Remove-Item $destino -Force }
    return $false
}

function Probar-Tesseract($exe, $tessdata = $null) {
    if (-not $exe -or -not (Test-Path $exe)) { return $false }
    try {
        if ($tessdata) { $env:TESSDATA_PREFIX = $tessdata } else { Remove-Item Env:TESSDATA_PREFIX -ErrorAction SilentlyContinue }
        $out = Join-Path $env:TEMP "tess_ver.txt"
        $p = Start-Process -FilePath $exe -ArgumentList "--version" -NoNewWindow -Wait -PassThru `
             -RedirectStandardOutput $out -RedirectStandardError "$out.err"
        return ($p.ExitCode -eq 0)
    } catch { return $false }
}

function Url-Instalador($repo) {
    # a) API de GitHub
    try {
        $rel = Invoke-RestMethod "https://api.github.com/repos/$repo/releases/latest" -Headers $GH -TimeoutSec 60
        $a = $rel.assets | Where-Object { $_.name -match 'w64-setup.*\.exe$' } | Select-Object -First 1
        if ($a) { return $a.browser_download_url }
    } catch { Info "API de GitHub ($repo) no disponible: $($_.Exception.Message)" }
    # b) Página de la última versión (sin API, sin límite de consultas)
    try {
        $r = Invoke-WebRequest "https://github.com/$repo/releases/latest" -Headers $UA -UseBasicParsing -MaximumRedirection 5
        $tag = ($r.BaseResponse.ResponseUri.AbsoluteUri, $r.BaseResponse.RequestMessage.RequestUri.AbsoluteUri |
                Where-Object { $_ } | Select-Object -First 1) -replace '.*/tag/', ''
        if ($tag) {
            $html = (Invoke-WebRequest "https://github.com/$repo/releases/expanded_assets/$tag" -Headers $UA -UseBasicParsing).Content
            $m = [regex]::Match($html, 'href="([^"]*w64-setup[^"]*\.exe)"')
            if ($m.Success) { return "https://github.com" + $m.Groups[1].Value }
        }
    } catch { Info "Página de releases ($repo) no disponible: $($_.Exception.Message)" }
    return $null
}

function Instalar-Desde($instalador) {
    $dest = Join-Path $env:SystemDrive "LL_tesseract_tmp"
    if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
    Info "Instalando en $dest (modo silencioso)..."
    try {
        $p = Start-Process -FilePath $instalador -ArgumentList "/S", "/D=$dest" -Wait -PassThru
    } catch {
        Info "Se requieren permisos de administrador; acepte la ventana de Windows..."
        $p = Start-Process -FilePath $instalador -ArgumentList "/S", "/D=$dest" -Wait -PassThru -Verb RunAs
    }
    if (Test-Path "$dest\tesseract.exe") { return $dest }
    Info "El instalador terminó (código $($p.ExitCode)) pero no dejó tesseract.exe en $dest"
    return $null
}

function Buscar-Instalado {
    $lista = @("$env:ProgramFiles\Tesseract-OCR", "${env:ProgramFiles(x86)}\Tesseract-OCR",
               "$env:LOCALAPPDATA\Programs\Tesseract-OCR", "$env:LOCALAPPDATA\Tesseract-OCR",
               "$env:SystemDrive\LL_tesseract_tmp")
    foreach ($k in "HKCU:\Software\Tesseract-OCR", "HKLM:\Software\Tesseract-OCR", "HKLM:\Software\WOW6432Node\Tesseract-OCR") {
        try { $lista += (Get-ItemProperty $k -ErrorAction Stop).InstallDir } catch {}
    }
    $cmd = Get-Command tesseract -ErrorAction SilentlyContinue
    if ($cmd) { $lista += (Split-Path $cmd.Source) }
    foreach ($c in $lista) { if ($c -and (Probar-Tesseract "$c\tesseract.exe")) { return $c } }
    return $null
}

try {
# ---------- 1. Python y librerías
Paso "1/5 Preparando Python"
$pyExe = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    foreach ($v in "3.12", "3.13", "3.11") {
        $o = Nativo { & py "-$v" -c "import sys; print(sys.executable)" 2>$null }
        if ($LASTEXITCODE -eq 0 -and "$o".Trim()) { $pyExe = "$o".Trim(); break }
    }
}
if (-not $pyExe -and (Get-Command python -ErrorAction SilentlyContinue)) {
    $o = Nativo { & python -c "import sys; print(sys.executable if (3,10) <= sys.version_info[:2] <= (3,13) else '')" 2>$null }
    if ($LASTEXITCODE -eq 0 -and "$o".Trim()) { $pyExe = "$o".Trim() }
}
if (-not $pyExe) {
    throw ("No se encontró Python 3.11, 3.12 o 3.13. Instale Python 3.12 (64 bits) desde python.org " +
           "marcando 'Add python.exe to PATH' y dejando marcada la opción 'tcl/tk and IDLE'.")
}
$infoPy = Nativo { & $pyExe -c "import sys,struct; print(sys.version.split()[0], str(struct.calcsize('P')*8)+' bits')" }
Info "Python: $pyExe  ($infoPy)"
if ("$infoPy" -notmatch "64 bits") { throw "Se necesita Python de 64 bits." }
Nativo { & $pyExe -c "import tkinter; tkinter.Tcl()" 2>$null }
if ($LASTEXITCODE -ne 0) {
    throw ("Este Python no tiene Tkinter (la interfaz). Reinstale Python desde python.org con " +
           "'Modify' y marque 'tcl/tk and IDLE'.")
}
if (Test-Path ".venv_build\Scripts\python.exe") {
    $venvVer = Nativo { & ".venv_build\Scripts\python.exe" -c "import sys; print(sys.version.split()[0])" 2>$null }
    if ("$venvVer" -ne ("$infoPy" -split " ")[0]) { Remove-Item ".venv_build" -Recurse -Force }
}
if (-not (Test-Path ".venv_build\Scripts\python.exe")) { Nativo { & $pyExe -m venv .venv_build } }
if (-not (Test-Path ".venv_build\Scripts\python.exe")) { throw "No se pudo crear el entorno de Python (.venv_build)" }
$vpy = (Resolve-Path ".venv_build\Scripts\python.exe").Path
Nativo { & $vpy -m pip install --upgrade pip --quiet --disable-pip-version-check }
Nativo { & $vpy -m pip install -r requirements.txt pyinstaller --quiet --disable-pip-version-check }
if ($LASTEXITCODE -ne 0) { throw "Falló la instalación de librerías de Python" }

# ---------- 2. Conseguir Tesseract
Paso "2/5 Obteniendo Tesseract OCR"
$origen = $null
# 2.1 Manual
if (Test-Path "tesseract_manual") {
    if (Probar-Tesseract "tesseract_manual\tesseract.exe") { $origen = (Resolve-Path "tesseract_manual").Path }
    else {
        $inst = Get-ChildItem "tesseract_manual\*.exe" | Where-Object { $_.Name -ne "tesseract.exe" } | Select-Object -First 1
        if ($inst) { Info "Usando instalador manual: $($inst.Name)"; $origen = Instalar-Desde $inst.FullName }
    }
}
# 2.2 Ya instalado
if (-not $origen) { $origen = Buscar-Instalado; if ($origen) { Info "Ya instalado en: $origen" } }
# 2.3 / 2.4 Descarga desde GitHub (oficial y UB Mannheim)
if (-not $origen) {
    $urls = @()
    foreach ($repo in "tesseract-ocr/tesseract", "UB-Mannheim/tesseract") {
        $u = Url-Instalador $repo
        if ($u) { $urls += $u }
    }
    $urls += "https://github.com/tesseract-ocr/tesseract/releases/download/5.5.6/tesseract-ocr-w64-setup-5.5.6.20261219.exe"
    $urls += "https://github.com/UB-Mannheim/tesseract/releases/download/v5.4.0.20240606/tesseract-ocr-w64-setup-5.4.0.20240606.exe"
    foreach ($u in ($urls | Select-Object -Unique)) {
        $inst = Join-Path $env:TEMP "tesseract_setup.exe"
        if (Descargar $u $inst) {
            $origen = Instalar-Desde $inst
            Remove-Item $inst -Force -ErrorAction SilentlyContinue
            if ($origen -and (Probar-Tesseract "$origen\tesseract.exe")) { break } else { $origen = $null }
        }
    }
}
# 2.5 winget / choco
if (-not $origen -and (Get-Command winget -ErrorAction SilentlyContinue)) {
    foreach ($id in "tesseract-ocr.tesseract", "UB-Mannheim.TesseractOCR") {
        Info "Probando winget: $id"
        Nativo { winget install --id $id -e --silent --accept-package-agreements --accept-source-agreements | Out-Host }
        $origen = Buscar-Instalado
        if ($origen) { break }
    }
}
if (-not $origen -and (Get-Command choco -ErrorAction SilentlyContinue)) {
    Info "Probando Chocolatey..."
    Nativo { choco install tesseract -y --no-progress | Out-Host }
    $origen = Buscar-Instalado
}
if (-not $origen) {
    throw ("No se pudo obtener Tesseract automáticamente. Solución: descargue el instalador " +
           "'tesseract-ocr-w64-setup-....exe' desde https://github.com/tesseract-ocr/tesseract/releases " +
           "(sección Assets), colóquelo en la carpeta 'tesseract_manual' de este proyecto y vuelva a compilar.")
}
Info "Tesseract de origen: $origen"

# ---------- 3. Carpeta 'tesseract' para incluir en el .exe
Paso "3/5 Preparando Tesseract + idioma Español"
if (Test-Path "tesseract") { Remove-Item "tesseract" -Recurse -Force }
Copy-Item $origen "tesseract" -Recurse
# Quitar lo que no se usa para que el .exe pese menos
Get-ChildItem "tesseract" -File | Where-Object {
    ($_.Extension -eq ".exe" -and $_.Name -ne "tesseract.exe") -or $_.Extension -in ".html", ".txt", ".md", ".log"
} | Remove-Item -Force
foreach ($d in "doc", "share\doc") { if (Test-Path "tesseract\$d") { Remove-Item "tesseract\$d" -Recurse -Force } }
New-Item -ItemType Directory "tesseract\tessdata" -Force | Out-Null
Get-ChildItem "tesseract\tessdata" -Filter *.traineddata -Recurse |
    Where-Object { $_.BaseName -notin "eng", "spa", "osd" } | Remove-Item -Force
Get-ChildItem "tesseract\tessdata" -Directory | Where-Object { $_.Name -notin "configs", "tessconfigs" } |
    Remove-Item -Recurse -Force

# Modelos de idioma (github.com/tesseract-ocr/tessdata_best = máxima precisión)
foreach ($l in "spa", "eng") {
    $f = "tesseract\tessdata\$l.traineddata"
    if (-not (Test-Path $f)) {
        $ok = $false
        foreach ($repo in "tessdata_best", "tessdata", "tessdata_fast") {
            foreach ($base in "https://github.com/tesseract-ocr/$repo/raw/main", "https://raw.githubusercontent.com/tesseract-ocr/$repo/main") {
                if (Descargar "$base/$l.traineddata" $f) { $ok = $true; break }
            }
            if ($ok) { break }
        }
        if (-not $ok) { Write-Host "  AVISO: no se pudo descargar el idioma '$l'" -ForegroundColor Yellow }
    }
}
$tdata = (Resolve-Path "tesseract\tessdata").Path
if (-not (Probar-Tesseract (Resolve-Path "tesseract\tesseract.exe").Path $tdata)) {
    throw "La copia de Tesseract no arranca (faltan archivos DLL). Revise compilar_log.txt"
}
Info ("Idiomas incluidos: " + ((Get-ChildItem "tesseract\tessdata\*.traineddata").BaseName -join ", "))
if (-not (Test-Path "tesseract\tessdata\eng.traineddata") -and -not (Test-Path "tesseract\tessdata\spa.traineddata")) {
    throw "No hay ningún idioma de OCR disponible (eng/spa)."
}
Info ("Tamaño de Tesseract incluido: {0:N0} MB" -f ((Get-ChildItem tesseract -Recurse -File | Measure-Object Length -Sum).Sum / 1MB))

# ---------- 4. PyInstaller -> un solo .exe
Paso "4/5 Compilando LectorLicencias.exe (puede tardar 5-15 minutos)"
foreach ($d in "build", "dist") { if (Test-Path $d) { Remove-Item $d -Recurse -Force } }
Nativo { & $vpy -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name "LectorLicencias" --icon "icono.ico" --splash "splash.png" `
    --add-data "tesseract;tesseract" --add-data "icono.ico;." --add-data "ejemplo_licencia_prueba.jpg;." `
    --collect-submodules "openpyxl" main.py }
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falló (ver arriba)" }

# ---------- 5. Autoprueba: el .exe lee una licencia de ejemplo usando SU Tesseract interno
Paso "5/5 Verificando el .exe"
Remove-Item Env:TESSDATA_PREFIX -ErrorAction SilentlyContinue
$p = Start-Process ".\dist\LectorLicencias.exe" -ArgumentList "--autoprueba" -Wait -PassThru
Get-Content ".\dist\LectorLicencias_datos\autoprueba.txt" -Encoding UTF8 | Out-Host
$codigo = $p.ExitCode
$txt = Get-Content ".\dist\LectorLicencias_datos\autoprueba.txt" -Raw -Encoding UTF8 -ErrorAction SilentlyContinue
if ("$txt" -notmatch "RESULTADO: APROBADO") { $codigo = 1 }
Remove-Item ".\dist\LectorLicencias_datos" -Recurse -Force -ErrorAction SilentlyContinue
if ($codigo -ne 0) { throw "La autoprueba del .exe FALLÓ (ver arriba)" }

$mb = [math]::Round((Get-Item ".\dist\LectorLicencias.exe").Length / 1MB, 1)
if ($CarpetaOriginal) {
    New-Item -ItemType Directory (Join-Path $CarpetaOriginal "dist") -Force | Out-Null
    Copy-Item ".\dist\LectorLicencias.exe" (Join-Path $CarpetaOriginal "dist") -Force
    Copy-Item ".\compilar_log.txt" $CarpetaOriginal -Force -ErrorAction SilentlyContinue
    Write-Host "`nLISTO: $CarpetaOriginal\dist\LectorLicencias.exe ($mb MB)" -ForegroundColor Green
} else {
    Write-Host "`nLISTO: dist\LectorLicencias.exe ($mb MB)" -ForegroundColor Green
}
Stop-Transcript | Out-Null
exit 0
} catch {
    Write-Host "`nERROR: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "Envíe el archivo compilar_log.txt para revisarlo." -ForegroundColor Yellow
    Stop-Transcript | Out-Null
    if ($CarpetaOriginal) { Copy-Item ".\compilar_log.txt" $CarpetaOriginal -Force -ErrorAction SilentlyContinue }
    exit 1
}
