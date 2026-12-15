![Dassistant](assets/banner.png)

# Dassistant (դաս + assistant)

A Telegram bot for lecturers. Send it your slides, and it prepares a lesson plan timed to the minute, with examples,
an exercise and useful links. You check it, and only then it emails the result. The language model runs on your own computer.

AUA, Natural Language Processing, individual bonus homework. Author: **Arno Barzegarnazari**

- Demo video: **[Here](https://drive.google.com/drive/folders/1IHDkAgLzRstwqPLPG_N1NUWwM073gT-R)**
- Design report: `docs/` · Sample package: `examples/sample_output.md` · Test results: `eval/results.md`

## How it works

```
Telegram  ->  Session state  ->  Agent: understand > plan > exercise > review > research > email > (translate)
                                   |          |            |            |
                             slide search  web search  email sender  logging/status
                                   |
                        Local model: llama.cpp (or vLLM)
```

The model does one small job at a time. Anything that must be exact is done by code: the minutes, slide numbers,
links and quote checks.

| Command | What it does |
|---|---|
| `/start` | Introduction and a small example |
| `/help` | Commands, arguments and limits |
| `/plan` | Makes the lesson plan. Shortcut: `/plan 60 \| undergraduate students \| en \| you@example.com` |
| `/research [topic]` | Finds useful links for your slides or for a topic |
| `/status` | Your file, current state, step times and errors |
| `/send` | Shows the email preview; it is sent only when you tap **Send it** |
| `/cancel` | Stops the current job |

## Setup on Windows

1. **Install Python and llama.cpp.** Open PowerShell and run:
   ```
   winget install Python.Python.3.12
   winget install llama.cpp
   ```
2. **Run `setup.bat`** (double-click). It installs the packages and opens `.env` in Notepad.
3. **Fill in `.env`:**
   - `TELEGRAM_BOT_TOKEN`: message [@BotFather](https://t.me/BotFather), send `/newbot`, copy the token.
   - `SMTP_USER`: your Gmail address. `SMTP_APP_PASSWORD`: an app password from
     <https://myaccount.google.com/apppasswords> (needs 2-step verification).
   - Keep `EMAIL_DRY_RUN=true` for the first test. Change it to `false` to really send emails.
4. **Run `start_model.bat`** and wait for "server is listening". The first start downloads about 2.5 GB.
5. **Run `start_bot.bat`**, open your bot in Telegram and send `/start`. Keep both windows open.

On macOS or Linux, use `python -m venv .venv`, `pip install -r requirements.txt`, `cp .env.example .env`, the
`llama-server` command below and `python bot.py`.

## Local model

| | |
|---|---|
| Model | Gemma 3 4B Instruct (`ggml-org/gemma-3-4b-it-GGUF`) |
| Quantization | Q4_K_M (4-bit) |
| Context length | 8192 tokens |
| Server | llama.cpp |

Exact command:
```
llama-server -hf ggml-org/gemma-3-4b-it-GGUF:Q4_K_M --alias gemma-3-4b-it-Q4_K_M -c 8192 -np 1 --no-mmproj --cache-ram 0 --host 127.0.0.1 --port 8080
```
`--no-mmproj` skips the image part, and `--cache-ram 0` turns off the prompt cache in memory. Both matter with 8 GB of RAM.
If it is too slow, use `start_model_small.bat` (Gemma 3 1B).

**vLLM instead (needs an NVIDIA GPU, Linux):** run `vllm serve google/gemma-3-4b-it --max-model-len 8192 --port 8000`
and set `LLM_BASE_URL=http://127.0.0.1:8000/v1` and `LLM_MODEL=google/gemma-3-4b-it`. No code changes. (Not tested in this project.)

## Tests and evaluation

```
.venv\Scripts\python -m unittest
.venv\Scripts\python evaluate.py examples/sample_slides.pdf --hardware "Laptop, 8 GB RAM"
.venv\Scripts\python dashboard.py
```
- `unittest` uses a pretend model and a pretend Telegram, so it runs in seconds.
- `evaluate.py` uses the real model and writes `eval/results.md` and `examples/sample_output.md`.
- `dashboard.py` shows every run step by step.

## Files

```
bot.py               Telegram conversation, progress, preview, confirmation
llm_backend.py       generate(messages, temperature, max_tokens)
agents/orchestrator.py  the agent's steps      agents/prompts.py  all prompts
agents/package.py    timing and Markdown
tools/slides.py      reading and searching slides    tools/web_search.py  links
tools/mailer.py      email      tools/trace.py  logs      tools/pdf.py  PDF design
```

## Limits

- It reads text only: pictures, formulas in images and scanned slides are skipped.
- A small model can write weak or wrong examples, so a teacher must check the plan.
- Armenian output is experimental: it is translated by the same small model.
- Sessions are kept in memory and are lost when the bot restarts.

## Sources and AI use

- The code was written with an AI assistant (Claude), which also helped draft the report. I set up, ran and tested the system, compared three claims with the slides and read the abstracts of two links to check the bot's descriptions.
- Inspiration: [ArmLLM agents materials](https://github.com/osoblanco/ArmLLM/tree/main/2025/Agents)
- Libraries: python-telegram-bot, PyMuPDF, python-pptx, httpx, ddgs, python-dotenv, llama.cpp
- Model: Gemma 3 by Google (Gemma Terms of Use). Fonts: Noto Sans, Noto Sans Armenian (SIL Open Font License)
- Sample slides: "Retrieval Augmented Generation", Hrayr Harutyunyan, July 2024
