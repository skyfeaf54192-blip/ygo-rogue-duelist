"""Adds Synchro Summoning: 70 early 5D's-era cards (Tuners, Synchro Monsters and their support) and a ninth custom
pack, "Synchro Summit", that holds them. The duel engine (EDOPro) and its card scripts already play Synchro Summons;
this only brings the cards into the game's card pool, like tools/add_nov24_plant_cards.py did for the Plant cards.

They are outside the era cutoff, so they go into data/era-cards.json and data/opponent-card-exceptions.json (which
tools/build_content.py keeps on a rebuild). Card data and English text come from runtime/expansions/cards.cdb, the
engine's own database. Translations come from mycard's locale databases (the locales/ folder of
https://github.com/mycard/ygopro-database, the same source as tools/i18n/build_catalog.py). Pass it with --locales:
without it the new cards show English text and android/test_i18n.mjs reports them as untranslated.

Card pictures are not in this repository's history for these cards. Give a folder of <id>.jpg files with --art. With
--download, the missing pictures are first fetched once into that folder from images.ygoprodeck.com (one request at
a time, well under their 20-per-second limit; they ask that pictures be downloaded once and stored locally).

Usage:
  python tools/add_synchro_cards.py --art <dir> [--download] --locales <ygopro-database/locales>
  node tools/generate_custom_pack_art.cjs      (draws the Synchro Summit cover from Stardust Dragon's art)

Never overwrites an existing card, translation, picture or pack entry; re-running changes nothing.
"""
import argparse, json, runpy, shutil, sqlite3, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
runpy.run_path(str(ROOT / 'tools/safe_write.py'))['install']()
toon = runpy.run_path(str(ROOT / 'tools/add_nov23_toon_cards.py'), run_name='synchro')
RACES, ATTRIBUTES, LANGS, spell_race = toon['RACES'], toon['ATTRIBUTES'], toon['LANGS'], toon['spell_race']

PACK_ID = 'CUSTOM-SYNCHRO-SUMMIT'
PACK_ART = {'id': PACK_ID, 'name': 'Synchro Summit', 'card': 44508094, 'boss': 'Stardust Dragon', 'tint': '#d9dde6',
            'theme': 'Tuners, Synchro Monsters and their support'}

# name: (id, rare). Rare = the pack's rare slot. Every card a card here names is also here
# (tools/test_custom_packs.py): Junk/Nitro/Turbo/Drill/Road Synchron for their Warriors, Stardust Dragon for its Traps.
# Token summoners (Doppelwarrior, Battle Waltz) are left out: tools/cache_tokens.py would need their tokens catalogued.
# So are Psychic monsters (Krebons, Magical Android...): the game's card Types stop at the 2005 ones.
CARDS = {
    # Synchro Monsters (Extra Deck)
    'Junk Warrior': (60800381, False), 'Stardust Dragon': (44508094, True), 'Red Dragon Archfiend': (70902743, True),
    'Black Rose Dragon': (73580471, True), 'Nitro Warrior': (18013090, False), 'Goyo Guardian': (7391448, True),
    'Gaia Knight, the Force of Earth': (97204936, False), 'Armory Arm': (29071332, False),
    'Ancient Fairy Dragon': (25862681, True), 'Power Tool Dragon': (2403771, True),
    'Mist Wurm': (27315304, True), 'Colossal Fighter': (23693634, True), 'Iron Chain Dragon': (19974580, False),
    'Avenging Knight Parshath': (69514125, False), 'Turbo Warrior': (46195773, False), 'Dark Strike Fighter': (32646477, False),
    'Arcanite Magician': (31924889, True), 'Brionac, Dragon of the Ice Barrier': (50321796, True),
    'Explosive Magician': (33413279, False), 'Lightning Warrior': (87259077, False), 'Ally of Justice Catastor': (26593852, True),
    'Drill Warrior': (3429238, False), 'Road Warrior': (2322421, True), 'Gravity Warrior': (44035031, False),
    'Stardust Spark Dragon': (83994433, True), 'Crimson Blader': (80321197, True),
    # Tuners
    'Junk Synchron': (63977008, True), 'Nitro Synchron': (96182448, False), 'Dark Resonator': (97021916, False),
    'Debris Dragon': (14943837, True), 'Hyper Synchron': (40348946, False),
    'Torapart': (83370323, False), 'Turbo Synchron': (67270095, False), 'Drill Synchron': (56286179, False),
    'Effect Veiler': (97268402, True), 'Glow-Up Bulb': (67441435, True), 'Plaguespreader Zombie': (33420078, True),
    'Road Synchron': (71971554, False), 'Quickdraw Synchron': (20932152, True), 'Jutte Fighter': (60410769, False),
    'Twilight Rose Knight': (2986553, False), 'Changer Synchron': (25652655, False),
    'Sinister Sprocket': (61632317, False), 'Trap Eater': (13821299, False),
    # Non-Tuner support
    'Speed Warrior': (9365703, False), 'Quillbolt Hedgehog': (23571046, True),
    'Sonic Chick': (36472900, False), 'Synchron Explorer': (36643046, False),
    'Fortress Warrior': (66288028, False), 'Shield Warrior': (95360850, False), 'Level Eater': (57421866, False),
    'Twin-Sword Marauder': (40225398, False), 'Card Trooper': (85087012, True), 'Tuningware': (92676637, False),
    # Spells and Traps
    'Scrap-Iron Scarecrow': (98427577, False), 'Starlight Road': (58120309, True), 'Urgent Tuning': (94634433, False),
    'Tuning': (96363153, False), 'Synchro Strike': (30123142, False),
    'Shooting Star': (47264717, False), 'Fighting Spirit': (6178850, False), 'Junk Box': (37745919, False),
    'Synchro Material': (14507213, False),
}
IDS = tuple(cid for cid, _ in CARDS.values())
RARE = {cid for cid, rare in CARDS.values() if rare}
EXTRA_TYPES = 0x40 | 0x2000 | 0x800000 | 0x4000000
# Nightmare Legion holds the whole Archfiend archetype (tools/complete_custom_pack_references.py): Red Dragon Archfiend
# joins it as a rare too.
ARCHETYPE_HOMES = {'CUSTOM-NIGHTMARE-LEGION': (70902743,)}


