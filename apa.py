# apa.py - APA 7th edition reference formatter for the Lanzi Lab EndNote Tool.
# Builds each reference according to its type (journal article, book, chapter,
# report, film, video, web page, news, presentation) and returns safe HTML.
import re
import html
from collections import Counter

MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
          'August', 'September', 'October', 'November', 'December']
MON_IDX = {m[:3].lower(): i + 1 for i, m in enumerate(MONTHS)}

_ZW = re.compile('[​-‏⁠﻿]')
_SP = re.compile('[  -   ]')


def clean(s):
    s = _ZW.sub('', str(s or ''))
    s = _SP.sub(' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def esc(s):
    return html.escape(s, quote=False)


def ital(s):
    return '<i>' + esc(s) + '</i>'


# ---------------------------------------------------------------- vocabulary
_WORD = re.compile(r"[A-Za-z][A-Za-z'’\-]*")
STOP = set('''a an the and or but nor for so yet of in on at to by up as via vs per with from into
than that this these those about over under between through during after before without within
across toward towards among against is are was were be been being its their your our how what why
when where which who whom if not no can may will should would could do does did has have had it
we you they he she his her them us i me my'''.split())


def build_vocab(texts):
    """Counts how often each word appears in lower case vs capitalised
    mid-sentence in the library's own abstracts and sentence-case titles."""
    low, cap = Counter(), Counter()
    for t in texts:
        if not t:
            continue
        for m in _WORD.finditer(t):
            w = m.group(0)
            if w.islower():
                low[w] += 1
            elif w[0].isupper() and not w.isupper():
                pre = t[max(0, m.start() - 2):m.start()]
                if re.search(r'[a-z,;(]\s$', pre):
                    cap[w.lower()] += 1
    return {'low': low, 'cap': cap}


def proper_words(text):
    """Words capitalised mid-sentence in one reference's own abstract/keywords."""
    out = set()
    for m in _WORD.finditer(text or ''):
        w = m.group(0)
        if w[0].isupper() and not w.isupper():
            pre = text[max(0, m.start() - 2):m.start()]
            if re.search(r'[a-z,;(]\s$', pre):
                out.add(w.lower())
    return out


_PROPER_LIST = """US USA America American Americans African Africans Asian Asians Asia Europe European
Hispanic Hispanics Latino Latinos Latina Latinas Latinx Latinxs Black Indigenous Alaska Alabama Birmingham
Georgia Atlanta Mississippi Louisiana Tennessee Florida Texas California Carolina Virginia Kentucky Arkansas
Ohio Michigan Chicago Boston Seattle England English Spanish French German Chinese Japanese Korean Indian
Canada Canadian Mexico Mexican Africa Pacific Islander Islanders Medicaid Medicare Congress Congressional
Google Facebook Twitter Instagram YouTube TikTok Zoom Microsoft Word Excel Slack Canva Leber Leber's
Parkinson Parkinson's Alzheimer Alzheimer's Huntington Huntington's Asperger Tourette Leigh Charcot Marie
Tooth Barth Kearns Sayre Wolfram Friedreich Crohn Crohn's Graves Hashimoto Wernicke Korsakoff Alport Kennedy
Stargardt Usher Bardet Biedl Down Rett Angelman Prader Willi Lewy Gaucher Fabry Pompe Batten Canavan Krabbe
Tay Sachs Marfan Ehlers Danlos Duchenne Becker Pearson Kjer Wilson Wilson's Ménière Behçet Bell Bell's
Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February March April June July August
September October November December Christmas Easter Medicare Medicaid Washington Harvard Stanford"""
PROPER = {w.lower(): w for w in _PROPER_LIST.split()}
for _w in ['Harding', "Harding's"]:
    PROPER[_w.lower()] = _w
ALWAYS_CAP = ['Leber', 'Harding', 'Parkinson', 'Alzheimer', 'Huntington', 'Asperger', 'Tourette', 'Sj\u00f6gren',
              'Crohn', 'Hashimoto', 'Wernicke', 'Korsakoff', 'Alport', 'Stargardt', 'Friedreich', 'Kearns',
              'Sayre', 'Wolfram', 'Charcot', 'Marfan', 'Duchenne', 'Gaucher', 'Fabry', 'Pompe', 'Canavan',
              'Krabbe', 'Rett', 'Angelman', 'Prader', 'Lewy', 'Alabama', 'Birmingham', 'Hispanic',
              'Latino', 'Latina', 'Latinx', 'Latinxs', 'Medicaid', 'Medicare', 'African American',
              'Asian American', 'European']
for _w in ['Sj\u00f6gren', "Sj\u00f6gren's", "Sj\u00f6gren\u2019s", 'Mac', 'Coxiella', 'Brucella', 'Hoof', 'Thanksgiving', 'Lily']:
    PROPER[_w.lower()] = _w
PHRASES = ['Crip Camp', 'Deep South', 'Ending the HIV Epidemic', 'Down syndrome', 'Social Security',
           'United States', 'United Nations', 'World Health Organization', 'Americans with Disabilities Act',
           'Affordable Care Act', 'Supreme Court', 'Native American', 'Pacific Islander']


DEFAULT_EXCEPTIONS = ['Demystifying Disability', 'PrEP-Pro', 'LHON Plus', 'LHON-Plus', 'Crip Camp', 'Polyvagal']


AUTHOR_FIXES = {'lissa, poincenot': 'Poincenot, Lissa'}


def add_exceptions(lines):
    """Extra capitalisation exceptions (one word or phrase per line, # = comment).
    Single words are kept capitalised; multi-word entries are kept as written."""
    for ln in lines or []:
        ln = clean(ln)
        if not ln or ln.startswith('#'):
            continue
        if '=>' in ln:
            bad, good = [x.strip() for x in ln.split('=>', 1)]
            AUTHOR_FIXES[bad.lower()] = good
            continue
        if ' ' in ln or '-' in ln:
            if ln not in PHRASES:
                PHRASES.append(ln)
        else:
            PROPER[ln.lower()] = ln


add_exceptions(DEFAULT_EXCEPTIONS)


def _is_title_case(t):
    sig = [w for w in _WORD.findall(t) if len(w) >= 4]
    if len(sig) < 2:
        return False
    return sum(1 for w in sig if w[0].isupper()) / len(sig) >= 0.7


CONDITION_WORDS = set('''neuropathy neuropathies disease diseases syndrome syndromes disorder disorders
deficiency deficiencies atrophy dystrophy cancer cancers infection infections virus myopathy
encephalopathy encephalomyopathy cardiomyopathy retinopathy sclerosis dysfunction injury injuries
failure fever pain'''.split())


def _protected_names(t):
    """Capitalised runs that spell a parenthesised acronym, e.g. 'Quality Enhancement
    Research Initiative (QUERI)', are proper names and keep their capitals."""
    keep = set()
    for m in re.finditer(r'\(([A-Z]{3,})\)', t):
        acro = m.group(1)
        before = _WORD.findall(t[:m.start()])
        for k in range(len(acro), len(acro) + 5):
            win = before[-k:]
            if len(win) < k:
                break
            ini = ''.join(w[0].upper() for w in win if w.lower() not in STOP)
            if ini == acro and all(w[0].isupper() or w.lower() in STOP for w in win):
                if win[-1].lower() not in CONDITION_WORDS:
                    keep.update(w.lower() for w in win)
                break
    return keep


def _finish_title(res):
    for w in ALWAYS_CAP:
        res = re.sub(r"(?<![A-Za-z])" + re.escape(w) + r"(?![A-Za-z])", w, res, flags=re.I)
    for ph in PHRASES:
        res = re.sub(re.escape(ph), ph, res, flags=re.I)
    res = re.sub(r'(\d[A-Za-z]?[\s\u2009]?>[\s\u2009]?)([acgt])(?![A-Za-z])', lambda m: m.group(1) + m.group(2).upper(), res)
    return res


def sentence_case(title, vocab, local=frozenset()):
    t = clean(title).replace('--', '\u2014')
    if not t or t.startswith('<'):
        return t
    if not _is_title_case(t):
        t = re.sub(r'([:?!\u2014])(\s+)([a-z])', lambda m: m.group(1) + m.group(2) + m.group(3).upper(), t)
        return _finish_title(t)
    letters = [ch for ch in t if ch.isalpha()]
    allcaps = bool(letters) and sum(1 for ch in letters if ch.isupper()) / len(letters) > 0.8
    protected = _protected_names(t)
    low, cap = vocab['low'], vocab['cap']
    out = []
    start = True
    for tok in t.split(' '):
        parts = tok.split('-')
        conv = []
        for i, part in enumerate(parts):
            m = re.match(r"^([^A-Za-z0-9]*)(.*?)([^A-Za-z0-9]*)$", part)
            pre, core, post = m.group(1), m.group(2), m.group(3)
            is_start = start and i == 0
            if not core or any(ch.isdigit() for ch in core):
                conv.append(part)
                continue
            if not allcaps and ((core.isupper() and len(core) >= 2) or any(ch.isupper() for ch in core[1:])):
                conv.append(part)
                continue
            lc = core.lower()
            base = re.sub(r"['’]s$", '', lc)
            if is_start:
                conv.append(pre + core[0].upper() + core[1:].lower() + post)
            elif lc in STOP:
                conv.append(pre + lc + post)
            elif lc in protected or base in protected:
                conv.append(part)
            elif lc in PROPER or base in PROPER:
                canon = PROPER.get(lc) or PROPER[base] + core[len(base):].lower()
                conv.append(pre + canon + post)
            elif (cap.get(base, 0) >= 2 and low.get(base, 0) == 0) or (base in local and low.get(base, 0) < 3):
                conv.append(part)
            else:
                conv.append(pre + lc + post)
        out.append('-'.join(conv))
        start = tok.rstrip().endswith((':', '?', '!', '—', '–'))
    return _finish_title(' '.join(out))


# ------------------------------------------------------------------- authors
ORG_WORDS = set('''center centre institute university college school department association foundation
society council committee organization organisation agency administration network project program
programme initiative alliance coalition group team lab laboratory hospital clinic health research
services service commission bureau office ministry board club company corporation inc llc ltd
limited press publishing news media international national federal united states american
academy museum library partnership collaborative consortium fund trust authority division
education disability disabilities together included panel conference study journal committee'''.split())
SUFFIX = {'jr': 'Jr.', 'sr': 'Sr.', 'ii': 'II', 'iii': 'III', 'iv': 'IV', '2nd': 'II', '3rd': 'III'}


def _initials(first):
    first = re.sub(r'\.', '. ', first)
    out = []
    for tok in first.split():
        tok = tok.strip(',')
        if not tok or tok.lower().rstrip('.') in SUFFIX or tok.islower():
            continue
        pieces = tok.split('-')
        ini = []
        for p in pieces:
            p = p.strip('.')
            if not p:
                continue
            if len(p) <= 3 and p.isupper() and p.isalpha():
                ini.extend(ch + '.' for ch in p)
            else:
                ini.append(p[0].upper() + '.')
        if len(pieces) > 1 and len(ini) == len(pieces):
            out.append('-'.join(ini))
        else:
            out.extend(ini)
    return ' '.join(out)


PARTICLES = {'de', 'del', 'della', 'der', 'den', 'van', 'von', 'la', 'le', 'du', 'di', 'da', 'dos', 'bin', 'al', 'el', 'ter'}


def _cap(t):
    return re.fullmatch(r"[A-Z][A-Za-z'\u2019\-]*\.?", t) is not None


def _is_initial(t):
    return re.fullmatch(r'[A-Z]\.?', t) is not None


def _looks_like_person(toks):
    if not (2 <= len(toks) <= 5) or _is_initial(toks[-1]):
        return False
    body = [t for t in toks if t.lower() not in PARTICLES]
    for t in body:
        if not (_cap(t) or _is_initial(t)):
            return False
        if re.search(r'\w\.\w', t):
            return False
        if t.lower().strip('.') in ORG_WORDS:
            return False
    if any(len(t.strip('.')) >= 2 and t.strip('.').isupper() for t in body):
        return False
    if len(toks) == 2:
        return True
    if _is_initial(toks[0]):
        return True
    mids = [t for t in toks[1:-1] if t.lower() not in PARTICLES]
    if len(toks) >= 3 and all(_is_initial(m) for m in mids):
        return True
    return len(toks) == 3          # 'John Paul Taylor': no org cue words, treat as a person


def parse_author(a):
    a = clean(a).strip(',:; ')
    a = AUTHOR_FIXES.get(a.lower(), a)
    if not a or a.lower() in ('null', 'null, null', 'et al', 'et al.'):
        return None
    if ',' in a:
        parts = [p.strip() for p in a.split(',') if p.strip()]
        head = parts[0].split(' ')
        if len(parts) == 2 and parts[1].lower().strip('.') in (ORG_WORDS | {'inc', 'llc', 'ltd'}) and ' ' not in parts[1]:
            return {'k': 'o', 'text': parts[0] + ' ' + parts[1]}
        if len(head) >= 4 or any(w.lower().strip('.') in ORG_WORDS for w in head):
            return {'k': 'o', 'text': a, 'frag': True}
        suffix = ''
        rest = parts[1:]
        if rest and rest[-1].lower().rstrip('.') in SUFFIX:
            suffix = SUFFIX[rest[-1].lower().rstrip('.')]
            rest = rest[:-1]
        if len(rest) == 1 and rest[0].lower().strip('.') in ORG_WORDS | {'inc', 'llc', 'ltd'}:
            return {'k': 'o', 'text': parts[0] + ' ' + rest[0]}
        if len(rest) == 1:
            return {'k': 'p', 'last': parts[0], 'ini': _initials(rest[0]), 'suf': suffix}
        if not rest:
            return {'k': 'o', 'text': parts[0]}
        return {'k': 'raw', 'text': a}
    toks = a.split(' ')
    suffix = ''
    if len(toks) > 2 and toks[-1].lower().rstrip('.') in SUFFIX:
        suffix = SUFFIX[toks[-1].lower().rstrip('.')]
        toks = toks[:-1]
    # Vancouver style: 'Zhang J', 'Mezei MM'
    if len(toks) == 2 and re.fullmatch(r"[A-Z][a-z'\u2019\-]+", toks[0]) and re.fullmatch(r'[A-Z]{1,3}', toks[1]):
        return {'k': 'p', 'last': toks[0], 'ini': _initials(toks[1]), 'suf': suffix}
    if _looks_like_person(toks):
        idx = next((i for i, t in enumerate(toks) if i > 0 and t.lower() in PARTICLES), len(toks) - 1)
        last = ' '.join(toks[idx:])
        return {'k': 'p', 'last': last, 'ini': _initials(' '.join(toks[:idx])), 'suf': suffix}
    return {'k': 'o', 'text': a}


def _merge_split_orgs(raw):
    lines = [l for l in re.split(r'[\r\n]+', str(raw or '')) if l.strip()]
    out, i = [], 0
    while i < len(lines):
        cur = lines[i]
        nxt = lines[i + 1] if i + 1 < len(lines) else None
        if (nxt is not None and cur.endswith(' ') and ',' not in cur and ',' not in nxt
                and len(cur.split()) >= 3 and len(nxt.split()) <= 2
                and any(w.lower().strip('.') in ORG_WORDS for w in cur.split())):
            out.append(cur.rstrip() + ' ' + nxt.strip())
            i += 2
        else:
            out.append(cur)
            i += 1
    return out


def parse_authors(raw):
    people = []
    for line in _merge_split_orgs(raw):
        line = clean(line)
        if not line:
            continue
        if '&' in line and line.count(',') >= 3:
            pairs = re.findall(r"([A-Z][^,&]*?),\s*((?:[A-Z]\.\s?)+)", line)
            if len(pairs) >= 2:
                for last, ini in pairs:
                    people.append({'k': 'p', 'last': clean(last), 'ini': _initials(ini), 'suf': ''})
                continue
        p = parse_author(line)
        if p:
            people.append(p)
    return people


def _name_inverted(p):
    if p['k'] == 'p':
        s = p['last']
        if p['ini']:
            s += ', ' + p['ini']
        if p['suf']:
            s += ', ' + p['suf']
        return s
    return p['text']


def _name_direct(p):
    if p['k'] == 'p':
        s = (p['ini'] + ' ' if p['ini'] else '') + p['last']
        if p['suf']:
            s += ', ' + p['suf']
        return s
    return p['text']


def author_string(people):
    items = [_name_inverted(p) for p in people]
    n = len(items)
    if n == 0:
        return ''
    if n == 1:
        return items[0]
    if n <= 20:
        return ', '.join(items[:-1]) + ', & ' + items[-1]
    return ', '.join(items[:19]) + ', . . . ' + items[-1]


def editor_string(people):
    items = [_name_direct(p) for p in people]
    n = len(items)
    if n == 0:
        return ''
    if n == 1:
        return items[0] + ' (Ed.)'
    if n == 2:
        return items[0] + ' & ' + items[1] + ' (Eds.)'
    return ', '.join(items[:-1]) + ', & ' + items[-1] + ' (Eds.)'


def sort_key(people, title):
    if people:
        return tuple(re.sub(r'^[^a-z0-9]+', '', (p['last'] if p['k'] == 'p' else p['text']).lower()) for p in people)
    t = re.sub(r'^[^a-z0-9]+', '', clean(title).lower())
    t = re.sub(r'^(a|an|the)\s+', '', t)
    return (t,)


# --------------------------------------------------------------------- dates
def _parse_md(s):
    s = clean(s).rstrip('/')
    if not s:
        return None, None, None
    m = re.match(r'^([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})$', s)
    if m and m.group(1)[:3].lower() in MON_IDX:
        return int(m.group(3)), MON_IDX[m.group(1)[:3].lower()], int(m.group(2))
    m = re.match(r'^([A-Za-z]{3,9})\.?\s+(\d{4})$', s)
    if m and m.group(1)[:3].lower() in MON_IDX:
        return int(m.group(2)), MON_IDX[m.group(1)[:3].lower()], None
    m = re.match(r'^(\d{1,2})/(\d{1,2})$', s)
    if m and 1 <= int(m.group(1)) <= 12 and 1 <= int(m.group(2)) <= 31:
        return None, int(m.group(1)), int(m.group(2))
    m = re.match(r'^(\d{1,2})/(\d{1,2})/(\d{4})$', s)
    if m:
        return int(m.group(3)), int(m.group(1)), int(m.group(2))
    m = re.match(r'^(\d{4})[/-](\d{1,2})[/-](\d{1,2})$', s)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    m = re.match(r'^(\d{4})\s+([A-Za-z]{3,9})\.?(?:\s+(\d{1,2}))?', s)
    if m and m.group(2)[:3].lower() in MON_IDX:
        return int(m.group(1)), MON_IDX[m.group(2)[:3].lower()], int(m.group(3)) if m.group(3) else None
    m = re.match(r'^([A-Za-z]{3,9})\.?(?:\s+(\d{1,2}))?(?:\s*[-–]\s*[A-Za-z0-9 ]+)?$', s)
    if m and m.group(1)[:3].lower() in MON_IDX:
        return None, MON_IDX[m.group(1)[:3].lower()], int(m.group(2)) if m.group(2) else None
    m = re.match(r'^(\d{4})$', s)
    if m:
        return int(m.group(1)), None, None
    return None, None, None


def get_date(row):
    """Returns (year_text, month, day). year_text may be 'n.d.' or 'in press'."""
    ytxt = clean(row.get('year'))
    y, mo, d = _parse_md(ytxt)
    if y is None:
        m = re.search(r'(\d{4})', ytxt)
        if m:
            y = int(m.group(1))
    if y is None and ytxt.lower() in ('in press', 'forthcoming'):
        return 'in press', None, None
    if mo is None:
        y2, mo2, d2 = _parse_md(row.get('date'))
        if mo2 and (y2 is None or y is None or y2 == y):
            mo, d = mo2, d2
            if y is None and y2:
                y = y2
    if y is None:
        return 'n.d.', None, None
    return str(y), mo, d


def date_text(row, full):
    y, mo, d = get_date(row)
    if full and mo and y.isdigit():
        return y + ', ' + MONTHS[mo - 1] + (' ' + str(d) if d else '')
    return y


# -------------------------------------------------------------------- pieces
def doi_of(row):
    d = clean(str(row.get('electronic_resource_number') or '').replace('\r', '\n').split('\n')[0])
    d = re.sub(r'^(https?://(dx\.)?doi\.org/|doi:\s*)', '', d, flags=re.I)
    return d if d.startswith('10.') else ''


def url_of(row):
    for u in re.split(r'[\r\n]+', str(row.get('url') or '')):
        u = clean(u)
        if u.lower().startswith('http'):
            return u
    return ''


def link_html(row, skip_hosts=()):
    d = doi_of(row)
    if d:
        u = 'https://doi.org/' + d
        return '<a href="%s" target="_blank">%s</a>' % (html.escape(u), esc(u))
    u = url_of(row)
    if u and not any(h in u.lower() for h in skip_hosts):
        return '<a href="%s" target="_blank">%s</a>' % (html.escape(u), esc(u))
    return ''


def fmt_pages(p):
    p = clean(p)
    if not p:
        return ''
    p = re.sub(r'\s*(--|-|–|—)\s*', '–', p)
    m = re.match(r'^(\d+)–(\d+)$', p)
    if m and len(m.group(2)) < len(m.group(1)):
        n = len(m.group(1)) - len(m.group(2))
        p = m.group(1) + '–' + m.group(1)[:n] + m.group(2)
    if '–' not in p and ((re.search(r'[A-Za-z]', p) and re.search(r'\d', p)) or re.fullmatch(r'\d+', p)):
        return 'Article ' + p
    return p


def pcount(p):
    return ('pp. ' if '–' in p else 'p. ') + p


EDITION = re.compile(r'^(\d+)(st|nd|rd|th)?\.?( ed\.?| edition)?$', re.I)


def ordinal(n):
    n = int(n)
    if 10 <= n % 100 <= 20:
        suf = 'th'
    else:
        suf = {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')
    return str(n) + suf


def title_block(title, vocab, italic, extra='', bracket='', local=frozenset()):
    """Title (+ optional '(extra)' and '[bracket]') followed by its period."""
    t = sentence_case(title or 'Untitled', vocab, local)
    body = ital(t) if italic else esc(t)
    if extra:
        body += ' (' + esc(extra) + ')'
    if bracket:
        body += ' [' + esc(bracket) + ']'
    if extra or bracket or not t.endswith(('?', '!', '.')):
        body += '.'
    return body


def lead(people, role, tblock, row, full_date):
    """Author + date; if there is no author the title block takes its place."""
    dtxt = date_text(row, full_date)
    a = author_string(people)
    if a:
        a = esc(a)
        if role:
            return a + ' (' + role + '). (' + dtxt + ').', True
        return a + ('' if a.endswith('.') else '.') + ' (' + dtxt + ').', True
    return tblock + ' (' + dtxt + ').', False


def own_names(people):
    s = set()
    for p in people:
        s.add(_name_inverted(p).lower())
        s.add(p.get('text', '').lower())
    return s


def looks_abbrev(j):
    if '.' in j:
        return True
    words = [w for w in re.split(r'[\s:]+', j) if w]
    small = {'of', 'and', 'the', 'for', 'in', 'on', '&', 'to'}
    core = [w for w in words if w.lower() not in small]
    return len(core) >= 3 and sum(len(w) for w in core) / len(core) <= 4.6 and not re.search(r'\b(Journal|Review|Reviews|Research|Medicine|Health|Science|Sciences)\b', j)


# -------------------------------------------------------------- classification
def classify(row):
    t = row.get('reference_type')
    sec = clean(row.get('secondary_title'))
    cite = clean(row.get('volume')) or clean(row.get('pages')) or doi_of(row) or clean(row.get('number'))
    if t in (0, 33) and sec and cite:
        return 'article'
    if t == 1:
        return 'book'
    if t == 7:
        return 'chapter' if sec and sec.lower() != clean(row.get('title')).lower() else 'report'
    if t in (10, 32):
        return 'report'
    if t == 21:
        return 'film'
    if t == 34:
        return 'video'
    if t == 3:
        return 'presentation'
    if t in (25, 29):
        return 'graphic' if not sec else 'web'
    if t == 4:
        return 'personal'
    if t in (5, 8):
        return 'news'
    return 'web'


def site_name(row, people):
    names = own_names(people)
    title = clean(row.get('title')).lower()
    for cand in (clean(row.get('secondary_title')), clean(row.get('publisher'))):
        if cand and cand.lower() not in names and cand.lower() != title:
            return cand
    return ''


# ----------------------------------------------------------------- main entry
def format_reference(row, vocab, jmap):
    """row: dict of refs columns. Returns dict(html, key, kind, notes)."""
    kind = classify(row)
    people = parse_authors(row.get('author'))
    title = clean(row.get('title')) or 'Untitled'
    notes = []
    if kind == 'personal':
        return {'html': '', 'key': sort_key(people, title), 'kind': kind, 'notes': notes}
    if re.match(r'^<.*\.\w{2,4}>$', title):
        notes.append('title is a file name')
    names = own_names(people)
    parts = []
    local = proper_words(clean(row.get('abstract')) + ' ' + clean(row.get('keywords')))
    tblk = lambda *a, **k: title_block(*a, local=local, **k)

    if kind == 'article':
        journal = clean(row.get('secondary_title'))
        norm = re.sub(r'\s+', ' ', journal.lower().replace('.', '')).strip()
        full = jmap.get(norm)
        if full and full != journal:
            journal = full
        else:
            journal = tidy_journal(journal)
        if not full and looks_abbrev(journal):
            notes.append('journal name may be abbreviated')
        vol, iss = clean(row.get('volume')), clean(row.get('number'))
        mv = re.match(r'^(\d+)\s*\(\s*(.+?)\s*\)$', vol)
        if mv:
            vol, iss = mv.group(1), (iss or mv.group(2))
        pages = fmt_pages(row.get('pages'))
        tb = tblk(title, vocab, False)
        head, has_auth = lead(people, '', tb, row, False)
        parts.append(head)
        if has_auth:
            parts.append(tb)
        src = ital(journal)
        if vol:
            src += ', ' + ital(vol) + ('(' + esc(iss) + ')' if iss and len(iss) <= 12 else '')
        if pages:
            src += ', ' + esc(pages)
        parts.append(src + ('' if src.endswith('.') else '.'))
        lk = link_html(row)
        if lk:
            parts.append(lk)
        else:
            notes.append('no DOI or URL')

    elif kind == 'book':
        m = EDITION.match(clean(row.get('edition')))
        ed = ordinal(m.group(1)) + ' ed.' if m and int(m.group(1)) > 1 else ''
        tb = tblk(title, vocab, True, extra=ed)
        head, has_auth = lead(people, '', tb, row, False)
        parts.append(head)
        if has_auth:
            parts.append(tb)
        pub = clean(row.get('publisher')) or clean(row.get('secondary_title'))
        if pub and pub.lower() not in names:
            parts.append(esc(pub) + '.')
        lk = link_html(row, skip_hosts=('books.google', 'amazon.', 'goodreads'))
        if lk:
            parts.append(lk)

    elif kind == 'chapter':
        tb = tblk(title, vocab, False)
        head, has_auth = lead(people, '', tb, row, False)
        parts.append(head)
        if has_auth:
            parts.append(tb)
        eds = editor_string(parse_authors(row.get('secondary_author')))
        book = sentence_case(row.get('secondary_title'), vocab, local)
        pg = fmt_pages(row.get('pages'))
        ins = 'In ' + (esc(eds) + ', ' if eds else '') + ital(book)
        if pg and not pg.startswith('Article'):
            ins += ' (' + esc(pcount(pg)) + ')'
        parts.append(ins + '.')
        pub = clean(row.get('publisher'))
        if pub and pub.lower() not in names:
            parts.append(esc(pub) + '.')
        lk = link_html(row)
        if lk:
            parts.append(lk)

    elif kind == 'report':
        isbn = clean(row.get('isbn'))
        num = isbn if re.search(r'[A-Za-z]', isbn) else clean(row.get('number'))
        if num and not re.search(r'\b(no|number|publication|report)\b', num, re.I):
            num = 'Report No. ' + num
        tb = tblk(title, vocab, True, extra=num)
        head, has_auth = lead(people, '', tb, row, False)
        parts.append(head)
        if has_auth:
            parts.append(tb)
        pub = clean(row.get('publisher'))
        if pub and pub.lower() not in names:
            parts.append(esc(pub) + '.')
        lk = link_html(row)
        if lk:
            parts.append(lk)

    elif kind in ('film', 'video'):
        label = 'Film' if kind == 'film' else 'Video'
        role = ''
        if kind == 'film' and people:
            role = 'Directors' if len(people) > 1 else 'Director'
        tb = tblk(title, vocab, True, bracket=label)
        head, has_auth = lead(people, role, tb, row, True)
        parts.append(head)
        if has_auth:
            parts.append(tb)
        url = url_of(row)
        plat = clean(row.get('secondary_title')) or clean(row.get('publisher'))
        if 'youtube.com' in url.lower() or 'youtu.be' in url.lower():
            plat = 'YouTube'
        if plat and plat.lower() not in names:
            parts.append(esc(plat) + '.')
        lk = link_html(row)
        if lk:
            parts.append(lk)

    elif kind == 'presentation':
        tb = tblk(title, vocab, True, bracket='Conference presentation')
        head, has_auth = lead(people, '', tb, row, True)
        parts.append(head)
        if has_auth:
            parts.append(tb)
        venue = clean(row.get('secondary_title')) or clean(row.get('publisher'))
        if venue and venue.lower() not in names:
            parts.append(esc(venue) + '.')
        lk = link_html(row)
        if lk:
            parts.append(lk)

    elif kind == 'news':
        tb = tblk(title, vocab, False)
        head, has_auth = lead(people, '', tb, row, True)
        parts.append(head)
        if has_auth:
            parts.append(tb)
        src = clean(row.get('secondary_title')) or clean(row.get('publisher'))
        if src:
            parts.append(ital(src) + '.')
        lk = link_html(row)
        if lk:
            parts.append(lk)

    else:  # web page / online document / graphic
        tb = tblk(title, vocab, True, bracket='Infographic' if kind == 'graphic' else '')
        head, has_auth = lead(people, '', tb, row, True)
        parts.append(head)
        if has_auth:
            parts.append(tb)
        site = site_name(row, people)
        if site:
            parts.append(esc(site) + '.')
        lk = link_html(row)
        if lk:
            parts.append(lk)

    out = ' '.join(parts)
    out = re.sub(r'\.\.(?!\.)', '.', out)
    if not people:
        notes.append('no author')
    return {'html': out, 'key': sort_key(people, title) + (get_date(row)[0],), 'kind': kind, 'notes': notes}


JOURNAL_FIXES = {
    'accid anal prev': 'Accident Analysis & Prevention',
    'neurol clin pract': 'Neurology: Clinical Practice',
    'brain behav immun': 'Brain, Behavior, and Immunity',
    'ethn dis': 'Ethnicity & Disease',
    'ther adv rare dis': 'Therapeutic Advances in Rare Disease',
    'nature reviews immunology': 'Nature Reviews Immunology',
}


def journal_title_case(name):
    words = name.split(' ')
    cand = [re.sub(r'[^A-Za-z]', '', w) for w in words]
    cand = [w for w in cand if len(w) >= 3 and w.lower() not in STOP and not any(ch.isupper() for ch in w[1:])]
    if len(cand) < 2 or sum(1 for w in cand if w[0].islower()) / len(cand) < 0.5:
        return name
    out = []
    for i, w in enumerate(words):
        lw = re.sub(r'[^a-z]', '', w.lower())
        if i > 0 and lw in STOP and not words[i - 1].endswith(':'):
            out.append(w.lower())
        elif w[:1].islower():
            out.append(w[0].upper() + w[1:])
        else:
            out.append(w)
    return ' '.join(out)


def tidy_journal(name):
    name = journal_title_case(name)
    name = re.sub(r'\. Part ', ' Part ', name)
    if re.search(r'\. (Chinese|Japanese|Korean) ', name):
        name = name.split('. ', 1)[1]
    name = re.sub(r'\s*\([^)]*,[^)]*\)$', '', name)        # drop place qualifiers: (London, England)
    name = re.sub(r'^PLoS\b', 'PLOS', name)
    name = re.sub(r'^Plos\b', 'PLOS', name)
    name = re.sub(r'^PLOS One$', 'PLOS ONE', name)
    return name


def build_journal_map(rows):
    """rows: (term, abbr1, abbr2, abbr3) from the EndNote journal term list."""
    m, bad = {}, set()
    norm = lambda s: re.sub(r'\s+', ' ', str(s or '').lower().replace('.', '')).strip()
    rows = list(rows)
    full = {norm(r[0]) for r in rows}
    for term, a1, a2, a3 in rows:
        for a in (a1, a2, a3):
            k = norm(a)
            if not k or k == norm(term) or k in full:      # never rewrite a real full name
                continue
            if k in m and m[k] != term:
                bad.add(k)
            m[k] = term
    for k in bad:
        m.pop(k, None)
    m = {k: tidy_journal(v) for k, v in m.items()}
    m.update(JOURNAL_FIXES)
    return m


# ------------------------------------------------------------ web-app entry point
_CACHE = {'stamp': None, 'vocab': None, 'jmap': None}


def _context(conn, db_path):
    import os
    stamp = os.path.getmtime(db_path)
    if _CACHE['stamp'] != stamp:
        cur = conn.cursor()
        texts = []
        cur.execute("SELECT abstract, title FROM refs WHERE trash_state = 0")
        for ab, ti in cur.fetchall():
            texts.append(ab)
            if ti and not _is_title_case(clean(ti)):
                texts.append(ti)
        try:
            cur.execute("SELECT term, abbr1, abbr2, abbr3 FROM jterms")
            jmap = build_journal_map(cur.fetchall())
        except Exception:
            jmap = {}
        _CACHE.update(stamp=stamp, vocab=build_vocab(texts), jmap=jmap)
    return _CACHE['vocab'], _CACHE['jmap']


def render(db_path, ids):
    """Returns {'html': ..., 'count': n} - a complete APA 7 reference list for the given ref ids."""
    import sqlite3
    ids = [str(int(i)) for i in ids]
    if not ids:
        return {'html': '<em>No matches found.</em>', 'count': 0}
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.create_collation('ENCI_Base', lambda a, b: (a > b) - (a < b))
    try:
        vocab, jmap = _context(conn, db_path)
        cur = conn.cursor()
        cur.execute('SELECT * FROM refs WHERE id IN (' + ','.join(ids) + ')')
        items, personal, notes = [], 0, Counter()
        for row in cur.fetchall():
            o = format_reference(dict(row), vocab, jmap)
            if o['kind'] == 'personal':
                personal += 1
                continue
            items.append(o)
            for n in o['notes']:
                notes[n] += 1
    finally:
        conn.close()
    items.sort(key=lambda o: o['key'])
    style = "margin:0 0 12px 2em;text-indent:-2em;"
    out = ''.join("<p style='%s'>%s</p>" % (style, o['html']) for o in items)
    msgs = []
    if notes.get('title is a file name'):
        n = notes['title is a file name']
        msgs.append('%d entr%s ha%s a file name instead of a title - fix in EndNote.'
                    % (n, 'y' if n == 1 else 'ies', 's' if n == 1 else 've'))
    if notes.get('journal name may be abbreviated'):
        n = notes['journal name may be abbreviated']
        msgs.append('%d journal name%s may still be abbreviated.' % (n, '' if n == 1 else 's'))
    note = ("<p style='margin:0;'>" + ' '.join(esc(m) for m in msgs) + '</p>') if msgs else ''
    return {'html': out or '<em>No matches found.</em>', 'count': len(items), 'note': note}
