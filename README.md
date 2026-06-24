<p align="center">
    <img src="VedicAstroLogo.png" alt="VedicAstro Logo" width="320">
</p>

<h1 align="center">Astrology Backend (VedicAstro / KP)</h1>

<p align="center">
    <img src="https://img.shields.io/badge/python-3.11-limegreen" alt="Python Version">
    <img src="https://img.shields.io/badge/framework-FastAPI-009688" alt="FastAPI">
    <img src="https://img.shields.io/badge/License-MIT-blue" alt="License">
</p>

A **FastAPI** backend for **Vedic Astrology**, focused on the **Krishnamurti Paddhati (KP)** system. It generates planetary positions, house data, KP significators, planetary aspects, the **Vimshottari Dasha** table, horary (Prasna) charts, and a **business-plan** recommendation derived from the current Dasha period.

It is built on top of the [`flatlib`](https://github.com/diliprk/flatlib/tree/sidereal) (sidereal branch) and the Swiss Ephemeris ([`pyswisseph`](https://pypi.org/project/pyswisseph/)).

---

## Table of Contents
- [Features](#features)
- [Project Structure](#project-structure)
- [Requirements](#requirements)
- [Setup & Installation](#setup--installation)
- [Running the API](#running-the-api)
- [API Endpoints](#api-endpoints)
- [Example Request](#example-request)
- [How It Works](#how-it-works)
- [Troubleshooting](#troubleshooting)

---

## Features
- 🪐 **Full horoscope data** — planets, houses, KP sub-lords, significators, aspects.
- ⏳ **Vimshottari Dasha** — full Maha/Antar dasha table.
- ❓ **Horary (Prasna)** charts — KP horary number based ascendant computation.
- 💼 **Business Plan engine** — generates business guidance from the current Maha Dasha + Antar Dasha.
- 🌐 **REST API** with auto-generated interactive Swagger docs.

---

## Project Structure
```
VedicAstro-main/
├── VedicAstroAPI.py          # ⭐ Main FastAPI app (run this)
├── requirements.txt          # Python dependencies
├── setup.py                  # Package metadata
├── vedicastro/               # Core astrology engine
│   ├── VedicAstro.py         #   - VedicHoroscopeData class (charts, dasha, significators)
│   ├── horary_chart.py       #   - Horary (Prasna) ascendant logic
│   ├── utils.py
│   └── data/                 #   - KP sub-lord division data
├── business_logic/           # Business-plan recommendation engine
│   ├── business_plan_engine.py
│   └── md_ad_matrix.py
├── Kp_Backend/               # Secondary/experimental backend (needs Swiss Ephemeris files)
│   └── main.py
├── StudyNotebooks/           # Jupyter notebooks explaining the concepts
└── test_suite/               # Tests & verification notebooks
```

---

## Requirements
- **Python 3.11** (recommended — `flatlib`/`pyswisseph` are most stable here)
- **Git** (needed to install `flatlib` from its Git branch)
- A C build toolchain may be required by `pyswisseph` on some systems.

---

## Setup & Installation

Open a terminal **in the project root** (the folder containing `VedicAstroAPI.py`).

### Windows (PowerShell / CMD)
```powershell
# 1. Create a virtual environment
python -m venv astrovenv

# 2. Activate it
astrovenv\Scripts\activate

# 3. Upgrade pip
python -m pip install --upgrade pip

# 4. Install dependencies (this also installs flatlib from Git)
pip install -r requirements.txt
```

### macOS / Linux
```bash
python3 -m venv astrovenv
source astrovenv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

> **Note:** `requirements.txt` pulls `flatlib` from the `sidereal` branch:
> `git+https://github.com/diliprk/flatlib.git@sidereal`
> so Git must be installed and on your PATH.

---

## Running the API

With the virtual environment **activated**, from the project root run:

```bash
uvicorn VedicAstroAPI:app --reload --port 8088
```

Then open in your browser:

- **Interactive API docs (Swagger):** http://127.0.0.1:8088/docs
- **Root / health check:** http://127.0.0.1:8088/

You should see:
```json
{ "message": "Welcome to VedicAstro FastAPI Service!", "info": "Visit http://127.0.0.1:8088/docs" }
```

---

## API Endpoints

| Method | Path                       | Description                                                        |
|--------|----------------------------|--------------------------------------------------------------------|
| `GET`  | `/`                        | Welcome / health check.                                            |
| `POST` | `/get_all_horoscope_data`  | Full natal chart: planets, houses, significators, aspects, dasha. |
| `POST` | `/get_all_horary_data`     | KP Horary (Prasna) chart from a horary number.                    |
| `POST` | `/get_business_plan`       | Business guidance from the current Maha + Antar Dasha.            |

### Request body — `/get_all_horoscope_data` and `/get_business_plan`
```json
{
  "year": 1990,
  "month": 8,
  "day": 15,
  "hour": 10,
  "minute": 30,
  "second": 0,
  "utc": "Asia/Kolkata",
  "latitude": 19.0760,
  "longitude": 72.8777,
  "ayanamsa": "Lahiri",
  "house_system": "Equal"
}
```

### Request body — `/get_all_horary_data`
Same as above plus a `horary_number` (1–249), with KP defaults:
```json
{
  "horary_number": 34,
  "year": 2024,
  "month": 6,
  "day": 24,
  "hour": 10,
  "minute": 30,
  "second": 0,
  "utc": "Asia/Kolkata",
  "latitude": 19.0760,
  "longitude": 72.8777,
  "ayanamsa": "Krishnamurti",
  "house_system": "Placidus"
}
```

---

## Example Request

Using `curl`:
```bash
curl -X POST http://127.0.0.1:8088/get_all_horoscope_data \
  -H "Content-Type: application/json" \
  -d '{"year":1990,"month":8,"day":15,"hour":10,"minute":30,"second":0,"utc":"Asia/Kolkata","latitude":19.0760,"longitude":72.8777,"ayanamsa":"Lahiri","house_system":"Equal"}'
```

The easiest way to test is the built-in Swagger UI at `/docs`, where you can fill in the form and click **Execute**.

---

## How It Works
1. The request supplies **birth date/time, timezone, and location**.
2. `VedicHoroscopeData` (in `vedicastro/VedicAstro.py`) builds a sidereal chart via `flatlib` + Swiss Ephemeris.
3. From the chart it derives **planets, houses, KP significators, aspects, and the Vimshottari Dasha** table.
4. For horary requests, `horary_chart.py` first finds the exact ascendant time matching the horary number.
5. For `/get_business_plan`, `business_logic/` reads the **current Maha + Antar Dasha** and maps it to business recommendations.

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `pip install` fails on `flatlib` | Ensure **Git** is installed and on PATH. |
| `pyswisseph` build error | Use **Python 3.11**; install build tools (Windows: "Build Tools for Visual Studio"). |
| `uvicorn: command not found` | The virtual environment isn't activated, or deps aren't installed. |
| Port `8088` already in use | Run with a different port: `--port 8000`. |
| Horary returns `404` | No ascendant time matched that horary number on that date — try another date/number. |

---

## License
MIT — see project metadata in `setup.py`.

This project builds on the open-source [VedicAstro](https://github.com/diliprk/VedicAstro) library. Dedicated to Parasara MahaRishi, K.S. Krishnamurti, and the teachers who shared this knowledge freely.
