"""Adds an era (this fork): data/eras/<era>.json lists its characters, each with a draft pack, signature cards and a
reference deck. content.py turns every era character whose draft pack exists into a playable duelist and an opponent of
its own era (content.ERA_CHARACTERS); this tool adds what the game reads for them:

- the cards (data/era-cards.json, data/opponent-card-exceptions.json; text from runtime/expansions/cards.cdb), their
  pictures (assets/cards, runtime/pics), translations from mycard's locales (--locales), and the tokens they create
  (data/tokens.json, data/era-tokens.json, which tools/cache_tokens.py also reads);
- one draft pack per character (data/packs.json: DRAFT-<ERA>-<KEY>, era field, kept out of the Millennium Puzzles) and
  its cover (assets/packs, drawn here from the first signature card's art), and the era's staples shop pack
  (ERA-<ERA>-STAPLES: removal and generic cards, so the era's shop can stock them);
- the opponent decks data/decks/<key>-tier-1/2/3.ydk: Tier 3 is the reference deck (topped up to 40 from the pack),
  Tier 2 keeps one copy of each rare, Tier 1 plays the pack's commons only;
- a placeholder portrait assets/era/<key>.png (a silhouette and the name), never over a picture already there: drop
  your own picture at that path to replace it.

Usage:
  python tools/add_era.py data/eras/5ds.json --art <dir> [--download] --locales <ygopro-database/locales>
--download fetches missing card and token pictures once into --art from images.ygoprodeck.com. Re-running changes nothing.
"""
import argparse, json, re, runpy, shutil, sqlite3, sys, time, urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
runpy.run_path(str(ROOT / 'tools/safe_write.py'))['install']()
syn = runpy.run_path(str(ROOT / 'tools/add_synchro_cards.py'), run_name='era')
toon = runpy.run_path(str(ROOT / 'tools/add_nov23_toon_cards.py'), run_name='era')
card_entry, LANGS, RACES = syn['card_entry'], toon['LANGS'], toon['RACES']
DB = sqlite3.connect(ROOT / 'runtime/expansions/cards.cdb')
SCRIPTS = json.loads((ROOT / 'android/web/scripts.json').read_text(encoding='utf8'))
EXTRA = 0x40 | 0x2000 | 0x800000 | 0x4000000


def jload(rel):
    return json.loads((ROOT / rel).read_text(encoding='utf8'))


def jsave(rel, data, indent=2):
    path = ROOT / rel
    old = path.read_text(encoding='utf8') if path.exists() else ''
    text = json.dumps(data, ensure_ascii=False, indent=indent) + ('\n' if not old or old.endswith('\n') else '')
    if text != old:
        path.write_text(text, encoding='utf8')


def card_id(name):
    row = DB.execute('select d.id from datas d join texts t on t.id=d.id where t.name=? and d.alias=0 order by d.id', (name,)).fetchone()
    if not row:
        raise SystemExit(f'Unknown card name: {name}')
    return row[0]


def ctype(cid):
    return DB.execute('select type from datas where id=?', (cid,)).fetchone()[0]


def tokens_of(cid):
    """Token ids a card's script creates: CreateToken(tp, <id>) with a literal, id+N, or a constant set in the script."""
    src = SCRIPTS.get(f'c{cid}.lua', '')
    found = set()
    for arg in re.findall(r'CreateToken\(\s*[^,]+,\s*([^,)]+)', src):
        arg = arg.strip()
        m = re.fullmatch(r'id\s*\+\s*(\d+)', arg)
        if m: found.add(cid + int(m.group(1)))
        elif arg.isdigit(): found.add(int(arg))
        else:  # a constant set in the script, or a global one (utility constant.lua: TOKEN_ROSE)
            m = re.search(re.escape(arg) + r'\s*=\s*(\d{5,9})', src) or next(
                (m for v in SCRIPTS.values() if (m := re.search(r'\b' + re.escape(arg) + r'\s*=\s*(\d{5,9})', v))), None)
            if m: found.add(int(m.group(1)))
    return sorted(t for t in found if (DB.execute('select type from datas where id=?', (t,)).fetchone() or (0,))[0] & 0x4000)


