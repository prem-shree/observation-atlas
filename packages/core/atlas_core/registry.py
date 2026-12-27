"""The reviewed source registry.

A source is listed here only after its terms were read. `media_policy` is the permission that
follows from those terms: `proxy` (we may relay images), `direct` (the browser loads from the
provider), `link_only` (metadata plus a link), `none` (no media).
"""

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    organization: str
    adapter: str
    category: str
    api_endpoint: str
    license_name: str
    license_tier: str
    attribution_text: str
    attribution_url: str
    allowed_hosts: tuple[str, ...]
    interval_sec: int
    min_interval_sec: int
    review: str
    homepage: str = ""
    docs_url: str = ""
    auth: str = "none"
    required_env: tuple[str, ...] = ()
    license_url: str = ""
    terms_url: str = ""
    rate_limit: str = "Not published"
    update_frequency: str = ""
    coverage: str = "Global"
    coverage_bbox: tuple[float, ...] | None = None
    data_format: str = "JSON"
    redistribution: bool = True
    media_policy: str = "none"
    daily_budget: int | None = None
    enabled: bool = True
    notes: str = ""
    config: dict = field(default_factory=dict)

    def row(self) -> dict:
        d = asdict(self)
        d.pop("review")
        for k in ("allowed_hosts", "required_env"):
            d[k] = list(d[k])
        d["coverage_bbox"] = list(self.coverage_bbox) if self.coverage_bbox else None
        return d


HOUR, DAY = 3600, 86400
CC_BY = "https://creativecommons.org/licenses/by/4.0/"
CALTRANS = "cwwp2.dot.ca.gov"

