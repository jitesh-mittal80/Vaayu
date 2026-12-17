# Clear Air Window — Policy & Safety Reference

## CPCB National Air Quality Index (AQI) Breakpoints
- Good (0–50): Minimal impact; normal outdoor practice allowed.
- Satisfactory (51–100): Minor breathing discomfort to sensitive people; standard practice.
- Moderately Polluted (101–200): Breathing discomfort to people with lung/heart disease; consider shortening intense cardio.
- Poor (201–300): Breathing discomfort to most people on prolonged exposure; reduce exertion intensity and duration (MODIFY).
- Very Poor (301–400): Respiratory illness on prolonged exposure; move intense outdoor training indoors (MOVE_INDOORS).
- Severe (401+): Affects healthy people and seriously impacts those with existing conditions; avoid outdoor sports (MOVE_INDOORS).

## CAQM GRAP Outdoor & Exertion Guidance
- Under Poor to Severe AQI (201+), avoid prolonged high-exertion outdoor drills (long sprints, full-pace fielding marathons) during peak morning/evening smog traps.
- Prefer indoor nets or conditioning when PM2.5/AQI is elevated or dispersion is poor.

## Fog Visibility & Stagnation Rules
- Fog Safety Risk (visibility < 0.5 km): Poor sightlines create cricket-ball strike and collision hazards; flag FOG_SAFETY_RISK and favor MOVE_INDOORS or indoor nets.
- High Stagnation (cold temperatures < 14 C, humidity > 70%, calm wind < 6 km/h): Low mixing height traps pollutants near the ground; flag HIGH_STAGNATION and verify local conditions (CHECK_MANUALLY if station data is stale/distant).

