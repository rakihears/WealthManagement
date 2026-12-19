Use the team here for better efficiency, accuracy and speed to complete and polish the production Stellarium Sky Live View integration in the sovereign Jyotisha Shastra platform, fix backend API errors, ensure bi-directional location geocoding, and adhere to sovereign zero-cloud governance.

Working directory: d:\Data\WealthManagement
Integrity mode: demo
The team must NOT: copy code from existing open-source projects for core logic; run external scripts or delegate execution to other tools

## Requirements

### R1. Celestial Sky Live View & Interactive Timeline
Integrate the celestial sky live view into the frontend dashboard (`jyotisha_system/frontend/index.html` and `app.js`), featuring a local 360-degree celestial sky dome widget showing altitude, azimuth, right ascension, declination, magnitude, and horizon visibility for the native's birth moment and dynamic timeline scrubbing. Include an embedded or deep-linked Stellarium Web viewer (`https://stellarium-web.org/`) synchronized to exact UTC timestamps and observer geographic coordinates.

### R2. Backend Sky View Endpoint Fix
Fix the 500 internal server error on `GET /api/chart/sky_view` in `jyotisha_system/api/routes_chart.py`. Ensure query parameter parsing and ephemeris calculations execute cleanly and return valid sky dome coordinates for arbitrary dates, times, and observer coordinates.

### R3. Bi-Directional Location and Coordinate Auto-Fetching
Wire the dynamic frontend form with bi-directional auto-fetching between the Place of Birth field and Longitude/Latitude fields using searchable auto-complete for cities across Tamil Nadu, India, and global diaspora hubs. Integrate with the existing `/api/chart/cities?q={query}` and `/api/chart/geocode?lat={lat}&lon={lon}` endpoints in `jyotisha_system/api/routes_chart.py`.

### R4. Astronomical Exactness & Ephemeris Fidelity
Verify and maintain 100% exact geocentric astronomical match with the authentic Kundli baseline in `jyotisha_system/core/astronomy.py`. For DOB 17-12-1987 at 21:30 Chennai (Lat 13.04, Lon 80.15), planetary placements must compute exactly to Meenam: Jupiter & Rahu; Thulam: Moon & Mars; Dhanusu: Sun & Saturn; Vrichikam: Mercury; Makaram: Venus; Kanni: Ketu; Katakam: Lagna; Moon in Vishakha nakshatra with Jupiter Dasa balance of approximately 15 years.

### R5. Sovereign Architecture Compliance & Defect Tracking
Adhere strictly to project rules in `AGENTS.md`: maintain zero cloud dependencies (no external API calls for horoscope/astronomical calculations), preserve existing architectural tiers without cross-contamination, log all bugs and fixes in `REQUIREMENTS_AND_DELIVERABLES_MATRIX.md`, use POSIX bash conventions in `scripts/`, and run testing out-of-band without binding port 8000 or mutating runtime database state.

## Acceptance Criteria

### Backend APIs & Astronomical Calculations
- [ ] `GET /api/chart/sky_view` returns HTTP 200 with JSON payload containing altitude, azimuth, RA, dec, magnitude, and horizon visibility for valid date, time, latitude, and longitude parameters without 500 error.
- [ ] Ephemeris calculation in `jyotisha_system/core/astronomy.py` for DOB 17-12-1987 21:30 Chennai yields Katakam Lagna, Vishakha nakshatra, Jupiter Dasa balance ~15 years, and matches the authentic Kundli planetary positions (Meenam: Jupiter & Rahu; Thulam: Moon & Mars; Dhanusu: Sun & Saturn; Vrichikam: Mercury; Makaram: Venus; Kanni: Ketu).
- [ ] `GET /api/chart/cities?q=Chennai` returns matching city records with city name, state/country, latitude, and longitude.
- [ ] `GET /api/chart/geocode?lat=13.04&lon=80.15` returns valid location details matching the coordinates.

### Frontend Dashboard & UI Features
- [ ] Frontend dashboard displays a 360-degree celestial sky dome widget showing celestial body positions relative to the observer's horizon.
- [ ] Interactive timeline scrubber / progress bar updates the displayed celestial positions when scrubbed forward or backward in time from the native's birth moment.
- [ ] Stellarium Web embed/deep-link generates a valid URL targeting `https://stellarium-web.org/` with the exact UTC timestamp and observer latitude and longitude.
- [ ] Selecting or typing a city in the Place of Birth field auto-populates the Latitude and Longitude fields via `/api/chart/cities`, and entering coordinates resolves the Place of Birth via `/api/chart/geocode`.

### Governance & Testing
- [ ] Out-of-band test suite or test harness (`scripts/harness.sh` or pytest) passes completely without binding to port 8000.
- [ ] Core horoscope and ephemeris calculations execute locally without making external network calls.
- [ ] `REQUIREMENTS_AND_DELIVERABLES_MATRIX.md` documents the sky view feature, the `routes_chart.py` 500 fix (root cause analysis and code resolution), and verification results.
