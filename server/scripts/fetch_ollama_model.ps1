# ============================================================
# Smart Assistant - fetch Ollama models (Windows)
# ============================================================
# Pulls the chat + embedding models named in config.ini so the
# server has everything it needs before first launch. Safe to re-run;
# `ollama pull` is a no-op when the model is already current.
#
# Usage:
#   .\scripts\fetch_ollama_model.ps1                 # read both models from config.ini
#   .\scripts\fetch_ollama_model.ps1 -Model llama3.1 # override the chat model
#   .\scripts\fetch_ollama_model.ps1 -SkipEmbed      # chat model only (no RAG embed)
# ============================================================
param(
    [string]$Model = "",
    [string]$EmbedModel = "",
    [switch]$SkipEmbed
)

$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location -Path $RepoRoot

$DefaultModel = 'gemma3:4b'
$DefaultEmbed = 'nomic-embed-text'

function Get-IniValue([string]$Section, [string]$Key, [string]$Fallback) {
    if (-not (Test-Path config.ini)) { return $Fallback }
    try {
        $val = (python -c "import configparser;c=configparser.ConfigParser();c.read('config.ini');print(c.get('$Section','$Key',fallback='$Fallback').strip())").Trim()
        if ($val) { return $val }
    } catch { }
    return $Fallback
}

# Resolve model names: explicit param wins, else config.ini, else default.
if (-not $Model)      { $Model = Get-IniValue 'OLLAMA' 'model' $DefaultModel }
if (-not $EmbedModel) { $EmbedModel = Get-IniValue 'RAG' 'embed_model' $DefaultEmbed }

Write-Host "============================================"
Write-Host "  Smart Assistant - Ollama model fetch"
Write-Host "  chat model : $Model"
if (-not $SkipEmbed) { Write-Host "  embed model: $EmbedModel" }
Write-Host "============================================"

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    Write-Error "ollama CLI not found on PATH. Install from https://ollama.com then re-run."
    exit 1
}

Write-Host "`nPulling chat model: $Model"
ollama pull $Model

if (-not $SkipEmbed) {
    # Embedding model for the RAG vector index over the college context.
    # Small (~274 MB) and only used to score chunk relevance per query.
    Write-Host "`nPulling embed model: $EmbedModel"
    ollama pull $EmbedModel
}

# Health check + list of locally available models.
try {
    $resp = Invoke-RestMethod -Uri 'http://localhost:11434/api/tags' -TimeoutSec 3
    Write-Host "`nOllama OK on :11434. Available models:"
    $resp.models | ForEach-Object { Write-Host "  - $($_.name)" }
} catch {
    Write-Warning "Ollama not reachable on :11434 - start the Ollama service before launching the server."
}

Write-Host "`nDone."
