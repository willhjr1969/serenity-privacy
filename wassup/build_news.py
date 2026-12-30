"""Collects entertainment headlines for the Wassup Superstar app from the open files of the GDELT Project
(https://www.gdeltproject.org/). Only the headline, publisher, link, time and names are kept.

Usage: build_news.py previous.json state.json output.json
"""
import csv, html, io, json, re, sys, time, unicodedata, zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.request import urlopen

BASE = 'http://data.gdeltproject.org/gdeltv2/'
KEEP_DAYS = 30
csv.field_size_limit(1 << 26)

# Publisher, topic it usually covers, and how much weight its stories get.
SITES = {
    'variety.com': ('Variety', 'm', 3), 'hollywoodreporter.com': ('The Hollywood Reporter', 'm', 3), 'deadline.com': ('Deadline', 'm', 3),
    'thewrap.com': ('TheWrap', 'm', 2), 'indiewire.com': ('IndieWire', 'm', 2), 'tvline.com': ('TVLine', 'm', 2), 'ew.com': ('Entertainment Weekly', '', 3),
    'collider.com': ('Collider', 'm', 1), 'screenrant.com': ('Screen Rant', 'm', 0), 'radiotimes.com': ('Radio Times', 'm', 1), 'digitalspy.com': ('Digital Spy', 'm', 1),
    'billboard.com': ('Billboard', 'u', 3), 'rollingstone.com': ('Rolling Stone', 'u', 3), 'pitchfork.com': ('Pitchfork', 'u', 3), 'nme.com': ('NME', 'u', 2),
    'stereogum.com': ('Stereogum', 'u', 2), 'consequence.net': ('Consequence', 'u', 2), 'vibe.com': ('Vibe', 'u', 2), 'xxlmag.com': ('XXL', 'u', 2),
    'hotnewhiphop.com': ('HotNewHipHop', 'u', 1), 'allhiphop.com': ('AllHipHop', 'u', 1), 'thesource.com': ('The Source', 'u', 1), 'uproxx.com': ('Uproxx', 'u', 1),
    'soompi.com': ('Soompi', 'u', 1), 'allkpop.com': ('allkpop', 'u', 1), 'complex.com': ('Complex', '', 2),
    'people.com': ('People', 'c', 3), 'eonline.com': ('E! News', 'c', 3), 'etonline.com': ('Entertainment Tonight', 'c', 3), 'usmagazine.com': ('Us Weekly', 'c', 2),
    'tmz.com': ('TMZ', 'c', 1), 'pagesix.com': ('Page Six', 'c', 1), 'justjared.com': ('Just Jared', 'c', 2), 'hellomagazine.com': ('HELLO!', 'c', 1),
    'accessonline.com': ('Access Hollywood', 'c', 2), 'extratv.com': ('Extra', 'c', 2), 'essence.com': ('Essence', 'c', 2), 'ebony.com': ('Ebony', 'c', 2),
    'bet.com': ('BET', 'c', 2), 'vulture.com': ('Vulture', '', 2), 'teenvogue.com': ('Teen Vogue', 'c', 1), 'today.com': ('TODAY', 'c', 1), 'theroot.com': ('The Root', 'c', 1),
    'hiphopdx.com': ('HipHopDX', 'u', 1), 'rap-up.com': ('Rap-Up', 'u', 2), 'popcrush.com': ('PopCrush', 'c', 1), 'thegrio.com': ('theGrio', 'c', 1), 'blavity.com': ('Blavity', 'c', 1),
    'parade.com': ('Parade', 'c', 2), 'hollywoodlife.com': ('Hollywood Life', 'c', 1), 'okmagazine.com': ('OK! Magazine', 'c', 0), 'capitalfm.com': ('Capital FM', 'u', 1), 'buzzfeed.com': ('BuzzFeed', 'c', 1),
}
# General news sites: only their entertainment pages.
GENERAL = {'bbc.co.uk': 'BBC', 'bbc.com': 'BBC', 'theguardian.com': 'The Guardian', 'independent.co.uk': 'The Independent', 'cbsnews.com': 'CBS News',
           'nbcnews.com': 'NBC News', 'usatoday.com': 'USA TODAY', 'npr.org': 'NPR', 'apnews.com': 'AP News', 'cnn.com': 'CNN', 'go.com': 'ABC News', 'abcnews.go.com': 'ABC News', 'latimes.com': 'Los Angeles Times', 'standard.co.uk': 'The Standard', 'metro.co.uk': 'Metro', 'yahoo.com': 'Yahoo', 'aol.com': 'AOL'}
