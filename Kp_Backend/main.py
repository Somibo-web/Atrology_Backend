import os
import sys
import swisseph as swe
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import traceback

# 🔥 ADD PROJECT ROOT
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BASE_DIR)

from vedicastro.VedicAstro import VedicHoroscopeData

# 🔥 SET SWISS EPHEMERIS PATH (ONLY THIS IS NEEDED)
EPHE_PATH = os.path.join(BASE_DIR, "sweph", "ephe")
swe.set_ephe_path(EPHE_PATH)

print("✅ Swiss Ephemeris Path:", EPHE_PATH)

app = FastAPI(title="VedicAstro Backend")

class BirthDetails(BaseModel):
    year: int
    month: int
    day: int
    hour: int
    minute: int
    second: int
    latitude: float
    longitude: float

@app.post("/chart")
def generate_chart(data: BirthDetails):
    try:
        astro = VedicHoroscopeData(
            year=data.year,
            month=data.month,
            day=data.day,
            hour=data.hour,
            minute=data.minute,
            second=data.second,
            latitude=data.latitude,
            longitude=data.longitude
        )

        chart = astro.generate_chart()
        planets = astro.get_planets_data_from_chart(chart)
        houses = astro.get_houses_data_from_chart(chart)

        return {
            "status": "success",
            "planets": planets,
            "houses": houses
        }

    except Exception as e:
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))
