"""Ethics gate: stop the pipeline if any site's robots.txt forbids what we crawl."""
from urllib.robotparser import RobotFileParser

from common import UA

CHECKS = {
    "https://anwendungen.pharmnet-bund.de": "/lieferengpassmeldungen/faces/public/meldungen.xhtml",
    "https://dailymed.nlm.nih.gov": "/dailymed/search.cfm?labeltype=all&query=amoxicillin",
    "https://clinicaltrials.gov": "/study/NCT04368728",
}

ok = True
for site, path in CHECKS.items():
    rp = RobotFileParser(site + "/robots.txt")
    rp.read()
    allowed = rp.can_fetch(UA, site + path)
    ok &= allowed
    print(f"{'ALLOWED ' if allowed else 'BLOCKED '} {site}{path}")
raise SystemExit(0 if ok else 1)
