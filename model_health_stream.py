"""Streaming descriptive proper scores; no raw forecast retention or inference."""
import math

class DescriptiveScores:
    def __init__(self):
        self.n=0;self.p=0.;self.y=0.;self.brier=0.;self.loss=0.
        self.bins=[[0,0.,0.] for _ in range(10)];self.players=set();self.games=set();self.dates=set()
    def add(self,row):
        p=row['p'];y=row['y'];q=min(1-1e-12,max(1e-12,p))
        self.n+=1;self.p+=p;self.y+=y;self.brier+=(p-y)**2
        self.loss-=y*math.log(q)+(1-y)*math.log1p(-q)
        b=self.bins[min(9,int(p*10))];b[0]+=1;b[1]+=p;b[2]+=y
        self.dates.add(row['date'])
        for leg in row['legs']:self.players.add(str(leg['playerId']));self.games.add(leg['gameId'])
    def report(self):
        n=self.n;table=[{'from':i/10,'to':(i+1)/10,'n':b[0],'predicted':b[1]/b[0] if b[0] else None,'observed':b[2]/b[0] if b[0] else None} for i,b in enumerate(self.bins)]
        return {'n':n,'brier':self.brier/n if n else None,'logLoss':self.loss/n if n else None,
                'predicted':self.p/n if n else None,'observed':self.y/n if n else None,
                'ece':sum(abs(b[1]-b[2]) for b in self.bins)/n if n else None,'calibration':table,
                'players':len(self.players),'games':len(self.games),'dates':len(self.dates),'blocks':None}