def parse_counts(rows):
    out = []
    for row in rows:
        n, name = row.split(' ', 1)
        out.append((card_id(name), int(n)))
    return out


def download(ids, art):
    art.mkdir(parents=True, exist_ok=True)
    for cid in ids:
        target = art / f'{cid}.jpg'
        if target.exists() or (ROOT / 'assets/cards' / target.name).exists():
            continue
        req = urllib.request.Request(f'https://images.ygoprodeck.com/images/cards/{cid}.jpg', headers={'User-Agent': 'ygo-rogue-era-tool'})
        with urllib.request.urlopen(req, timeout=30) as r:
            target.write_bytes(r.read())
        print('downloaded', cid, flush=True)
        time.sleep(0.2)


def place_art(ids, art):
    missing = [cid for cid in ids if not (art / f'{cid}.jpg').exists() and not (ROOT / 'assets/cards' / f'{cid}.jpg').exists()]
    if missing:
        raise SystemExit(f'No picture for {len(missing)} cards (e.g. {missing[:5]}). Add them to {art}, or pass --download.')
    for cid in ids:
        source = ROOT / 'assets/cards' / f'{cid}.jpg'
        if not source.exists():
            shutil.copyfile(art / f'{cid}.jpg', source)
        pic = ROOT / 'runtime/pics' / f'{cid}.jpg'
        if not pic.exists():
            pic.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, pic)


def add_cards(ids):
    era, exc = jload('data/era-cards.json'), jload('data/opponent-card-exceptions.json')
    have, have_exc = {c['id'] for c in era}, {c['id'] for c in exc}
    for cid in ids:
        card = card_entry(DB, cid)
        if card['data']['type'] & 1 and DB.execute('select race from datas where id=?', (cid,)).fetchone()[0] not in RACES:
            raise SystemExit(f"{card['name']}: its monster Type is not one of the game's (2005) Types")
        if cid not in have: era.append(card)
        if cid not in have_exc: exc.append(card)
    jsave('data/era-cards.json', era); jsave('data/opponent-card-exceptions.json', exc)


def add_tokens(summoners):
    """summoners: {card id: [token ids]}."""
    era_tokens = jload('data/era-tokens.json') if (ROOT / 'data/era-tokens.json').exists() else {}
    tokens = jload('data/tokens.json')
    have = {(t['id'], t['summoner']) for t in tokens}
    for summoner, ids in summoners.items():
        era_tokens[str(summoner)] = sorted(set(era_tokens.get(str(summoner), [])) | set(ids))
        sname = DB.execute('select name from texts where id=?', (summoner,)).fetchone()[0]
        for tid in ids:
            if (tid, summoner) not in have:
                tokens.append(dict(id=tid, name=DB.execute('select name from texts where id=?', (tid,)).fetchone()[0], summoner=summoner,
                                   summoner_name=sname, image=f'https://images.ygoprodeck.com/images/cards/{tid}.jpg'))
    jsave('data/era-tokens.json', dict(sorted(era_tokens.items())))
    jsave('data/tokens.json', tokens)


def add_translations(ids, locales):
    for lang, folder in LANGS.items():
        rel = f'data/i18n/cards/{lang}.json'
        table = jload(rel)
        local = sqlite3.connect(Path(locales) / folder / 'cards.cdb')
        for cid in ids:
            row = local.execute('select name,desc,' + ','.join(f'str{i}' for i in range(1, 17)) + ' from texts where id=?', (cid,)).fetchone()
            if not row or str(cid) in table:
                continue
            strs = [s or '' for s in row[2:]]
            while strs and not strs[-1]: strs.pop()
            table[str(cid)] = [row[0], (row[1] or '').replace('\r\n', '\n'), strs]
        (ROOT / rel).write_text(json.dumps(table, ensure_ascii=False, separators=(',', ':')), encoding='utf8')


def pack_id(spec, ch):
    return f"DRAFT-{spec['era'].upper()}-{ch['key'].upper()}"


