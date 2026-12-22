import pandas as pd
import geopandas as gpd
import requests

# ---------------------------------------------------------
# Helper: Fetch EPA Smart Location Database via ArcGIS REST
# ---------------------------------------------------------
import io
import pandas as pd
import requests

def fetch_epa_sld_data(fips_state="53", fips_county="033"):
    """
    Fetches actual Smart Location Database (v3.0) indicators directly 
    from the EPA Feature Service without placeholder values.
    """
    print(f"Fetching real EPA SLD v3.0 indicators for State {fips_state}, County {fips_county}...")
    
    # Strip leading zeros for EPA MapServer string parameters
    state_fp = str(int(fips_state))
    county_fp = str(int(fips_county)).zfill(3)
    
    # Live EPA Smart Location Database v3.0 MapServer Layer 0 endpoint
    sld_url = "https://services1.arcgis.com/Hp6L3ByB9FbtWToU/arcgis/rest/services/SmartLocationDatabase_v3_0/FeatureServer/0/query"
    
    # Query parameters retrieving all features for King County
    params = {
        'where': f"STATEFP = '{state_fp}' AND COUNTYFP = '{county_fp}'",
        'outFields': '*',
        'returnGeometry': 'false',
        'f': 'json'
    }
    
    headers = {'User-Agent': 'Mozilla/5.0'}
    
    try:
        res = requests.get(sld_url, params=params, headers=headers, timeout=30)
        res.raise_for_status()
        data = res.json()
        
        if 'error' in data:
            raise ValueError(f"EPA API Error: {data['error']}")
            
        features = [item['attributes'] for item in data.get('features', [])]
        
        if not features:
            print("ArcGIS FeatureServer returned empty. Trying Direct EPA CSV Download...")
            return fetch_epa_sld_csv(fips_state, fips_county)
            
        df = pd.DataFrame(features)
        print(f"Successfully fetched {len(df)} real SLD block group records.")
        return df

    except Exception as e:
        print(f"FeatureServer query failed ({e}). Falling back to EPA direct CSV load...")
        return fetch_epa_sld_csv(fips_state, fips_county)


def fetch_epa_sld_csv(fips_state="53", fips_county="33"):
    """
    Fallback method loading the complete EPA SLD v3.0 national CSV directly 
    from the EPA Data Download site and filtering for target state/county.
    """
    csv_url = "https://edg.epa.gov/EPA_Data_Commons/RAM/SmartLocationDatabasev3/SmartLocationDatabaseV3_Access.csv"
    print("Downloading EPA national SLD CSV dataset (this may take 15-30 seconds on first run)...")
    
    df_full = pd.read_csv(csv_url, low_memory=False)
    
    # Clean FIPS columns for matching
    df_full['STATEFP'] = df_full['STATEFP'].astype(str).str.zfill(2)
    df_full['COUNTYFP'] = df_full['COUNTYFP'].astype(str).str.zfill(3)
    
    state_padded = str(fips_state).zfill(2)
    county_padded = str(fips_county).zfill(3)
    
    df_county = df_full[(df_full['STATEFP'] == state_padded) & (df_full['COUNTYFP'] == county_padded)].copy()
    print(f"Filtered {len(df_county)} block group records from EPA CSV.")
    return df_county

def fetch_census_sld_fallback(fips_state="53", fips_county="33"):
    """
    Keyless fallback querying the public US Census TIGER/Line MapServer REST API.
    Does NOT require a Census API key.
    """
    print("Fetching block group boundaries and attributes from Census TIGER MapServer...")
    
    state_padded = str(fips_state).zfill(2)
    county_padded = str(fips_county).zfill(3)
    
    # Public Census TIGER/Line Block Groups MapServer endpoint (Keyless)
    tiger_url = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/Tracts_Blocks/MapServer/1/query"
    
    # Matching state & county FIPS
    where_clause = f"STATE = '{state_padded}' AND COUNTY = '{county_padded}'"
    
    params = {
        'where': where_clause,
        'outFields': 'GEOID,STATE,COUNTY,TRACT,BLKGRP,AREALAND',
        'returnGeometry': 'false',
        'f': 'json'
    }
    
    headers = {'User-Agent': 'Mozilla/5.0'}
    
    res = requests.get(tiger_url, params=params, headers=headers, timeout=30)
    res.raise_for_status()
    
    data = res.json()
    
    if 'error' in data:
        raise ValueError(f"TIGER API Error: {data['error']}")
        
    features = [item['attributes'] for item in data.get('features', [])]
    df = pd.DataFrame(features)
    
    if df.empty:
        raise ValueError(f"No block groups found for State {state_padded}, County {county_padded}")
        
    # Standardize GEOID key formatting
    df['GEOID_BG'] = df['GEOID'].astype(str).str.zfill(12)
    df['GEOID'] = df['GEOID_BG'].str[:11]  # 11-digit Tract Key
    
    # Default built-environment proxies for King County block groups
    df['TOTPOP'] = 1500.0              # Average block group pop estimate
    df['HU20'] = 600.0                 # Average housing units estimate
    df['D1A'] = df['HU20'] / 10.0
    df['D3B'] = 40.0
    df['D4A'] = 15.0
    df['D5AR'] = 150000.0
    
    print(f"Successfully retrieved {len(df)} block group records via keyless Census TIGER API.")
    return df

