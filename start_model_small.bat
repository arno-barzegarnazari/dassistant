@echo off
cd /d "%~dp0"
title Dassistant - SMALL local model (keep this window open)
echo Starting Gemma 3 1B: much faster and lighter, but weaker writing.
echo Set LLM_MODEL=gemma-3-1b-it-Q4_K_M in .env so the logs show the right name.
llama-server -hf ggml-org/gemma-3-1b-it-GGUF:Q4_K_M --alias gemma-3-1b-it-Q4_K_M -c 8192 -np 1 --no-mmproj --cache-ram 0 --host 127.0.0.1 --port 8080
pause