SECTION = re.compile(r'/(entertainment|arts-entertainment|entertainment-arts|showbiz|music|film|movies?|tv(-and-radio)?|television|celebrit(y|ies)|pop-culture-news|culture-and-trends|culture)([/_-]|$)', re.I)

SKIP = re.compile(r"\b(shop(ping)?|deals?|sale|% off|\d+ off|best gifts?|gift guide|buy(ing)?|where to (get|buy)|amazon|walmart|sneakers?|skincare|serum|perfume|horoscopes?|"
                  r"wordle|connections hint|crossword|quiz|coupon|promo code|trump|biden|maga|congress|senat(e|or)|election|gaza|israel|ukraine|putin|iran|"
                  r"porn\w*|onlyfans|sex(y|ual|ually|t\w*)?|nsfw|nud(e|es|ity)|topless|naked|breasts?|busty|braless|thirst|genital\w*|penis|rap(e|ed|es|ist)|molest\w*|"
                  r"incest|orgy|escort|suicide|kills? (him|her|them)sel(f|ves)|guess who|raunchy|erotic|orgasm\w*|kinky|hooker|lingerie|bikini|wardrobe malfunction|wardrobe mishap|f\*+\w*|fuck\w*|shit\w*|bitch\w*|abortion|hernia|robots?|meta a\.?i\.?|ceo)\b", re.I)
GRIM = re.compile(r"\b(murder\w*|kill(ed|ing|er)?|shoot\w*|shot|stabb\w*|assault\w*|abus\w*|arrest\w*|felony|prison|jail|overdose\w*|dead|dies|death|corpse|lawsuit|sues?|sued)\b", re.I)
MUSIC = re.compile(r"\b(album|song|single|tour|concert|grammys?|billboard|hot 100|remix|rapper|singer|band|ep|mixtape|setlist|lyrics|k-pop|music|playlist|vinyl|track|festival|coachella)\b", re.I)
SCREEN = re.compile(r"\b(movie|film|season \d+|series|episode|trailer|box office|netflix|hulu|hbo|disney\+?|oscars?|emmys?|golden globes?|sequel|cast|director|streaming|tv|show|premiere|marvel|finale|sitcom|documentary)\b", re.I)
CELEB = re.compile(r"\b(wedding|engaged|engagement|married|wife|husband|baby|pregnan\w*|birthday|dating|boyfriend|girlfriend|daughter|son|red carpet|interview|family|vacation|christmas|holiday|style|dress|split|divorce)\b", re.I)

# Names many fans follow. Used only to decide which stories go first.
STARS = [s.strip() for s in '''Taylor Swift, Beyonce, Bad Bunny, Ariana Grande, BTS, Billie Eilish, Drake, Sabrina Carpenter, The Weeknd, Kendrick Lamar, Rihanna, Lady Gaga, Selena Gomez,
Doja Cat, Olivia Rodrigo, Karol G, Harry Styles, Justin Bieber, Lana Del Rey, Bruno Mars, SZA, Cardi B, Nicki Minaj, Megan Thee Stallion, Travis Scott, Post Malone, Usher, Chris Brown, Jay-Z,
Dua Lipa, Miley Cyrus, Katy Perry, Adele, Ed Sheeran, Zendaya, Tom Holland, Timothee Chalamet, Kylie Jenner, Kim Kardashian, Jennifer Lopez, Ben Affleck, Jennifer Aniston, Brad Pitt, Tom Cruise,
Dwayne Johnson, Kevin Hart, Will Smith, Denzel Washington, Viola Davis, Oprah Winfrey, Keke Palmer, Michael B. Jordan, Ryan Reynolds, Blake Lively, Margot Robbie, Leonardo DiCaprio, Scarlett Johansson,
Pedro Pascal, Sydney Sweeney, Jenna Ortega, Cynthia Erivo, Blackpink, Jennie, Stray Kids, Tyler Perry, Snoop Dogg, Eminem, Mariah Carey, Janet Jackson, Stevie Wonder, Chappell Roan, Tate McRae,
Morgan Wallen, Shakira, Hailey Bieber, Travis Kelce, Glen Powell, Austin Butler, Halle Bailey, Tyla, Tyler, the Creator, GloRilla, Latto, Doechii, Teyana Taylor, Coco Jones'''.replace('\n', ' ').split(',') if s.strip() and s.strip() != 'the Creator']


