# Prepara o Docker Desktop (WSL2) para um notebook com pouca memoria e sobe a stack enxuta.
# Uso (PowerShell, na pasta do projeto):  .\scripts\preparar_docker_notebook.ps1
param([switch]$SemSubir)
$ErrorActionPreference = "Continue"

$ramMB = [int]((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1MB)
$cpus  = (Get-CimInstance Win32_ComputerSystem).NumberOfLogicalProcessors
Write-Host "RAM do notebook: $ramMB MB | CPUs logicas: $cpus"

# Memoria da VM do Docker: o que a stack enxuta precisa (~2,3 GB) sem sufocar o Windows.
if     ($ramMB -ge 15000) { $vm = 6 }
elseif ($ramMB -ge 11000) { $vm = 4 }
elseif ($ramMB -ge 7000)  { $vm = 3 }
elseif ($ramMB -ge 5500)  { $vm = 2.5 }
else {
  Write-Warning "Pouca RAM: modo enxuto (Elasticsearch + Redis + API, sem Kafka). Kafka so no PC da faculdade."
  $vm = 2.5
  $enxuto = $true
}
$proc = [Math]::Max(1, [Math]::Min(4, $cpus - 1))
$cfg = Join-Path $env:USERPROFILE ".wslconfig"
if (Test-Path $cfg) { Copy-Item $cfg "$cfg.bak" -Force; Write-Host "Backup em $cfg.bak" }
$swap = if ($vm -le 3) { 6 } else { 4 }
@"
[wsl2]
memory=$($vm)GB
processors=$proc
swap=$($swap)GB
[experimental]
autoMemoryReclaim=gradual
sparseVhd=true
"@ | Set-Content -Path $cfg -Encoding ASCII
Write-Host "Gravado $cfg (VM: $vm GB, $proc CPUs, swap $swap GB)"

Write-Host "Reiniciando o WSL..."
wsl --shutdown
Start-Sleep 5
Write-Host "Abra o Docker Desktop (se nao abrir sozinho) e aguarde o icone ficar verde."
$ok = $false
for ($i = 0; $i -lt 40 -and -not $ok; $i++) {
  cmd /c "docker info >nul 2>&1"
  if ($LASTEXITCODE -eq 0) { $ok = $true } else { Start-Sleep 5 }
}
if (-not $ok) { throw "Docker nao respondeu. Abra o Docker Desktop e rode o script de novo." }

if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host ".env criado a partir do exemplo" }

# Baixa as imagens uma a uma, com novas tentativas (rede instavel gera 'unexpected EOF').
$imagens = @("redis:7-alpine", "docker.elastic.co/elasticsearch/elasticsearch:8.15.3")
if (-not $enxuto) { $imagens += "apache/kafka:3.8.0" }
foreach ($img in $imagens) {
  $feito = $false
  for ($t = 1; $t -le 6 -and -not $feito; $t++) {
    Write-Host "docker pull $img (tentativa $t)"
    docker pull $img
    if ($LASTEXITCODE -eq 0) { $feito = $true } else { Start-Sleep (5 * $t) }
  }
  if (-not $feito) { throw "Nao consegui baixar $img. Tente trocar de rede (ex.: roteador do celular) e rode de novo." }
}

if ($SemSubir) { return }
if ($enxuto) { docker compose up -d elasticsearch redis } else { docker compose up -d kafka elasticsearch redis }
Write-Host "`nAguardando saude dos servicos (ES leva ~1-2 min)..."
Start-Sleep 60
docker compose ps
docker stats --no-stream --format "table {{.Name}}\t{{.MemUsage}}\t{{.CPUPerc}}"
Write-Host "`nProximo: docker compose build api ; docker compose up -d api"