def kind(typ):
    """The card's frame line, as the game and YGOPRODeck spell it (Synchro and Tuner added to the Toon tool's)."""
    if typ & 1:
        if typ & 0x2000:
            return 'Synchro Tuner Monster' if typ & 0x1000 else 'Synchro Monster'
        if typ & 0x1000:
            return 'Tuner Monster'
        return 'Toon Monster' if typ & 0x400000 else 'Effect Monster' if typ & 32 else 'Normal Monster'
    return 'Spell Card' if typ & 2 else 'Trap Card'


def card_entry(db, cid):
    row = db.execute('select * from datas where id=?', (cid,)).fetchone()
    assert row, f'{cid} is not in runtime/expansions/cards.cdb'
    _, ot, alias, setcode, typ, atk, defense, level, race, attr, cat = row
    txt = db.execute('select * from texts where id=?', (cid,)).fetchone()
    monster = typ & 1
    return dict(id=cid, name=txt[1], desc=txt[2].replace('\r\n', '\n'), type=kind(typ),
                race=RACES.get(race, 'Normal') if monster else spell_race(typ), attribute=ATTRIBUTES.get(attr, ''),
                level=level & 255, atk=atk if monster else 0, defense=defense if monster else 0, date='', sets=[],
                image=f'https://images.ygoprodeck.com/images/cards/{cid}.jpg',
                data=dict(code=cid, alias=alias, setcodes=[(setcode >> n) & 65535 for n in (0, 16, 32, 48) if (setcode >> n) & 65535],
                          type=typ, level=level & 255, attribute=attr, race=str(race), attack=atk if monster else 0,
                          defense=defense if monster else 0, lscale=0, rscale=0, link_marker=0),
                strings=[s or '' for s in txt[3:19]])


def download(art):
    art.mkdir(parents=True, exist_ok=True)
    for cid in IDS:
        target = art / f'{cid}.jpg'
        if target.exists():
            continue
        req = urllib.request.Request(f'https://images.ygoprodeck.com/images/cards/{cid}.jpg', headers={'User-Agent': 'ygo-rogue-synchro-tool'})
        with urllib.request.urlopen(req, timeout=30) as r:
            target.write_bytes(r.read())
        print('downloaded', cid)
        time.sleep(0.2)