def add_packs(spec):
    packs = jload('data/packs.json')
    by = {p['id']: p for p in packs}
    for ch in spec['characters']:
        pid = pack_id(spec, ch)
        if pid in by: continue
        common, rare = [], []
        for name in ch['pack']:
            cid = card_id(name.lstrip('*'))
            (rare if name.startswith('*') else common).append(cid)
        rarities = {str(c): ['Rare'] for c in rare} | {str(c): ['Common'] for c in common}
        packs.append(dict(id=pid, name=ch['name'], region='CUSTOM', code=f"{spec['era'].upper()}-{ch['key'].upper()}", draft_only=False,
                          size=9, image='', common=common, rare=rare, rare_display=list(rare), rarities=rarities,
                          reward_pack=spec.get('generic_pack', pid), era=spec['era'], outside_puzzles=True,
                          rarity_source='Era draft pack (this fork)'))
        print('pack', pid, len(common), 'common', len(rare), 'rare')
    st = spec.get('staples')
    if st and f"ERA-{spec['era'].upper()}-STAPLES" not in by:
        rare = [card_id(n[1:]) for n in st['cards'] if n.startswith('*')]; common = [card_id(n) for n in st['cards'] if not n.startswith('*')]
        pid = f"ERA-{spec['era'].upper()}-STAPLES"
        packs.append(dict(id=pid, name=st['name'], region='CUSTOM', code=f"{spec['era'].upper()}-STAPLES", draft_only=False, size=9, image='',
                          common=common, rare=rare, rare_display=list(rare), rarities={str(c): ['Rare'] for c in rare} | {str(c): ['Common'] for c in common},
                          era=spec['era'], outside_puzzles=True, rarity_source='Era staples pack (this fork)'))
        print('pack', pid, len(common), 'common', len(rare), 'rare')
    generic = by.get(spec.get('generic_pack'))
    if generic is not None:
        generic['era'] = spec['era']; generic['outside_puzzles'] = True
    jsave('data/packs.json', packs)


def write_deck(name, main, extra):
    text = '#created by tools/add_era.py\n#main\n' + ''.join(f'{c}\n' for c in main) + '#extra\n' + ''.join(f'{c}\n' for c in extra) + '!side\n'
    path = ROOT / 'data/decks' / f'{name}.ydk'
    if not path.exists() or path.read_text(encoding='utf8') != text:
        path.write_text(text, encoding='utf8')


def add_decks(spec):
    limits = jload('data/collector-banlist.json')['names']
    for ch in spec['characters']:
        pack = [(card_id(n.lstrip('*')), n.startswith('*')) for n in ch['pack']]
        rare = {c for c, r in pack if r}
        main_pool = [c for c, r in pack if not ctype(c) & EXTRA]
        name_of = lambda c: DB.execute('select name from texts where id=?', (c,)).fetchone()[0]
        cap = lambda c: min(3, limits.get(name_of(c), 3))
        def fill(counts, pool):
            for c in counts:
                counts[c] = min(counts[c], cap(c))
            for c in pool * 3:
                if sum(counts.values()) >= 40: break
                if counts[c] < cap(c): counts[c] += 1
            return counts
        t3 = fill(Counter(dict(parse_counts(ch['deck']))), main_pool)
        ex3 = Counter(dict(parse_counts(ch['extra'])))
        t2 = Counter({c: (1 if c in rare else n) for c, n in t3.items()})
        t2 = fill(t2, [c for c in main_pool if c not in rare])
        t1 = fill(Counter({c: n for c, n in t3.items() if c not in rare}), [c for c in main_pool if c not in rare])
        ex2 = Counter({c: min(n, 1) for c, n in ex3.items()})
        ex1 = Counter({c: 1 for c in ex3 if c not in rare}) or Counter({next(iter(ex3)): 1}) if ex3 else Counter()
        for tier, main, extra in ((1, t1, ex1), (2, t2, ex2), (3, t3, ex3)):
            if sum(main.values()) < 20: raise SystemExit(f"{ch['name']} Tier {tier}: only {sum(main.values())} main-deck cards")
            write_deck(f"{ch['key']}-tier-{tier}", list(main.elements()), list(extra.elements()))
        print('decks', ch['key'], [sum(x.values()) for x in (t1, t2, t3)])


