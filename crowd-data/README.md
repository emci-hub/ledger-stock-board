# crowd-data

Free historical data pipeline for Crowd Signal (research only, never trades). Plan: `docs/plans/crowd-data/PLAN.md`.

Data lives **outside** this repo. The repo is public and the data licences are personal use only.

## Set up (Windows PowerShell, Python 3.11)
```
cd ledger-stock-board
py -3.11 -m venv .venv-crowd
.venv-crowd\Scripts\Activate.ps1
pip install -r crowd-data\requirements.txt
copy crowd-data\config.local.example.yaml crowd-data\config.local.yaml
notepad crowd-data\config.local.yaml
python crowd-data\check.py
```
In `config.local.yaml`, set `data_root` to a folder outside the repo.
