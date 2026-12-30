"""Decide whether a posting is a US, early-career cybersecurity job. No network, no dependencies."""
import html
import re

SENIOR = re.compile(
    r"\b(senior|sr|snr|staff|principal|lead|leader|manager|mgr|director|vp|avp|president|head|chief|"
    r"distinguished|fellow|expert|supervisor|partner|executive|iii|iv|v|l[3-7]|"
    r"(?:engineer|analyst|consultant|specialist|tier|level)\s+[3-6]|2\s*(?:/|or)\s*3)\b", re.I)
SENIOR_OK = re.compile(r"member of (?:the )?technical staff|associate staff", re.I)
INTERN = re.compile(r"\b(intern|interns|internship|internships|co-?op|summer (?:analyst|associate)|student trainee)\b", re.I)
NEWGRAD = re.compile(
    r"\b(new|university|college|recent|campus|ug|ms|bs|phd)[ -]*(?:college |university )?grad(?:uate)?s?\b"
    r"|\bgraduate (?:program|engineer|analyst|rotation)|\bgraduate\b.*\b20\d\d\b|\b20\d\d\b.*\bgrad(?:uate)?s?\b"
    r"|\brotational\b|\b(?:development|graduate) program\b", re.I)
EARLY = re.compile(r"\b(early[ -]career|entry[ -]level|junior|jr|associate|apprentice|trainee|i|ii|1|2|l[12])\b", re.I)

CYBER = re.compile(
    r"\bcyber|\binfosec\b|\bappsec\b|\bprodsec\b|\bdevsecops\b|\bsecdevops\b|\bsecops\b|\bsiem\b|\biam\b|\bgrc\b|\bisso\b|\bisse\b"
    r"|penetration test|\bpentest|\bred team|\bblue team|\bpurple team|\bthreat|\bvulnerabilit|\bmalware|\bincident respon"
    r"|\bdetection (?:engineer|and response|& response)|\bdigital forensic|\bidentity (?:and|&) access|\bzero trust\b"
    r"|\breverse engineer|\bexploit|\bsecurity\b|\bsoc analyst\b|\bnetwork defense|\bcryptograph", re.I)
ENGINEERING = re.compile(r"\b(engineer|developer|researcher|technical staff|analyst)\b", re.I)
NOT_CYBER = re.compile(
    r"\bsecurity (?:guard|officer|screener|agent|attendant|ambassador|host|dispatcher|driver|installer|concierge|patrol|associate, manufacturing)"
    r"|\b(?:armed|unarmed|patrol|alarm|locksmith|casino|hotel|airport|aviation security|school|event security|cctv|food security|border security|k-?9)\b"
    r"|physical security|public safety|asset protection"
    r"|(?<!data )loss prevention|industrial security|personnel security|protective|violen(?:t|ce)|security representative|veterans transition|military development|authentication analyst|\bgsoc\b"
    r"|global security operations|social security|national security (?:policy|analyst)|homeland security policy"
    r"|\b(?:sales|account|marketing|recruit\w*|talent|finance|financial|accounting|payroll|legal|counsel|"
    r"attorney|paralegal|customer success|business development|designer|copywriter|underwrit\w*|claims?|facilities|"
    r"mechanical|electrical|chemical|civil|manufacturing|asic|rtl|soc design|physical design|treasury|billing|"
    r"equity research|skillbridge|returnship|military fellowship|video security)\b", re.I)

STATES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA", "colorado": "CO",
    "connecticut": "CT", "delaware": "DE", "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID",
    "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
    "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY", "north carolina": "NC",
    "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA",
    "rhode island": "RI", "south carolina": "SC", "south dakota": "SD", "tennessee": "TN", "texas": "TX",
    "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA", "west virginia": "WV",
    "wisconsin": "WI", "wyoming": "WY", "district of columbia": "DC"}
US = re.compile(r"\bU\.?S\.?A?\b|\bunited states\b|\b(?:" + "|".join(STATES) + r")\b", re.I)
US_ABBR = re.compile(r"(?:,|-|\s)\s*(?:" + "|".join(STATES.values()) + r")\b(?!-)")
US_CITY = re.compile(
    r"\b(san francisco|bay area|sf|nyc|los angeles|san jose|san mateo|san diego|sunnyvale|santa clara|palo alto|"
    r"mountain view|menlo park|seattle|bellevue|redmond|austin|dallas|houston|boston|chicago|denver|boulder|atlanta|"
    r"miami|phoenix|philadelphia|pittsburgh|raleigh|charlotte|nashville|salt lake city|minneapolis|detroit|reston|"
    r"mclean|arlington|herndon|chantilly|annapolis junction|fort meade|huntsville|san antonio|colorado springs)\b", re.I)