def portrait(spec, ch):
    from PIL import Image, ImageDraw, ImageFont
    path = ROOT / 'assets/era' / f"{ch['key']}.png"
    if path.exists(): return
    path.parent.mkdir(parents=True, exist_ok=True)
    W, H = 512, 640
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    col = ch.get('color', '#666666'); rgb = tuple(int(col[i:i + 2], 16) for i in (1, 3, 5))
    d.ellipse((176, 90, 336, 260), fill=rgb + (235,))
    d.rounded_rectangle((96, 270, 416, 640), radius=150, fill=rgb + (235,))
    im.save(path)


def pack_cover(spec, ch, pid=None):
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    pid = pid or pack_id(spec, ch); path = ROOT / 'assets/packs' / f'{pid}.jpg'
    if path.exists(): return
    W, H = 720, 1440
    col = ch.get('color', '#666666'); rgb = tuple(int(col[i:i + 2], 16) for i in (1, 3, 5))
    im = Image.new('RGB', (W, H), tuple(int(v * .55 + 255 * .45) for v in rgb))
    with Image.open(ROOT / 'assets/cards' / f"{card_id(ch['signature'][0])}.jpg") as card:
        w, h = card.size; crop = card.crop((int(w * .12), int(h * .18), int(w * .88), int(h * .72)))
        im.paste(ImageOps.fit(crop, (W - 80, 760)), (40, 300))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 260), fill=rgb); d.rectangle((0, H - 300, W, H), fill=rgb)
    try: big, small = ImageFont.truetype('DejaVuSans-Bold.ttf', 64), ImageFont.truetype('DejaVuSans-Bold.ttf', 40)
    except OSError: big = small = ImageFont.load_default()
    d.text((W // 2, 130), spec['name'], fill='white', font=small, anchor='mm', stroke_width=2, stroke_fill='black')
    d.text((W // 2, H - 150), ch['name'], fill='white', font=big, anchor='mm', stroke_width=3, stroke_fill='black')
    im.save(path, quality=92)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('spec', type=Path)
    ap.add_argument('--art', required=True, type=Path)
    ap.add_argument('--download', action='store_true')
    ap.add_argument('--locales')
    a = ap.parse_args()
    spec = json.loads(a.spec.read_text(encoding='utf8'))
    names = set()
    for ch in spec['characters']:
        names |= {n.lstrip('*') for n in ch['pack']} | set(ch['signature']) | {r.split(' ', 1)[1] for r in ch['deck'] + ch['extra']}
    names |= {n.lstrip('*') for n in spec.get('staples', {}).get('cards', [])}
    ids = sorted({card_id(n) for n in names})
    summoners = {cid: t for cid in ids if (t := tokens_of(cid))}
    unresolved = [cid for cid in ids if 'CreateToken' in SCRIPTS.get(f'c{cid}.lua', '') and cid not in summoners]
    if unresolved: raise SystemExit(f'Token summoners whose tokens could not be read: {unresolved}')
    token_ids = sorted({t for ts in summoners.values() for t in ts})
    if a.download: download(ids + token_ids, a.art)
    place_art(ids + token_ids, a.art)
    add_cards(ids)
    add_tokens(summoners)
    if a.locales: add_translations(ids + token_ids, a.locales)
    add_packs(spec)
    add_decks(spec)
    for ch in spec['characters']:
        portrait(spec, ch); pack_cover(spec, ch)
    if spec.get('staples'):
        st = spec['staples']
        pack_cover(spec, dict(key='staples', name=st['name'], color='#5c6f82', signature=[st['cards'][0].lstrip('*')]), f"ERA-{spec['era'].upper()}-STAPLES")
    print(f"era {spec['era']}: {len(ids)} cards, {len(token_ids)} tokens, {len(spec['characters'])} characters")