SOURCES: tuple[Source, ...] = (
    # Traffic cameras
    Source(
        "tfl_jamcams", "TfL JamCams", "Transport for London", "tfl_jamcams", "traffic_camera",
        "https://api.tfl.gov.uk/Place/Type/JamCam", "TfL Transport Data Service licence (OGL v2.0 based)",
        "open_attribution", "Powered by TfL Open Data", "https://tfl.gov.uk/info-for/open-data-users/",
        ("api.tfl.gov.uk", "s3-eu-west-1.amazonaws.com/jamcams.tfl.gov.uk/"), 900, 300,
        "Licence is based on OGL v2.0 with TfL amendments; attribution statement required. TfL's page blocks "
        "automated reading, so the terms were confirmed from a search summary of it, not from the page itself.",
        docs_url="https://api.tfl.gov.uk/", license_url="https://tfl.gov.uk/corporate/terms-and-conditions/transport-data-service",
        terms_url="https://tfl.gov.uk/corporate/terms-and-conditions/transport-data-service",
        rate_limit="500 calls per minute per feed", update_frequency="Images and clips about every 5 minutes",
        coverage="Greater London", coverage_bbox=(-0.51, 51.28, 0.33, 51.69), media_policy="proxy",
        notes="Short MP4 clips are played directly from TfL's public bucket."),
    Source(
        "caltrans_cctv", "Caltrans CCTV", "California Department of Transportation", "caltrans_cctv", "traffic_camera",
        "https://cwwp2.dot.ca.gov/data/d7/cctv/cctvStatusD07.json", "Public domain (Caltrans Conditions of Use)",
        "public_domain", "Courtesy of Caltrans", "https://cwwp2.dot.ca.gov/documentation/cctv/cctv.htm",
        (CALTRANS, "wzmedia.dot.ca.gov"), 6 * HOUR, HOUR,
        "Documentation states the data sets are available for integration at no charge; Conditions of Use place site "
        "information in the public domain unless marked otherwise.",
        docs_url="https://cwwp2.dot.ca.gov/documentation/cctv/cctv.htm", license_url="https://dot.ca.gov/conditions-of-use",
        terms_url="https://dot.ca.gov/conditions-of-use", update_frequency="Metadata as necessary; stills every 1-15 minutes",
        coverage="California, 12 districts", coverage_bbox=(-124.5, 32.5, -114.1, 42.0), media_policy="proxy",
        notes="HLS streams are played directly from Caltrans. Caltrans does not archive footage and neither does the Atlas."),
    Source(
        "lta_traffic_images", "LTA Traffic Images", "Land Transport Authority, Singapore", "lta_traffic_images",
        "traffic_camera", "https://api.data.gov.sg/v1/transport/traffic-images", "Singapore Open Data Licence v1.0",
        "open_attribution", "Contains information from Traffic Images, data.gov.sg, under the Singapore Open Data Licence v1.0",
        "https://data.gov.sg/", ("api.data.gov.sg", "images.data.gov.sg"), 120, 60,
        "Licence grants worldwide, royalty-free use, redistribution and adaptation with a source notice.",
        docs_url="https://data.gov.sg/", license_url="https://data.gov.sg/open-data-licence",
        terms_url="https://data.gov.sg/open-data-licence", update_frequency="About every 1-5 minutes",
        coverage="Singapore", coverage_bbox=(103.6, 1.15, 104.1, 1.48), media_policy="proxy"),
    Source(
        "digitraffic_weathercam", "Digitraffic Road Weather Cameras", "Fintraffic", "digitraffic_weathercam",
        "traffic_camera", "https://tie.digitraffic.fi/api/weathercam/v1/stations", "CC BY 4.0", "open_attribution",
        "Source: Fintraffic / digitraffic.fi, license CC 4.0 BY", "https://www.digitraffic.fi/en/road-traffic/",
        ("tie.digitraffic.fi", "weathercam.digitraffic.fi"), 600, 300,
        "Terms of service license the open data CC BY 4.0 with attribution and a link to the original.",
        docs_url="https://www.digitraffic.fi/en/road-traffic/", license_url=CC_BY,
        terms_url="https://www.digitraffic.fi/en/terms-of-service/", rate_limit="Per-IP limits; Digitraffic-User header requested",
        update_frequency="Images about every 10 minutes", coverage="Finland", coverage_bbox=(19.5, 59.7, 31.6, 70.1),
        media_policy="proxy"),
    Source(
        "hk_td_snapshots", "Hong Kong Traffic Snapshots", "Transport Department, HKSAR", "hk_td_snapshots", "traffic_camera",
        "https://static.data.gov.hk/td/traffic-snapshot-images/code/Traffic_Camera_Locations_En.xml",
        "DATA.GOV.HK Terms and Conditions of Use", "open_attribution",
        "Transport Department, HKSAR Government, via DATA.GOV.HK", "https://data.gov.hk/en/",
        ("static.data.gov.hk", "tdcctv.data.one.gov.hk"), DAY, 6 * HOUR,
        "Terms allow distribution and reproduction, commercial and non-commercial, with source acknowledgement.",
        docs_url="https://data.gov.hk/en-data/dataset/hk-td-tis_2-traffic-snapshot-images",
        license_url="https://data.gov.hk/en/terms-and-conditions", terms_url="https://data.gov.hk/en/terms-and-conditions",
        update_frequency="Snapshots about every 2 minutes", coverage="Hong Kong", coverage_bbox=(113.8, 22.1, 114.5, 22.6),
        data_format="XML", media_policy="proxy"),
    Source(
        "nsw_live_traffic", "Live Traffic NSW Cameras", "Transport for NSW", "nsw_live_traffic", "traffic_camera",
        "https://data.livetraffic.com/cameras/traffic-cam.json", "Creative Commons Attribution (dataset page)",
        "open_attribution", "Source: Transport for NSW", "https://www.livetraffic.com/",
        ("data.livetraffic.com",), DAY, 6 * HOUR,
        "The dataset page marks the camera list Creative Commons Attribution. The page does not state that the images "
        "themselves may be relayed, so only locations and links are used.",
        docs_url="https://opendata.transport.nsw.gov.au/dataset/live-traffic-cameras",
        license_url="https://creativecommons.org/licenses/by/4.0/",
        terms_url="https://opendata.transport.nsw.gov.au/dataset/live-traffic-cameras", update_frequency="As cameras change",
        coverage="New South Wales", coverage_bbox=(141, -37.6, 153.7, -28.1), data_format="GeoJSON", media_policy="link_only"),
    # Public webcams
    Source(
        "ndbc_buoycam", "NDBC BuoyCAMs", "NOAA National Data Buoy Center", "ndbc_buoycam", "webcam",
        "https://www.ndbc.noaa.gov/buoycams.php", "U.S. Government work, public domain", "public_domain",
        "NOAA National Data Buoy Center", "https://www.ndbc.noaa.gov/buoycams.shtml", ("www.ndbc.noaa.gov",), 1800, 900,
        "NWS disclaimer: information is in the public domain unless noted otherwise and may be used for any lawful purpose.",
        docs_url="https://www.ndbc.noaa.gov/buoycams.shtml", license_url="https://www.weather.gov/disclaimer",
        terms_url="https://www.weather.gov/disclaimer", update_frequency="Hourly in daylight",
        coverage="U.S. coastal waters and open ocean", media_policy="proxy"),
    Source(
        "usgs_ashcam", "Volcano Webcams", "U.S. Geological Survey", "usgs_ashcam", "webcam",
        "https://volcview.wr.usgs.gov/ashcam-api/webcamApi/webcams", "U.S. Government work, public domain", "public_domain",
        "U.S. Geological Survey Volcano Hazards Program", "https://www.usgs.gov/programs/VHP", ("volcview.wr.usgs.gov",), 900, 600,
        "USGS-authored data is public domain. Cameras run by partners (FAA and others) are shown as metadata with a link.",
        docs_url="https://volcview.wr.usgs.gov/ashcam-api/",
        license_url="https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits",
        terms_url="https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits",
        update_frequency="Varies by camera, 1-30 minutes", coverage="U.S. volcanoes", media_policy="proxy"),
    # Aviation
    Source(
        "ourairports", "OurAirports", "OurAirports", "ourairports", "aviation",
        "https://davidmegginson.github.io/ourairports-data/airports.csv", "Public domain", "public_domain",
        "Airport data: OurAirports", "https://ourairports.com/data/", ("davidmegginson.github.io/ourairports-data/",), 7 * DAY, DAY,
        "Terms of use: all data is released to the public domain; credit is welcome, not required.",
        docs_url="https://ourairports.com/help/data-dictionary.html", license_url="https://ourairports.com/data/",
        terms_url="https://ourairports.com/data/", update_frequency="Nightly", data_format="CSV"),
    Source(
        "adsb_lol", "adsb.lol Aircraft", "adsb.lol", "adsb_lol", "aviation", "https://api.adsb.lol/v2/lat/51.5/lon/-0.3/dist/250",
        "ODbL 1.0", "open_share_alike", "Aircraft data: adsb.lol, available under the ODbL 1.0", "https://www.adsb.lol/",
        ("api.adsb.lol",), 185, 15, "API documentation: open to everyone, ODbL 1.0, 500 requests per day without a key.",
        docs_url="https://api.adsb.lol/docs", license_url="https://opendatacommons.org/licenses/odbl/1-0/",
        terms_url="https://www.adsb.lol/docs/open-data/api/", rate_limit="500 requests/day per IP without a key",
        update_frequency="Seconds at source; this deployment samples one configured region per run",
        coverage="Configured 250 nm regions (ADSB_HUBS)", daily_budget=500,
        notes="Community receivers, so coverage is uneven. ODbL share-alike applies to derived databases."),
    Source(
        "opensky", "OpenSky Network", "The OpenSky Network", "opensky", "aviation", "https://opensky-network.org/api/states/all",
        "OpenSky terms of use", "restricted", "Aircraft data: The OpenSky Network, https://opensky-network.org",
        "https://opensky-network.org/", ("opensky-network.org", "auth.opensky-network.org"), 300, 90,
        "Disabled until the operator supplies an account and has confirmed their use fits OpenSky's terms.",
        docs_url="https://openskynetwork.github.io/opensky-api/rest.html", terms_url="https://opensky-network.org/about/terms-of-use",
        auth="OAuth2 client credentials", required_env=("OPENSKY_CLIENT_ID", "OPENSKY_CLIENT_SECRET"),
        rate_limit="4,000 credits/day for standard accounts", update_frequency="10 seconds", redistribution=False,
        daily_budget=900, enabled=False,
        notes="Not exercised against the live service: it was unreachable from the build environment and needs an account."),
    # Maritime
    Source(
        "digitraffic_ais", "Digitraffic Vessel Traffic", "Fintraffic", "digitraffic_ais", "maritime",
        "https://meri.digitraffic.fi/api/ais/v1/locations", "CC BY 4.0", "open_attribution",
        "Source: Fintraffic / digitraffic.fi, license CC 4.0 BY", "https://www.digitraffic.fi/en/marine-traffic/",
        ("meri.digitraffic.fi",), 60, 30, "Terms of service license the open data CC BY 4.0.",
        docs_url="https://www.digitraffic.fi/en/marine-traffic/", license_url=CC_BY,
        terms_url="https://www.digitraffic.fi/en/terms-of-service/", rate_limit="Per-IP limits; Digitraffic-User header requested",
        update_frequency="Continuous AIS", coverage="Baltic Sea, Finnish coastal receivers", coverage_bbox=(16, 57.5, 31, 66)),
    Source(
        "natural_earth_ports", "World Ports", "Natural Earth", "natural_earth_ports", "maritime",
        "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_ports.geojson",
        "Public domain", "public_domain", "Made with Natural Earth", "https://www.naturalearthdata.com/",
        ("raw.githubusercontent.com/nvkelso/natural-earth-vector/",), 30 * DAY, DAY, "Terms of use: all versions are in the public domain; no permission needed.",
        docs_url="https://www.naturalearthdata.com/downloads/10m-cultural-vectors/ports/",
        license_url="https://www.naturalearthdata.com/about/terms-of-use/",
        terms_url="https://www.naturalearthdata.com/about/terms-of-use/", update_frequency="Occasional releases", data_format="GeoJSON"),
    # Weather
    Source(
        "awc_metar", "Airport Weather (METAR)", "NOAA Aviation Weather Center", "awc_metar", "weather",
        "https://aviationweather.gov/data/cache/metars.cache.csv.gz", "U.S. Government work, public domain", "public_domain",
        "NOAA/NWS Aviation Weather Center", "https://aviationweather.gov/", ("aviationweather.gov",), 300, 60,
        "API page recommends the cache files for full data sets; NWS information is public domain.",
        docs_url="https://aviationweather.gov/data/api/", license_url="https://www.weather.gov/disclaimer",
        terms_url="https://www.weather.gov/disclaimer", rate_limit="Keep requests limited; cache files preferred",
        update_frequency="Cache rebuilt every minute; stations report hourly or faster", data_format="CSV (gzip)"),
    Source(
        "ndbc_obs", "Ocean Buoys and Coastal Stations", "NOAA National Data Buoy Center", "ndbc_obs", "weather",
        "https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt", "U.S. Government work, public domain", "public_domain",
        "NOAA National Data Buoy Center", "https://www.ndbc.noaa.gov/", ("www.ndbc.noaa.gov",), 600, 300,
        "NWS disclaimer: public domain unless noted otherwise.", docs_url="https://www.ndbc.noaa.gov/docs/ndbc_web_data_guide.pdf",
        license_url="https://www.weather.gov/disclaimer", terms_url="https://www.weather.gov/disclaimer",
        update_frequency="Every 5-60 minutes", data_format="Text, XML"),
    # Satellites
    Source(
        "celestrak_gp", "CelesTrak Orbital Elements", "CelesTrak", "celestrak_gp", "satellite",
        "https://celestrak.org/NORAD/elements/gp.php", "CelesTrak usage policy", "open_attribution",
        "Orbital data: CelesTrak", "https://celestrak.org/", ("celestrak.org",), 6 * HOUR, 2 * HOUR,
        "Usage policy asks for one download per update, CSV format, and no more often than every 2 hours.",
        docs_url="https://celestrak.org/NORAD/documentation/gp-data-formats.php", license_url="https://celestrak.org/usage-policy.php",
        terms_url="https://celestrak.org/usage-policy.php", rate_limit="Once per group per 2 hours", update_frequency="Every 2 hours",
        coverage="Earth orbit", data_format="CSV (OMM)",
        config={"groups": ["stations", "weather", "gps-ops", "galileo", "resource", "visual"]},
        notes="Positions are SGP4 estimates from published elements, not tracking measurements."),
    # Infrastructure
    Source(
        "wri_power_plants", "Global Power Plant Database", "World Resources Institute", "wri_power_plants", "infrastructure",
        "https://raw.githubusercontent.com/wri/global-power-plant-database/master/output_database/global_power_plant_database.csv",
        "CC BY 4.0", "open_attribution", "Global Power Plant Database v1.3.0, World Resources Institute, CC BY 4.0",
        "https://datasets.wri.org/", ("raw.githubusercontent.com/wri/global-power-plant-database/",), 30 * DAY, DAY,
        "Published by WRI under CC BY 4.0.", docs_url="https://github.com/wri/global-power-plant-database",
        license_url=CC_BY, terms_url="https://github.com/wri/global-power-plant-database",
        update_frequency="Archived release (2021)", data_format="CSV",
        notes="WRI no longer maintains this data set. Values reflect the 2021 release."),
    Source(
        "ourairports_navaids", "Radio Navigation Aids", "OurAirports", "ourairports_navaids", "infrastructure",
        "https://davidmegginson.github.io/ourairports-data/navaids.csv", "Public domain", "public_domain",
        "Navaid data: OurAirports", "https://ourairports.com/data/", ("davidmegginson.github.io/ourairports-data/",), 7 * DAY, DAY,
        "Terms of use: all data is released to the public domain.", docs_url="https://ourairports.com/help/data-dictionary.html",
        license_url="https://ourairports.com/data/", terms_url="https://ourairports.com/data/",
        update_frequency="Nightly", data_format="CSV"),
)

