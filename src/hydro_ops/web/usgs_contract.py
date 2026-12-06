"""Explicit reader contract and conservative USGS qualifier normalization."""
import ast
import json
import re

from .globus_transfer import digest

SCHEMA = 'https://api.waterdata.usgs.gov/ogcapi/v1/collections/daily/schema?f=html'
REUSE = 'https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits'


def qualifiers(raw):
    """Preserve raw text elsewhere; never eval or infer exclusions from parse failure."""
    if not raw.strip():
        return [], 'absent'
    try:
        value = json.loads(raw)
        status = 'json'
    except (ValueError, TypeError):
        try:
            value = ast.literal_eval(raw)
            status = 'legacy-python-list'
        except (ValueError, SyntaxError, TypeError, RecursionError):
            if re.fullmatch('[A-Za-z][A-Za-z0-9_-]*', raw):
                return [raw], 'plain-token'
            return [], 'malformed'
    if value is None:
        return [], 'absent'
    if isinstance(value, str) and value:
        return [value], status
    if not isinstance(value, list) or any(not isinstance(v, str) or not v for v in value):
        return [], 'malformed'
    return value, status


def qualifier_dictionary(codes):
    verified = {'ICE': 'Observation may be affected by ice', 'ESTIMATED': 'Estimated observation'}
    return {code: {'description': verified.get(code, f'Provider qualifier {code}; formal meaning not independently verified'),
        'definitionStatus': 'provider-documented' if code in verified else 'unresolved',
        'source': SCHEMA if code in verified else None, 'exclude': False,
        'displayPolicy': 'Show qualifier; numeric eligibility follows display_status, not this token alone'}
        for code in sorted(codes)}


def columns():
    descriptions = {
        'observation_id': 'Provider observation identifier',
        'monitoring_location_id': 'String station identifier, including USGS prefix and leading zeros',
        'time_series_id': 'Stable provider series identifier; filter before plotting',
        'provider_date': 'Provider daily calendar label, YYYY-MM-DD; not a UTC instant',
        'raw_value': 'Unmodified archived provider value text; not the plotting column',
        'discharge_cfs': 'Archive-normalized native daily mean discharge',
        'discharge_m3_s': 'Archive-normalized SI daily mean discharge',
        'unit_of_measure': 'Provider native unit token',
        'approval_status': 'Provider review status, separate from value eligibility',
        'qualifier': 'Unmodified archived qualifier text; may contain legacy Python-list syntax',
        'last_modified': 'Provider refresh timestamp; not necessarily a value revision',
        'value_status': 'Archive normalization verdict',
        'discharge_display_m3_s': 'Authoritative plotting value; same physical value as valid normalized SI discharge',
        'display_status': 'Publication numeric eligibility and missing-value reason',
        'qualifier_codes': 'Normalized JSON array of strings; empty array is not assurance of good quality',
        'qualifier_parse_status': 'Encoding verdict: absent, json, legacy-python-list, plain-token, or malformed'}
    units = {'discharge_cfs': 'ft^3/s', 'discharge_m3_s': 'm3 s-1', 'discharge_display_m3_s': 'm3 s-1'}
    return {k: {'type': 'number-or-empty' if k in units else 'string', 'description': v,
        'missingRepresentation': '[]; consult qualifier_parse_status' if k == 'qualifier_codes' else 'empty CSV field',
        **({'unit': units[k]} if k in units else {}),
        **({'encoding': 'JSON array of strings in a CSV string field'} if k == 'qualifier_codes' else {})}
        for k, v in descriptions.items()}


def metadata_evidence(root, folder):
    if folder is None:
        return {}, {'status': 'retrieval-time-unverified', 'retrievedBetween': None}
    folder = folder.resolve()
    folder.relative_to(root/'observations/static/stations/usgs')
    receipt_path, series_path = folder/'acceptance.json', folder/'time_series.json'
    receipt = json.loads(receipt_path.read_text())
    if receipt['status'] != 'passed' or digest(series_path) != receipt['files_sha256']['time_series.json']:
        raise ValueError('Unaccepted metadata inventory')
    rows = json.loads(series_path.read_text())['time_series']
    times = [s['retrieved_utc'] for s in receipt['sources'] if '/time-series-metadata/items' in s['url']]
    if not times:
        raise ValueError('No time-series metadata retrieval evidence')
    return {s['id']: s['provider_time_series'] for s in rows}, {
        'status': 'accepted-inventory-snapshot', 'retrievedBetween': [min(times), max(times)],
        'retrievalPrecision': 'Inventory crawl interval; not an exact per-series request time',
        'receiptPath': str(receipt_path.relative_to(root)), 'receiptSha256': digest(receipt_path),
        'seriesPath': str(series_path.relative_to(root)), 'seriesSha256': digest(series_path)}


def synthetic_cases():
    return [
        {'synthetic': True, 'name': 'leap-day-and-browser-zones',
         'dates': ['2024-02-28', '2024-02-29', '2024-03-01', '2024-03-10'],
         'browserZones': ['UTC', 'America/Los_Angeles', 'Asia/Tokyo'],
         'expected': 'Identical date labels in every zone, including leap day and DST date; do not create UTC bounds'},
        {'synthetic': True, 'name': 'absent-day', 'dates': ['2024-02-28', '2024-03-01'],
         'expected': {'breakLine': True, 'absentDate': '2024-02-29', 'fillValue': None}},
        {'synthetic': True, 'name': 'malformed-qualifier', 'raw': "['ICE'", 'valueSI': 2.0,
         'expected': {'qualifier_codes': [], 'qualifier_parse_status': 'malformed',
                      'retainRaw': True, 'showWarning': True, 'valueSI': 2.0}},
        {'synthetic': True, 'name': 'unknown-combination', 'raw': '["ICE","FUTURE_CODE"]',
         'expected': {'qualifier_codes': ['ICE', 'FUTURE_CODE'], 'unknownCode': 'FUTURE_CODE',
                      'automaticExclusion': False}},
    ]