# Behind the scenes, not the band.
NOT_BTS = re.compile(r'\bBTS (photos?|pics?|content|videos?|look|footage|snaps?|images?|moments?|clips?|peek|shots?)\b|\b(shares?|posts?) BTS\b', re.I)


def fold(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text) if not unicodedata.combining(c)).lower()


STAR_RE = re.compile(r'\b(' + '|'.join(sorted((re.escape(fold(s)) for s in STARS), key=len, reverse=True)) + r')\b')
CASED = {fold(s) for s in ['Drake', 'Usher', 'Tyler', 'Jennie', 'Tyla', 'Latto', 'Adele']}


def clean_title(title, name):
    title = re.sub(r'\s+', ' ', html.unescape(html.unescape(title))).strip()
    for _ in range(2):
        cut = re.sub(r'\s*[|\u2013\u2014-]\s*(' + re.escape(name) + r'|[A-Z][\w!.&\' ]{1,28}(News|Magazine|Online|Music|\.com)|BBC\w*( \w+)?|E! Online|E! News|Us Weekly|Page Six)\s*$', '', title)
        if cut == title or len(cut) < 18:
            break
        title = cut
    return title


def host(url):
    h = re.sub(r'^www\.', '', url.split('/')[2].lower()) if '://' in url else ''
    return h


def site(url):
    h = host(url)
    for known in (h, '.'.join(h.split('.')[-2:]), '.'.join(h.split('.')[-3:])):
        if known in SITES:
            return SITES[known]
        if known in GENERAL and SECTION.search(url):
            return GENERAL[known], '', 2
    return None


def topic(title, usual):
    votes = {'u': len(MUSIC.findall(title)) * 2, 'm': len(SCREEN.findall(title)) * 2, 'c': len(CELEB.findall(title)) * 2}
    if usual:
        votes[usual] += 1
    best = max(votes, key=votes.get)
    return best if votes[best] else 'c'


def load(stamp):
    for attempt in range(3):
        try:
            with urlopen(f'{BASE}{stamp}.gkg.csv.zip', timeout=40) as r:
                raw = r.read()
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                return z.read(z.namelist()[0]).decode('utf-8', 'replace').split('\n')
        except Exception as e:
            if '404' in str(e):
                return []
            time.sleep(2 + attempt * 3)
    print('missed', stamp)
    return None


def stories(stamp):
    lines = load(stamp)
    if lines is None:
        return stamp, None
    found = []
    seen_at = datetime.strptime(stamp, '%Y%m%d%H%M%S').replace(tzinfo=timezone.utc)
    for line in lines:
        c = line.split('\t')
        if len(c) < 27 or '://' not in c[4]:
            continue
        where = site(c[4])
        if not where:
            continue
        m = re.search(r'<PAGE_TITLE>(.*?)</PAGE_TITLE>', c[26])
        if not m:
            continue
        name, usual, weight = where
        title = clean_title(m.group(1), name)
        if not 18 <= len(title) <= 180 or SKIP.search(title) or NOT_BTS.search(title) or re.search(r'/(shopping|deals|tag|author|video-gallery|horoscope)/', c[4]):
            continue
        when = seen_at
        p = re.search(r'<PAGE_PRECISEPUBTIMESTAMP>(\d{14})', c[26])
        if p:
            published = datetime.strptime(p.group(1), '%Y%m%d%H%M%S').replace(tzinfo=timezone.utc)
            # An old story that was only crawled now is not news.
            if published < seen_at - timedelta(days=3):
                continue
            if published <= seen_at:
                when = published
        old = re.search(r'/(20\d\d)/', c[4])
        if old and int(old.group(1)) < seen_at.year - (1 if seen_at.month == 1 else 0):
            continue
        people = [p for p in dict.fromkeys(c[11].split(';')) if ' ' in p][:6]
        found.append({'t': title, 'u': c[4], 's': name, 'd': int(when.timestamp()), 'k': topic(title, usual), 'p': people})
    return stamp, found