FOREIGN = re.compile(
    r"\b(canada|toronto|vancouver|ontario|montreal|ottawa|india|bangalore|bengaluru|hyderabad|pune|mumbai|delhi|"
    r"united kingdom|uk|london|england|ireland|dublin|germany|berlin|munich|france|paris|spain|madrid|barcelona|"
    r"portugal|lisbon|italy|netherlands|amsterdam|poland|warsaw|krakow|romania|bucharest|israel|tel aviv|singapore|"
    r"japan|tokyo|korea|seoul|china|beijing|shanghai|taiwan|taipei|hong kong|australia|sydney|melbourne|"
    r"new zealand|brazil|mexico|argentina|colombia|bogota|costa rica|chile|emea|apac|latam|europe|philippines|"
    r"manila|vietnam|malaysia|thailand|indonesia|dubai|uae|saudi arabia|turkey|sweden|stockholm|denmark|norway|"
    r"finland|switzerland|zurich|austria|vienna|belgium|brussels|czech\w*|prague|hungary|budapest|serbia|"
    r"ukraine|estonia|greece|athens|bulgaria|sofia|south africa|egypt|nigeria|kenya|pakistan)\b", re.I)

CLEARANCE = re.compile(
    r"security clearance|\bTS/SCI\b|top secret|secret clearance|public trust|\bpolygraph\b"
    r"|(?:must be|requires?|required|only)[^.\n]{0,40}\b(?:u\.?s\.?|united states) citizen"
    r"|\b(?:u\.?s\.?|united states) citizenship (?:is )?(?:required|only)|\bITAR\b", re.I)
NO_CLEARANCE = re.compile(r"\b(?:no|not require an?|without an?)\s+(?:active\s+)?(?:security\s+)?clearance", re.I)
NO_SPONSOR = re.compile(
    r"(?:not|unable to|cannot|can't|won't|no)\b[^.\n]{0,60}\bsponsor(?:ship|ing)?\b"
    r"|without (?:the need for |requiring )?(?:[a-z-]+ ){0,4}sponsorship"
    r"|sponsorship (?:is )?(?:not|unavailable)", re.I)

CATEGORIES = [
    ("AI Security", r"\b(ai|ml|llm|model|agentic?)\b.*\b(security|safety|red team)|\b(security|safety)\b.*\b(ai|ml|llm)\b"),
    ("AppSec and Product Security", r"application security|appsec|product security|prodsec|devsecops|software security|secure (?:code|software)"),
    ("Offensive Security", r"penetration|pentest|red team|offensive|exploit|vulnerabilit|security research"),
    ("SOC and Detection", r"\bsoc\b|security operations|detection|incident|threat hunt|siem|\bmdr\b|monitoring|network defense|falcon complete"),
    ("Threat Intelligence", r"threat"),
    ("Forensics", r"forensic|malware|reverse engineer"),
    ("Identity", r"\biam\b|identity|access management|zero trust"),
    ("Cloud and Infrastructure Security", r"(cloud|infrastructure|network|platform).*(security|cyber)|(security|cyber).*(cloud|infrastructure|network|platform)"),
    ("GRC and Risk", r"\bgrc\b|risk|compliance|governance|audit|assurance|privacy|\bisso\b|assessor|controls"),
    ("Security Engineering", r"security|cyber|crypto"),
]


def plain(text):
    """HTML to text, one line per block."""
    text = html.unescape(text or "")
    text = re.sub(r"<\s*(?:br|/p|/li|/h\d|/div|/ul)[^>]*>", "\n", text, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text)).replace("\xa0", " ")
    return re.sub(r"[ \t]+", " ", text)


_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "ten": 10}
_YEARS = re.compile(
    r"\b(\d{1,2}|" + "|".join(_WORDS) + r")\s*(?:\(\d+\)\s*)?\+?\s*(?:(?:-|–|—|to)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?)\b", re.I)
_OPTIONAL = re.compile(r"\b(preferred|nice to have|bonus|desired|a plus|pluses|ideally)\b", re.I)
_REQUIRED = re.compile(r"\b(required|requirements|minimum|basic qualifications|must have|what you.ll need)\b", re.I)


