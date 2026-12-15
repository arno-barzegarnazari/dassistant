@echo off
cd /d "%~dp0"
title Dassistant - local model (keep this window open)
where llama-server >nul 2>nul
if errorlevel 1 (
  echo llama.cpp is missing. Run this in PowerShell, then open this file again:
  echo     winget install llama.cpp
  pause
  exit /b 1
)
echo Starting Gemma 3 4B. The first start downloads about 2.5 GB.
echo Wait until you see "server is listening", and keep this window open.
llama-server -hf ggml-org/gemma-3-4b-it-GGUF:Q4_K_M --alias gemma-3-4b-it-Q4_K_M -c 8192 -np 1 --no-mmproj --cache-ram 0 --host 127.0.0.1 --port 8080
pause