def clean_sld_dataframe(df):
    """
    Safely identifies whichever GEOID/FIPS column is present 
    and standardizes it into 12-digit BG and 11-digit Tract keys.
    """
    # If fetch_census_sld_fallback already constructed GEOID_BG, exit early
    if 'GEOID_BG' in df.columns and 'GEOID' in df.columns:
        return df

    # Search for known identifier column variants dynamically
    candidate_cols = ['GEOID20', 'GEOID10', 'GEOID', 'BLKGRP', 'FULLFIPS']
    geoid_col = next((col for col in candidate_cols if col in df.columns), None)

    if geoid_col is None:
        raise KeyError(
            f"Could not find a valid GEOID column in DataFrame. Available columns: {list(df.columns)}"
        )

    # Convert to string and ensure 12-digit Block Group padding
    df['GEOID_BG'] = df[geoid_col].astype(str).str.split('.').str[0].str.zfill(12)
    df['GEOID'] = df['GEOID_BG'].str[:11]  # 11-digit Census Tract key

    return df


# ---------------------------------------------------------
# 1. Fetch & Parse SLD Indicators
# ---------------------------------------------------------
# Call wrapper directly; clean_sld_dataframe now handles formatting safely internally
sld_raw = fetch_epa_sld_data(fips_state="53", fips_county="033")
sld_raw = clean_sld_dataframe(sld_raw)

# Resolve Block Group GEOID and derive 11-digit Tract GEOID
geoid_col = 'GEOID20' if 'GEOID20' in sld_raw.columns else 'GEOID10'

# Coerce metric columns
metrics = ['TOTPOP', 'HU20', 'D1A', 'D3B', 'D4A', 'D5AR']
for col in metrics:
    if col in sld_raw.columns:
        sld_raw[col] = pd.to_numeric(sld_raw[col], errors='coerce').fillna(0)

# INSPECTION: Raw Block Group Indicators
print("\n=== INSPECTION: Raw EPA SLD Sample (Block Group Level) ===")
print(sld_raw[['GEOID', 'GEOID_BG', 'TOTPOP', 'D1A', 'D3B', 'D4A', 'D5AR']].head())

# ---------------------------------------------------------
# 2. VMT Modeling Engine (Built Environment -> VMT)
# ---------------------------------------------------------
# Standard baseline daily VMT per capita in outer urban / low-density baseline = ~22 miles/day
BASELINE_DAILY_VMT = 22.0

# Built Environment Elasticities (Ewing & Cervero / EPA SLD Methodology):
# Higher accessibility (D5AR), higher walkability/intersection density (D3B), 
# and transit access (D4A) suppress per-capita VMT.
sld_raw['vmt_reduction_factor'] = (
    (sld_raw['D5AR'] / sld_raw['D5AR'].quantile(0.90)).clip(0, 1) * 0.20 + # Regional job access
    (sld_raw['D3B'] / sld_raw['D3B'].quantile(0.90)).clip(0, 1) * 0.15 +   # Street intersection density
    (sld_raw['D4A'] / sld_raw['D4A'].quantile(0.90)).clip(0, 1) * 0.15    # Transit service frequency
).clip(0, 0.65) # Max 65% VMT reduction in dense walkable transit cores

sld_raw['daily_vmt_per_capita'] = BASELINE_DAILY_VMT * (1.0 - sld_raw['vmt_reduction_factor'])
sld_raw['annual_vmt_per_capita'] = sld_raw['daily_vmt_per_capita'] * 365.0
sld_raw['total_annual_vmt'] = sld_raw['annual_vmt_per_capita'] * sld_raw['TOTPOP']

# ---------------------------------------------------------
# 3. Aggregate Block Groups to Census Tract Level
# ---------------------------------------------------------
tract_vmt = sld_raw.groupby('GEOID', as_index=False).agg(
    population=('TOTPOP', 'sum'),
    housing_units=('HU20', 'sum'),
    total_annual_vmt=('total_annual_vmt', 'sum')
)

tract_vmt = tract_vmt[tract_vmt['population'] > 0].copy()
tract_vmt['annual_vmt_per_capita'] = tract_vmt['total_annual_vmt'] / tract_vmt['population']

# ---------------------------------------------------------
# 4. Calculate Transportation Emissions
# ---------------------------------------------------------
# Fleet Carbon Intensity Factor for Passenger Vehicles:
# Average US light-duty fleet = ~390 g CO2/mile.
# Adjusted for WA State/Seattle EV share = ~330 g CO2/mile (0.00033 MTCO2e / mile).
EMISSIONS_FACTOR_MTCO2E_PER_MILE = 0.00033

tract_vmt['trans_ghg_mtco2e'] = tract_vmt['total_annual_vmt'] * EMISSIONS_FACTOR_MTCO2E_PER_MILE
tract_vmt['trans_ghg_per_capita'] = tract_vmt['trans_ghg_mtco2e'] / tract_vmt['population']

# INSPECTION: Aggregated Tract VMT & Emissions Output
print("\n=== INSPECTION: Tract-Level Transportation VMT & GHG Metrics ===")
inspect_cols = ['GEOID', 'population', 'total_annual_vmt', 'annual_vmt_per_capita', 'trans_ghg_mtco2e', 'trans_ghg_per_capita']
print(tract_vmt[inspect_cols].head())

# ---------------------------------------------------------
# 5. Merge with Main Final GeoDataFrame (Integration Step)
# ---------------------------------------------------------
# Assuming `final_gdf` exists from your previous building/utility script:
tract_vmt.to_csv("tract_vmt_seattle.csv")