def add_cards(art):
    db = sqlite3.connect(ROOT / 'runtime/expansions/cards.cdb')
    scripts = set(json.loads((ROOT / 'android/web/scripts.json').read_text(encoding='utf8')))
    era_path, exc_path = ROOT / 'data/era-cards.json', ROOT / 'data/opponent-card-exceptions.json'
    era = json.loads(era_path.read_text(encoding='utf8'))
    exceptions = json.loads(exc_path.read_text(encoding='utf8'))
    have, have_exc = {c['id'] for c in era}, {c['id'] for c in exceptions}
    missing_art = [cid for cid in IDS if not (art / f'{cid}.jpg').exists() and not (ROOT / 'assets/cards' / f'{cid}.jpg').exists()]
    if missing_art:
        raise SystemExit(f'No picture for {len(missing_art)} cards in {art} (e.g. {missing_art[:5]}). Add them, or pass --download.')
    for name, (cid, _) in CARDS.items():
        card = card_entry(db, cid)
        assert card['name'] == name, (cid, card['name'], name)
        assert f'c{cid}.lua' in scripts or not card['data']['type'] & (0x20 | 0x2000 | 6), f'No engine script for {name}'
        if cid not in have:
            era.append(card)
        if cid not in have_exc:
            exceptions.append(card)
        for folder in ('assets/cards', 'runtime/pics'):
            target = ROOT / folder / f'{cid}.jpg'
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(art / f'{cid}.jpg', target)
        print('card', cid, card['name'], card['type'])
    era_path.write_text(json.dumps(era, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    exc_path.write_text(json.dumps(exceptions, ensure_ascii=False, indent=2) + '\n', encoding='utf8')


def add_translations(locales):
    for lang, folder in LANGS.items():
        path = ROOT / f'data/i18n/cards/{lang}.json'
        table = json.loads(path.read_text(encoding='utf8'))
        local = sqlite3.connect(Path(locales) / folder / 'cards.cdb')
        for cid in IDS:
            row = local.execute('select name,desc,' + ','.join(f'str{i}' for i in range(1, 17)) + ' from texts where id=?', (cid,)).fetchone()
            if not row or str(cid) in table:
                continue
            strs = [s or '' for s in row[2:]]
            while strs and not strs[-1]:
                strs.pop()
            table[str(cid)] = [row[0], (row[1] or '').replace('\r\n', '\n'), strs]
        path.write_text(json.dumps(table, ensure_ascii=False, separators=(',', ':')), encoding='utf8')
        print('translations', lang)


def add_pack():
    path = ROOT / 'data/packs.json'
    packs = json.loads(path.read_text(encoding='utf8'))
    if not any(p['id'] == PACK_ID for p in packs):
        common = sorted(cid for cid in IDS if cid not in RARE)
        rare = sorted(RARE)
        rarities = {str(cid): ['Rare' if cid in RARE else 'Common'] for cid in IDS}
        packs.append(dict(id=PACK_ID, name=PACK_ART['name'], region='CUSTOM', code='SYNCHRO-SUMMIT', image='', common=common,
                          rare=rare, size=9, rarities=rarities, rare_display=list(rare),
                          rarity_source='Custom pack; rarity set for this game', outside_puzzles=True))
        print('pack', PACK_ID, len(common), 'common', len(rare), 'rare')
    for pack in packs:
        for cid in ARCHETYPE_HOMES.get(pack['id'], ()):
            if cid not in pack['common'] + pack['rare']:
                pack['rare'].append(cid)
                pack.setdefault('rarities', {})[str(cid)] = ['Rare']
                pack.setdefault('rare_display', []).append(cid)
                print('pack', pack['id'], 'rare', cid)
    path.write_text(json.dumps(packs, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    art_path = ROOT / 'data/custom-pack-art.json'
    meta = json.loads(art_path.read_text(encoding='utf8'))
    if not any(p['id'] == PACK_ID for p in meta['packs']):
        meta['packs'].append(PACK_ART)
        art_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
        print('pack art entry', PACK_ID)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--art', required=True, type=Path, help='folder of <id>.jpg card pictures')
    ap.add_argument('--download', action='store_true', help='fetch missing pictures into --art first')
    ap.add_argument('--locales', help="mycard locales folder (optional): official card text in 8 languages")
    a = ap.parse_args()
    if a.download:
        download(a.art)
    add_cards(a.art)
    if a.locales:
        add_translations(a.locales)
    add_pack()
    if not (ROOT / 'assets/packs' / f'{PACK_ID}.jpg').exists():
        print('Next: node tools/generate_custom_pack_art.cjs  (draws assets/packs/CUSTOM-SYNCHRO-SUMMIT.jpg)')
