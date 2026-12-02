"""Lives (this fork): a run starts with content.LIVES lives. A lost Duel spends one and the run goes on as after a win
(rewards, next round, LP back to the maximum); the loss that finds no life left is the game over."""
import sys,random,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import campaign as g,content,storage
base=Path(tempfile.mkdtemp(prefix='lives-',dir=ROOT/'temp'));storage.ROOT=base;g.SAVE=base/'run.json'
assert content.LIVES==3

def duel(run,n):
 run.update(stage='duel',duel={'id':f'lives-{n}','enemy_deck':[13039848]*20,'lp':8000})
 return run

r=g.new_run(0,random.Random(7));assert r['lives']==3
for n,left in enumerate((2,1,0)):
 rd=r['round'];gold=r['gold']
 g.finish_duel(duel(r,n),{'protocol':1,'id':f'lives-{n}','winner':1,'lp':0,'events':[]},random.Random(n))
 assert r['lives']==left and r['life_lost'],(n,r['lives'])
 assert r['stage'] in ('shop','complete'),r['stage']
 assert r['round']==rd+1,'a spent life still moves the run on'
 assert r['lp']==8000,'LP back to the maximum'
 assert r['last_reward_cards'] and r['gold']>=gold,'the reward is kept'
 assert r['timeline'][-1]['won'] is False
g.finish_duel(duel(r,9),{'protocol':1,'id':'lives-9','winner':1,'lp':0,'events':[]},random.Random(9))
assert r['stage']=='gameover' and r['lives']==0,'the fourth loss ends the run'

# A win keeps every life and clears the last-loss flag.
w=g.new_run(0,random.Random(8));g.finish_duel(duel(w,0),{'protocol':1,'id':'lives-0','winner':0,'lp':5000,'events':[]},random.Random(1))
assert w['lives']==3 and not w['life_lost'] and w['stage']=='shop'
# Saves from before lives: three lives.
old=g.new_run(0,random.Random(9));old.pop('lives')
g.finish_duel(duel(old,0),{'protocol':1,'id':'lives-0','winner':1,'lp':0,'events':[]},random.Random(2));assert old['lives']==2 and old['stage']=='shop'
print('PASS lives: 3 lost Duels survived with rewards and full LP, the 4th ends the run; wins and old saves')
