# Outreach Studio

A Python and LangGraph application that finds business websites, reviews page excerpts and drafts personalized emails for human review.

[View the five-page project showcase](docs/Outreach-Studio.pdf)

**Demo result** · In one search for dental clinics in Islamabad, the agent reviewed four distinct websites and produced four drafts. It found contact details for three leads and submitted three messages to the designated test inbox. The fourth draft remained available for review. Search results vary between runs.

![Example email preview with contact details hidden](docs/mail.png)

## How it works

1. Enter a business category, location and maximum number of leads in Streamlit. DDGS searches for candidates. The app groups pages by hostname, ignoring the www prefix.
2. LangGraph iterates over leads. It routes records with URLs to a page review and supports a separate concept branch for records without a website. The current search tool returns website links.
3. Beautiful Soup extracts page content. Groq and LangChain return structured suggestions and drafts validated by Pydantic. Missing analysis or a failed draft prevents sending.
4. The app checks contact availability and applies the selected delivery mode. Pandas and openpyxl save the latest record for each domain.

![Search form in Preview only mode](docs/input.png)

## Quick start

Use Python 3.12. Run these commands in PowerShell.

```powershell
git clone https://github.com/hafiz-haris33/LangGraph-Cold-Email-Agent.git
Set-Location LangGraph-Cold-Email-Agent
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set GROQ_API_KEY in the local .env file. Leave delivery credentials blank for preview. The default model is openai/gpt-oss-120b. Use a compatible model available to your account if needed. Keep API keys, contact lists and app passwords private.

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address localhost
```

Select **Test Groq** to check structured responses with fictional data. This uses two model calls. Start with **Preview only** and review the latest results. Search and model requests need internet access and may incur API charges.

## Delivery and data

- **Preview only** skips email transmission. Website excerpts go to the model provider.
- **Demo inbox** sends actual messages to DEMO_TEST_EMAIL using SENDER_EMAIL and SENDER_APP_PASSWORD. Use an inbox you control.
- Live sending is locked by default. Only use authorized contacts. Independently verify recipients and all model suggestions before sending. Page extracts cannot establish visual quality or site-wide defects.
- The UI masks contact details. Excel downloads contain raw contacts. Saved history keeps the latest record per hostname. A repeat run can process a lead again. Keep workbooks private and closed during updates.

## Testing and scheduling

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

The offline tests mock external services and use temporary workbooks. They cover duplicate records, failed generation, delivery routing, signature cleanup and Streamlit results.

Optional scheduling uses APScheduler. Configure the SCHEDULED_* settings in .env and run scheduler.py in a separate terminal. It runs weekdays at 09:00 Pakistan time while the process is active. The scheduler defaults to preview and uses its own delivery setting.

## Project credits

Two-person NLP semester project, Quaid-i-Azam University, Islamabad, June 2026. Hafiz Muhammad Haris Attique implemented and tested the original software. His teammate proposed the idea and planned the architecture and workflow. This portfolio version includes later updates to the interface, model configuration and data handling.

Use app.py for the current version. The original notebook and flow diagrams, if present, are historical references.