DEMO_SOURCE = Source(
    "demo", "Demonstration Data", "Observation Atlas", "demo", "webcam", "https://localhost/", "Synthetic, not real", "demo",
    "Synthetic demonstration data", "", (), DAY, DAY, "Synthetic records for offline demonstrations. Never mixed with a real source.",
    redistribution=True, notes="Loaded only when SEED_DEMO=true. Every record is labelled DEMO.")

# Reviewed and left out. Kept so the decision is on record.
REJECTED: tuple[tuple[str, str, str, str], ...] = (
    ("nyc_dot_cameras", "NYC DOT Traffic Cameras",
     "The endpoint answers, but no terms permitting redistribution could be read. Needs written confirmation from NYC DOT.",
     "https://webcams.nyctmc.org/"),
    ("nzta_cameras", "NZTA Traffic Cameras",
     "The API terms could not be read during review, and search results did not establish the image licence.",
     "https://nzta.govt.nz/traffic-and-travel-information/use-our-data/terms-of-use"),
    ("iceland_road_cameras", "Icelandic Road Administration Cameras", "No published licence found for the camera feed.",
     "https://www.vegagerdin.is/"),
    ("nga_world_port_index", "NGA World Port Index",
     "Public domain and richer than Natural Earth, but the service returned HTTP 503 throughout the review.", "https://msi.nga.mil/"),
)

