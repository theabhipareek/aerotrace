# Pollutants: PM2.5, PM10, NO2, SO2, CO, O3
# Severe upper bounds are from CPCB's calculator:
# https://app.cpcbccr.com/ccr_docs/AQI-Calculator.xls

import math

BP = {
    'PM2.5': [(0, 30, 0, 50), (31, 60, 51, 100), (61, 90, 101, 200),
              (91, 120, 201, 300), (121, 250, 301, 400), (251, 380, 401, 500)],
    'PM10':  [(0, 50, 0, 50), (51, 100, 51, 100), (101, 250, 101, 200),
              (251, 350, 201, 300), (351, 430, 301, 400), (431, 510, 401, 500)],
    'NO2':   [(0, 40, 0, 50), (41, 80, 51, 100), (81, 180, 101, 200),
              (181, 280, 201, 300), (281, 400, 301, 400), (401, 520, 401, 500)],
    'SO2':   [(0, 40, 0, 50), (41, 80, 51, 100), (81, 380, 101, 200),
              (381, 800, 201, 300), (801, 1600, 301, 400), (1601, 2620, 401, 500)],
    'CO':    [(0, 1.0, 0, 50), (1.1, 2.0, 51, 100), (2.1, 10.0, 101, 200),
              (10.1, 17.0, 201, 300), (17.1, 34.0, 301, 400), (34.1, 50.0, 401, 500)],
    'O3':    [(0, 50, 0, 50), (51, 100, 51, 100), (101, 168, 101, 200),
              (169, 208, 201, 300), (209, 748, 301, 400), (749, 1000, 401, 500)],
}

UNITS = {'PM2.5': 'ug/m3', 'PM10': 'ug/m3', 'NO2': 'ug/m3',
         'SO2': 'ug/m3', 'CO': 'mg/m3', 'O3': 'ug/m3'}

HEALTH = {
    'Good': 'Minimal impact.',
    'Satisfactory': 'May cause minor breathing discomfort to sensitive people.',
    'Moderate': 'May cause breathing discomfort to people with lung disease such as asthma, '
                'and discomfort to people with heart disease, children and older adults.',
    'Poor': 'May cause breathing discomfort to people on prolonged exposure, '
            'and discomfort to people with heart disease with short exposure.',
    'Very Poor': 'May cause respiratory illness to people on prolonged exposure. '
                 'Effect may be more pronounced in people with lung and heart diseases.',
    'Severe': 'May cause respiratory effects even on healthy people and serious health '
              'impacts on people with lung/heart diseases.',
}

def sub_index(c, bps):
    prev_c, prev_i = 0, 0
    for c_lo, c_hi, i_lo, i_hi in bps:
        if c < c_lo:  # between two bands: join them
            c_lo, c_hi, i_lo, i_hi = prev_c, c_lo, prev_i, i_lo
        if c <= c_hi:
            return (i_hi - i_lo) / (c_hi - c_lo) * (c - c_lo) + i_lo
        prev_c, prev_i = c_hi, i_hi
    return 500.0

def round_index(aqi):
    return int(round(aqi, 6) + 0.5)  # half-up; round(aqi, 6) removes float noise

def category(aqi):
    aqi = round_index(aqi)  # CPCB categories are integer ranges
    if aqi <= 50:  return 'Good'
    if aqi <= 100: return 'Satisfactory'
    if aqi <= 200: return 'Moderate'
    if aqi <= 300: return 'Poor'
    if aqi <= 400: return 'Very Poor'
    return 'Severe'

print("AQI Calculator (CPCB method)")
print("Press Enter to skip a pollutant. Need at least 3, including PM2.5 or PM10.\n")

values = {}
for p in BP:
    s = input(f"Enter {p} ({UNITS[p]}): ").strip()
    if s:
        try:
            v = float(s)
            if not math.isfinite(v):
                print("Invalid number, skipped", p)
            elif v < 0:
                print("Negative value, skipped", p)
            else:
                values[p] = v
        except ValueError:
            print("Invalid number, skipped", p)

if len(values) < 3 or not ('PM2.5' in values or 'PM10' in values):
    print("\nNeed at least 3 pollutants including PM2.5 or PM10.")
else:
    results = {p: sub_index(c, BP[p]) for p, c in values.items()}
    dom = max(results, key=results.get)
    aqi = results[dom]

    print("\n" + "=" * 62)
    print(f"{'Pollutant':<10}{'Conc.':>10} {'Unit':<8}{'Sub-Index':>10}  Category")
    print("=" * 62)
    for p, i in results.items():
        print(f"{p:<10}{values[p]:>10} {UNITS[p]:<8}{i:>10.2f}  {category(i)}")
    print("=" * 62)
    print(f"Overall AQI        : {aqi:.2f} (~{round_index(aqi)})")
    print(f"Category           : {category(aqi)}")
    print(f"Dominant Pollutant : {dom}")
    print(f"Health Advisory    : {HEALTH[category(aqi)]}")
    print("=" * 62)

    print("\n--- Sub-Index Visualization ---")
    for p, i in results.items():
        mark = ' (Dominant)' if p == dom else ''
        print(f"{p:<6} | {'#' * int(i / 10):<50} {i:.2f}{mark}")

