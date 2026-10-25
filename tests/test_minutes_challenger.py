import unittest,copy,json,tempfile
from pathlib import Path
from minutes_challenger import MinutesChallenger,context,prediction,FEATURES
from test_shadow import history,leg
class MinutesTests(unittest.TestCase):
 def test_future_target_game_cannot_change_projection_or_probability(self):
  model=MinutesChallenger();cur,old=history();l=leg();first=model.predict(l,cur,old,'2026-10-22');changed=copy.deepcopy(cur);changed['games']=[{'id':l['gameId'],'date':'2026-10-22','team':'AAA','MIN':48,'PTS':100,'REB':40,'AST':30,'FG3M':20}]
  self.assertEqual(first,model.predict(l,changed,old,'2026-10-22'));self.assertEqual(first['status'],'available')
 def test_new_team_minutes_are_unavailable_not_imputed(self):
  cur,old=history();self.assertFalse(context(cur['games'],old['games'],'BBB','PTS')['available'])
 def test_milestone_ordering_is_preserved(self):
  m=MinutesChallenger();cur,old=history();c=context(cur['games'],old['games'],'AAA','PTS');values=[prediction(m.model,p,'PTS',c)['probability'] for p in [.95,.85,.7,.3,.05]];self.assertEqual(values,sorted(values,reverse=True))
 def test_runtime_matches_matrix_evaluation(self):
  import numpy as np
  m=MinutesChallenger();cur,old=history();p=m.predict(leg(),cur,old,'2026-10-22');x=np.asarray(p['featureVector']);z=((x-m.model['means'])/m.model['scales'])@np.asarray(m.model['coefficients']);self.assertAlmostEqual(p['probability'],1/(1+np.exp(-z)),places=13)
 def test_corrupt_artifact_is_refused(self):
  with tempfile.TemporaryDirectory() as folder:
   p=Path(folder)/'model.json';p.write_text('{}')
   with self.assertRaises(AssertionError):MinutesChallenger(p)