SOURCES_BY_ID = {s.id: s for s in (*SOURCES, DEMO_SOURCE)}
CATEGORIES: dict[str, dict] = {
    "traffic_camera": {"label": "Traffic Cameras", "subcategories": {
        "highway": "Highway", "urban": "Urban", "road_weather": "Road weather"}},
    "webcam": {"label": "Public Webcams", "subcategories": {"ocean": "Ocean buoys", "volcano": "Volcanoes"}},
    "aviation": {"label": "Airports & Aviation", "subcategories": {
        "aircraft": "Aircraft", "large_airport": "Large airports", "medium_airport": "Medium airports",
        "small_airport": "Small airfields", "seaplane_base": "Seaplane bases", "heliport": "Heliports"}},
    "maritime": {"label": "Maritime & Ports", "subcategories": {
        "port": "Ports", "cargo": "Cargo", "tanker": "Tankers", "passenger": "Passenger", "vessel": "Other vessels"}},
    "weather": {"label": "Weather Stations", "subcategories": {"airport": "Airport stations", "marine": "Buoys & coastal"}},
    "satellite": {"label": "Satellite Tracking", "subcategories": {
        "station": "Space stations", "weather_sat": "Weather", "navigation": "Navigation", "earth_obs": "Earth observation",
        "bright": "Brightest"}},
    "infrastructure": {"label": "Geographic Infrastructure", "subcategories": {
        "hydro": "Hydro", "wind": "Wind", "solar": "Solar", "nuclear": "Nuclear", "fossil": "Fossil fuel",
        "other_power": "Other power", "navaid": "Radio navaids"}},
}
