# A-Share AI Helper (Offline Demo)

This is a minimal runnable demo: it reads local CSV data, computes simple technical
indicators, and outputs a buy/sell/hold suggestion.

## Run (offline CSV)

```powershell
python main.py
```

Use a custom data file:

```powershell
python main.py --file data/sample.csv
```

## Run (Streamlit UI + Q&A)

```powershell
python -m streamlit run app.py
```

Then open the local URL printed in the terminal.

## Q&A (LLM Optional)

Default is rule-based Q&A. You can switch to:

- OpenAI: set `OPENAI_API_KEY` and install `openai`
- Ollama: run a local model and set the model name in UI
- Zhipu: set `ZHIPU_API_KEY` and pick `glm-4-plus` in UI

Examples:

```powershell
python -m pip install openai
$env:OPENAI_API_KEY="your_key"
```

Zhipu example:

```powershell
$env:ZHIPU_API_KEY="your_key"
```

## Run (AkShare)

```powershell
python main.py --symbol 000001
```

Optional dates and adjust:

```powershell
python main.py --symbol 000001 --start 20240101 --end 20250201 --adjust qfq
```

## CSV format

Required columns:

- `date` (YYYY-MM-DD)
- `close` (close price)
- `volume` (optional)

Example: `data/sample.csv`.

## Notes

- This demo is for learning only and is NOT investment advice.
- You can replace the CSV reader with a real data source later (AkShare/Tushare).