def years_required(text):
    """Years the posting demands, or None if it does not say.

    Inside one line the smallest number wins ("BS and 2 years, or MS and 0 years").
    Across lines the largest wins. Lines under a "preferred" heading do not count.
    """
    found, optional = [], False
    for line in plain(text).split("\n"):
        if len(line.strip()) < 60:
            if _OPTIONAL.search(line):
                optional = True
            elif _REQUIRED.search(line):
                optional = False
        if optional or _OPTIONAL.search(line):
            continue
        if not re.search(r"experience|background|degree|working|hands-on|professional", line, re.I):
            continue
        nums = [int(n) if n.isdigit() else _WORDS[n.lower()] for n in _YEARS.findall(line)]
        nums = [n for n in nums if n <= 15]
        if nums:
            found.append(min(nums))
    return max(found) if found else None


def is_us(location):
    """True if any listed place is in the US. A bare "Remote" counts; "Remote, Canada" does not."""
    for part in re.split(r"[;|/]|\bor\b", location or ""):
        part = re.sub(r"china lake", "", part, flags=re.I)  # a Navy base in California
        if not part.strip():
            continue
        if US.search(part) and not re.search(r"new mexico city", part, re.I):
            return True
        if FOREIGN.search(part):
            continue
        if US_ABBR.search(part) or US_CITY.search(part) or re.search(r"\bremote\b", part, re.I):
            return True
    return False


def level(title):
    """intern, newgrad, early, or '' when the title does not say."""
    if INTERN.search(title):
        return "intern"
    if NEWGRAD.search(title):
        return "newgrad"
    return "early" if EARLY.search(title) else ""


def title_ok(title, security_company=False):
    """Cheap check on the title alone, used before fetching a description."""
    if SENIOR.search(SENIOR_OK.sub("", title)) or NOT_CYBER.search(title):
        return False
    if re.search(r"\barchitect\b", title, re.I) and not NEWGRAD.search(title):
        return False
    if CYBER.search(title):
        return True
    # A security company's general engineering jobs count only when clearly junior.
    return bool(security_company and ENGINEERING.search(title) and level(title))


def worth_reading(title, location, security_company=False):
    """Could this posting qualify, judging by its title and place alone?"""
    return title_ok(title, security_company) and level(title) != "intern" and is_us(location)


CLEARLY_CYBER = re.compile(
    r"cyber|infosec|information security|appsec|application security|product security|cloud security|network security|"
    r"devsecops|penetration|pentest|red team|vulnerabilit|malware|siem|software|security engineer", re.I)
CYBER_WORDS = re.compile(
    r"cyber|vulnerabilit|\bsiem\b|firewall|encryption|infosec|information security|malware|phishing|\bnist\b|"
    r"application security|cloud|software|source code|penetration test|\bowasp\b|endpoint|threat intel", re.I)


def is_computer_security(title, description):
    """A bare "Security Specialist I" may be a guard job. Its description has to talk about computers."""
    if CLEARLY_CYBER.search(title):
        return True
    return len({w.lower() for w in CYBER_WORDS.findall(plain(description))}) >= 3


def category(title):
    for name, pattern in CATEGORIES:
        if re.search(pattern, title, re.I):
            return name
    return "Engineering at a security company"


def judge(job, max_years=2, include_internships=False):
    """Return (level, '') to accept or ('', reason) to reject."""
    title = job["title"]
    if not title_ok(title, job.get("security_company")):
        return "", "title"
    kind = level(title)
    if kind == "intern" and not include_internships:
        return "", "internship"
    if not is_us(job["location"]):
        return "", "location"
    if not job.get("security_company") and not is_computer_security(title, job.get("description")):
        return "", "not computer security"
    years = years_required(job.get("description"))
    if years is not None and years > max_years:
        return "", "years"
    if not kind:
        # "Security Engineer" with no level: only the description can prove it is junior.
        if years is None and not job.get("entry_level"):
            return "", "level not stated"
        kind = "early"
    return kind, ""


def flags(description):
    text = plain(description)
    return {"clearance": bool(CLEARANCE.search(NO_CLEARANCE.sub("", text))),
            "no_sponsorship": bool(NO_SPONSOR.search(text))}


def fit(title, description, rules):
    t, d = title.lower(), plain(description).lower()
    stars = 3 if any(k in t for k in rules["three_stars"]) else 2 if any(k in t for k in rules["two_stars"]) else 1
    if sum(k in d for k in rules["skills"]) >= 3:
        stars += 1
    return min(stars, 3)
