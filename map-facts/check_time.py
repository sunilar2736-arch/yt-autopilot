"""Recompute on-screen examples from the local IANA time-zone database."""
from datetime import datetime
from zoneinfo import ZoneInfo

little, big = ZoneInfo('America/Nome'), ZoneInfo('Asia/Anadyr')
examples = [
    ('2026-12-31T02:59', '2026-12-31T23:59', 21),
    ('2026-12-31T03:00', '2027-01-01T00:00', 21),
    ('2026-07-05T04:00', '2026-07-06T00:00', 20),
]
for wall, expected, hours in examples:
    left = datetime.fromisoformat(wall).replace(tzinfo=little)
    right = left.astimezone(big)
    gap = (right.utcoffset() - left.utcoffset()).total_seconds() / 3600
    assert right.isoformat(timespec='minutes')[:16] == expected and gap == hours
    print(f'{left}  =  {right}   {gap:g} h')