def main(previous, state, output):
    now = datetime.now(timezone.utc)
    def read(path, empty):
        try:
            return json.load(open(path))
        except Exception:
            return empty
    before = read(previous, {})
    weights = {name: w for name, _, w in SITES.values()}
    last = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    wanted = [(last - timedelta(minutes=15 * i)).strftime('%Y%m%d%H%M%S') for i in range(KEEP_DAYS * 96)]
    have = set(read(state, [])) if before.get('stories') else set()
    todo = [s for s in wanted if s not in have]
    print(len(todo), 'files to read')
    fresh = []
    with ThreadPoolExecutor(6) as pool:
        for stamp, found in pool.map(stories, todo):
            # The newest files may not be out yet, so they are asked for again next time.
            recent = now - datetime.strptime(stamp, '%Y%m%d%H%M%S').replace(tzinfo=timezone.utc) < timedelta(hours=3)
            if found or (found == [] and not recent):
                have.add(stamp)
            fresh += found or []
    cutoff = (now - timedelta(days=KEEP_DAYS)).timestamp()
    kept, urls, titles = [], set(), set()
    for s in sorted(before.get('stories', []) + fresh, key=lambda s: s['d']):
        url, title = re.sub(r'[?#].*', '', s['u']).rstrip('/'), re.sub(r'\W+', '', fold(s['t']))
        if s['d'] < cutoff or url in urls or title in titles:
            continue
        if SKIP.search(s['t']) or NOT_BTS.search(s['t']):
            continue
        # Sites that post dozens of lists a day keep only what is new or about a star.
        age = now.timestamp() - s['d']
        weight = weights.get(s['s'], 2)
        if age > (3 if weight < 2 else 10) * 86400 and not STAR_RE.search(fold(s['t'])):
            continue
        urls.add(url)
        titles.add(title)
        kept.append(s)
    kept.sort(key=lambda s: -s['d'])

    # How widely each star is being written about in the last two days.
    def names(s):
        return {m for m in STAR_RE.findall(fold(s['t'])) if m not in CASED or re.search(r'\b' + m + r'\b', s['t'], re.I) and m.capitalize() in s['t']}
    buzz = {}
    for s in kept:
        if now.timestamp() - s['d'] < 2 * 86400:
            for n in names(s):
                buzz.setdefault(n, set()).add(s['s'])
    rank = {}
    for s in kept:
        hours = max(0, now.timestamp() - s['d']) / 3600
        stars = names(s)
        score = weights.get(s['s'], 2) * 1.5 - hours / 7
        if stars:
            score += 5 + min(4, max(len(buzz.get(n, ())) for n in stars))
        if GRIM.search(s['t']):
            score -= 6
        if s['s'] in ('Screen Rant', 'Collider', 'Radio Times', 'Digital Spy') and not stars:
            score -= 2
        if re.search(r'r-rated|\bvs\.', s['t'], re.I):
            score -= 4
        rank[s['u']] = score
    # A mixed front page: at most two stories on one star and four from one site.
    ranked, per_star, per_site = [], {}, {}
    for s in sorted(kept, key=lambda s: -rank[s['u']]):
        stars = names(s)
        if per_site.get(s['s'], 0) >= 4 or any(per_star.get(n, 0) >= 2 for n in stars):
            continue
        ranked.append(s['u'])
        per_site[s['s']] = per_site.get(s['s'], 0) + 1
        for n in stars:
            per_star[n] = per_star.get(n, 0) + 1
        if len(ranked) == 40:
            break
    json.dump({'updated': int(now.timestamp()), 'credit': 'https://www.gdeltproject.org/', 'top': ranked, 'stories': kept}, open(output, 'w'), ensure_ascii=False, separators=(',', ':'))
    json.dump(sorted(have & set(wanted)), open(state, 'w'))
    print(len(kept), 'stories')
    byurl = {s['u']: s for s in kept}
    for u in ranked:
        print(round(rank[u], 1), byurl[u]['k'], byurl[u]['s'], '|', byurl[u]['t'])


if __name__ == '__main__':
    main(*sys.argv[1:4])
