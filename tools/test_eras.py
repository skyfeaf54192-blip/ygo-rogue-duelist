"""Eras (this fork): every era duelist added by tools/add_era.py is playable and an opponent of its own era only. A run
plays in its duelist's era: its opponents, shop packs and shop singles stay in that era, all three decks of every era
duelist load, a whole nine-duel run finishes (lives included), and the original era never meets era duelists.
Without generated era data (a fresh checkout) there is nothing to check but the original era."""
import sys,random,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import campaign as g,content,storage,cursed_relics
base=Path(tempfile.mkdtemp(prefix='eras-',dir=ROOT/'temp'));storage.ROOT=base;g.SAVE=base/'run.json'
r=g.new_run(0,random.Random(1));g.routes(r,random.Random(2))
assert r['era']=='dm' and not set(r['routes'])&set(content.ERA_CHARACTERS)
assert not set(content.eligible_opponents(4))&set(content.ERA_CHARACTERS)
runs=0
for i,ch in content.ERA_CHARACTERS.items():
 era=ch['era'];assert content.CHARACTERS[i]['era']==era and i in content.PLAYABLE_IDS and i in storage.profile()['unlocked']
 assert set(content.eligible_opponents(4,0,era))=={j for j,c in content.ERA_CHARACTERS.items() if c['era']==era}
 for t in range(3):assert len(content.opponent_record(t*3+1,i)['main'])>=20
 rng=random.Random(i);r=g.new_run(i,rng);assert r['era']==era
 for duel in range(9):
  if r['stage'] not in ('draft','shop'):break
  if cursed_relics.pending(r):cursed_relics.finish(r,rng)
  if not r.get('routes'):g.routes(r,rng)
  assert all(content.character_era(o)==era for o in r['routes']),r['routes']
  g.auto_deck(r);r['opponent']=r['routes'][0];g.prepare_duel(r)
  won=duel%3!=1
  g.finish_duel(r,{'protocol':1,'id':r['duel']['id'],'winner':0 if won else 1,'lp':4000 if won else 0,'events':[]},rng)
  if r['stage']=='shop':
   g.restock(r,rng)
   assert all(content.card_in_era(x['id'],era) for x in r['shop'] if x['kind']=='single'),'shop singles from another era'
   assert all(content.PACK_ERA.get(x['id'])==era for x in r['shop'] if x['kind']=='pack'),[x['id'] for x in r['shop'] if x['kind']=='pack']
 assert r['stage']=='complete' and r['lives']==0,(ch['name'],r['stage'],r['lives'])
 runs+=1
print(f'PASS eras: {len(content.ERAS)} eras, {runs} era duelists each finished a run in their own era (3 lives spent)')
