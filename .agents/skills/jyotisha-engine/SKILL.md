---
name: jyotisha-engine
description: >-
  Expert Vedic and South Indian Tamil Jyotisha Shastra calculation and interpretation engine.
  Computes planetary positions with Lahiri ayanamsa, ascendant (lagna), 12 bhavas,
  divisional charts (D1 Rasi, D9 Navamsa), Vimshottari Dasa-Bhukti timelines, classical yogas,
  Tamil 10 Poruthams for marriage compatibility, Sevvai (Mars) dosha, and local RAG retrieval
  from Brihat Parashara Hora Shastra and Jathaka Alankaram.
---

# Jyotisha Engine Skill

This skill guides the agent in performing exact astronomical and astrological calculations
for Vedic and South Indian (Tamil) astrology, formulating shastra-compliant interpretations,
and presenting structured dual-screen outputs.

## Capabilities

1. **Vedic Ephemeris & Astronomy**:
   - Calculates Julian Day, Local Sidereal Time, and Sidereal Longitudes for 9 Grahas:
     Surya (Sun), Chandra (Moon), Mangala/Sevvai (Mars), Budha (Mercury), Guru (Jupiter),
     Sukra (Venus), Sani (Saturn), Rahu, and Ketu.
   - Applies Chitrapaksha / Lahiri Ayanamsa.
   - Computes Ascendant (Lagna) and 12 Bhava cusps.
   - Calculates 27 Nakshatras and 108 Padas.

2. **Divisional Charts (Vargas)**:
   - D1: Rasi Chart (South Indian 12-square fixed grid & North Indian rotating diamond).
   - D9: Navamsa Chart (Spouse, dharma, inner planetary dignity).
   - D10: Dasamsa (Career, status, achievements).

3. **Vimshottari Dasha System**:
   - Computes Dasa balance at birth from Moon's nakshatra longitude.
   - Generates exact nested timeline: Mahadasha, Antardasha (Bhukti), and Pratyantardasha.

4. **Yogas & Doshas**:
   - Raja Yogas, Dhana Yogas, Gaja Kesari, Pancha Mahapurusha Yogas, Viparita Raja Yogas.
   - Sevvai / Manglik Dosha analysis with classical Tamil exceptions from *Jathaka Alankaram*.
   - 10 Poruthams (Dhinam, Ganam, Mahendram, Sthree Dheergam, Yoni, Rasi, Rasiyadhipathi, Vasiyam, Rajju, Vedhai).

5. **Local RAG Retrieval**:
   - Ingests and queries classical shastras (Parashari, Jaimini, Jathaka Alankaram, Saravali).
   - Retrieves shlokas and Tamil verses with verified citations.

